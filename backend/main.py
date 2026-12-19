"""The assistant's web server: POST /voice, POST /ask and the web app. Run locally: uvicorn backend.main:app --reload"""
import datetime as dt
import hmac
import logging

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.core import files, modes, progress, push, talk
from backend.core import reflections as reflecting
from backend.core.agent import TOOLS_BY_NAME, AgentError, run_agent
from backend.core.approvals import approvals
from backend.core.modes import Mode
from backend.core.config import ASSISTANT_TOKEN, ELEVENLABS_VOICE_ID, TALK_LLM_TOKEN, VOICE_MODE
from backend.core.conversation import conversation
from backend.core.replies import is_whats_new, read_out, replies
from backend.services.speech import SpeechError, TranscriptionError, speak, transcribe
from backend.services.task_parser import (
    DEFAULT_TIMEZONE,
    TaskParseError,
    describe_task,
    finish_task,
    get_timezone,
    parse_task,
)
from backend.webapp import APP_DIR, SESSION_COOKIE, mount_app, valid_session
from backend.webapp import router as web_router

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # a minute of iPhone audio is about 1 MB
MAX_ASK_CHARACTERS = 2000

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("assistant")

# No auto-generated docs pages: they would describe the API to anyone who finds the URL.
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def error_body(code: int, message: str) -> dict:
    # One shape for every error, so the Shortcut can show it as is. `detail` is what the web app reads.
    return {"ok": False, "code": code, "title": f"\u2717 Error {code}", "message": message, "detail": message}


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, error: StarletteHTTPException):
    return JSONResponse(error_body(error.status_code, str(error.detail)), status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, error: RequestValidationError):
    fields = ", ".join(str(problem["loc"][-1]) for problem in error.errors())
    return JSONResponse(error_body(422, f"Missing or invalid: {fields}"), status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    log.error("unexpected error: %s", type(error).__name__)  # the type only: messages can hold content
    return JSONResponse(error_body(500, "Something broke on the server."), status_code=500)


def is_public(request: Request) -> bool:
    # The only routes anyone may reach. None of them hold data.
    method, path = request.method, request.url.path
    return (
        (method == "GET" and path == "/")  # Replit's health check
        or (method == "GET" and (path == "/app" or path.startswith("/app/")))  # the web app's own files
        or (method == "POST" and path == "/api/login")  # the sign-in form
    )


TALK_PATH = "/v1/chat/completions"


def from_talk_agent(request: Request) -> bool:
    # ElevenLabs holds only this token, never the main one, so it can reach nothing but Talk it through.
    given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    return bool(TALK_LLM_TOKEN) and hmac.compare_digest(given.encode(), TALK_LLM_TOKEN.encode())


@app.middleware("http")
async def require_sign_in(request: Request, call_next):
    if is_public(request):
        return await call_next(request)
    if request.method == "POST" and request.url.path == TALK_PATH:
        if from_talk_agent(request):
            return await call_next(request)
        return JSONResponse(error_body(401, "Talk it through needs TALK_LLM_TOKEN."), status_code=401)

    token = request.headers.get("x-assistant-token", "")
    # compare_digest takes the same time wherever the strings differ, so the token can't be guessed by timing.
    has_token = hmac.compare_digest(token.encode(), ASSISTANT_TOKEN.encode())
    if not (has_token or valid_session(request.cookies.get(SESSION_COOKIE, ""))):
        return JSONResponse(error_body(401, "Not signed in. Check the token in the Shortcut."), status_code=401)
    return await call_next(request)


@app.post(TALK_PATH)
async def talk_reply(request: Request):
    try:
        body = await request.json()
    except ValueError as error:
        raise HTTPException(400, "Send JSON.") from error
    if not isinstance(body, dict):
        raise HTTPException(400, "Send a JSON object.")
    try:
        stream = talk.reply_stream(body)
        first = next(stream)
    except talk.TalkError as error:
        raise HTTPException(400, str(error)) from error
    log.info("talk: %d turns", len(body.get("messages") or []))

    def everything():
        yield first
        yield from stream

    return StreamingResponse(everything(), media_type="text/event-stream")


@app.get("/")
def health(request: Request):
    index = APP_DIR / "index.html"
    if "text/html" in request.headers.get("accept", "") and index.is_file():
        return FileResponse(index)
    return {"status": "ok"}


def answer_title(result: dict) -> str:
    return "\u2713 Waiting for your tap" if result["waiting"] else "\u2713 Answer"


def app_link(request: Request, result: dict) -> str | None:
    if result["waiting"]:
        screen = "approvals"
    elif result["answer"].rstrip().endswith("?"):
        screen = "ask"
    else:
        return None
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    return f"{scheme}://{request.headers['host']}/app/?screen={screen}"


def rough_place(latitude, longitude) -> tuple | None:
    """Where the phone is, to one decimal place (about 7 miles): enough for the weather. Never logged or stored."""
    try:
        latitude, longitude = float(latitude), float(longitude)
    except (TypeError, ValueError):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return round(latitude, 1), round(longitude, 1)


def reply(request: Request, asked: str, result: dict) -> dict:
    turn = conversation.add(asked, result["answer"], answer_title(result), result["waiting"])
    return {
        "ok": True,
        "id": turn["id"],
        "title": turn["title"],
        "message": result["answer"],
        "app_url": app_link(request, result),
        "tool_calls": result["tool_calls"],
        "rounds": result["rounds"],
        "waiting": result["waiting"],
        "cards": result["cards"],
    }


def reflected(request: Request, text: str, local_tz) -> dict:
    """A reflection said in the chat: sealed like one typed on the Memory screen, and kept in the conversation only as a
    note that one was made."""
    done = reflecting.reflect(text, TOOLS_BY_NAME, approvals, local_tz, dt.datetime.now(local_tz))
    found = done["proposed"]
    message = "Saved your reflection, sealed with your Face ID lock."
    if found:
        message += f" {found} {'thing' if found == 1 else 'things'} from it {'is' if found == 1 else 'are'} waiting for your tap."
    elif done["problem"]:
        message += f" {done['problem']}"
    log.info("ask: a reflection, %d characters, %d proposed", len(text), found)
    result = {"answer": message, "waiting": done["waiting"], "tool_calls": [], "rounds": 0, "cards": []}
    turn = conversation.add(reflecting.KEPT_REQUEST, message, "✓ Reflection saved", done["waiting"])
    return {
        "ok": True, "id": turn["id"], "title": turn["title"], "message": message, "app_url": app_link(request, result),
        "tool_calls": [], "rounds": 0, "waiting": done["waiting"], "cards": [], "asked": reflecting.KEPT_REQUEST,
    }


def from_shortcut(request: Request) -> bool:
    token = request.headers.get("x-assistant-token", "")
    return bool(token) and hmac.compare_digest(token.encode(), ASSISTANT_TOKEN.encode())


def pushed(request: Request, body: dict) -> dict:
    """An Action button answer also goes to the web app as a notification, so tapping it opens the app."""
    if not from_shortcut(request):
        return body
    screen = "approvals" if body.get("waiting") else "ask"
    return {**body, "pushed": push.notify(body["title"], body["message"], f"/app/?screen={screen}")}


def whats_new() -> dict:
    unheard = replies.take_unheard()
    log.info("replies: %d read out", len(unheard))  # the count only
    return {"ok": True, "title": "\u2713 What's new", "message": read_out(unheard), "app_url": None,
            "tool_calls": [], "rounds": 0, "waiting": [], "cards": []}


def heard(file: UploadFile, allow_silence: bool = False) -> tuple[bytes, str]:
    """Returns the recording and its words, or raises the error to send back."""
    audio = file.file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That recording is too long.")
    try:
        transcript = transcribe(audio, file.filename or "recording.m4a")
    except TranscriptionError as e:
        log.error("transcription failed: %s", e)
        raise HTTPException(502, "Couldn't transcribe the recording.")
    if not transcript and not allow_silence:
        raise HTTPException(400, "I didn't hear anything.")
    return audio, transcript


class Speak(BaseModel):
    text: str


@app.post("/speak")
def speak_aloud(body: Speak):
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "There's nothing to say.")
    if not ELEVENLABS_VOICE_ID:
        raise HTTPException(503, "No voice is chosen yet. Set ELEVENLABS_VOICE_ID in the server's secrets.")
    try:
        audio = speak(text)
    except SpeechError as e:
        log.error("speech failed: %s", e)
        raise HTTPException(502, "Couldn't speak the reply.")
    log.info("speak: %d characters, %d bytes of audio", len(text), len(audio))  # sizes only
    return Response(audio, media_type="audio/mpeg")


@app.post("/transcribe")
def transcribe_only(file: UploadFile):
    audio, transcript = heard(file)
    log.info("transcribe: %d bytes of audio, %d characters", len(audio), len(transcript))  # sizes only
    return {"ok": True, "text": transcript}


@app.post("/voice")
def voice(
    request: Request,
    file: UploadFile,
    timezone: str = Form(DEFAULT_TIMEZONE),
    latitude: str | None = Form(None),
    longitude: str | None = Form(None),
):
    local_tz = get_timezone(timezone)
    if local_tz is None:
        raise HTTPException(400, f"Unknown time zone {timezone!r}.")

    audio, transcript = heard(file, allow_silence=True)
    # The Action button with no speech, or "what's new?", reads the replies queue without asking Claude.
    if not transcript or is_whats_new(transcript):
        return pushed(request, {**whats_new(), "transcript": transcript})

    if VOICE_MODE == "agent":
        earlier = conversation.list()
        try:
            result = run_agent(transcript, local_tz, earlier=earlier, location=rough_place(latitude, longitude))
        except AgentError as e:
            log.error("voice: the agent failed: %s", e.kind)  # the code only: the message can hold content
            raise HTTPException(502, str(e))
        log.info(
            "voice: %d bytes of audio, %d characters, %d earlier turns, %d rounds, %d tool calls",
            len(audio), len(transcript), len(earlier), result["rounds"], len(result["tool_calls"]),
        )
        return pushed(request, {**reply(request, transcript, result), "transcript": transcript})

    try:
        task = finish_task(parse_task(transcript, local_tz), local_tz)
    except TaskParseError as e:
        log.error("task parsing failed: %s", e)
        raise HTTPException(502, str(e))

    # Sizes and kinds only, never content: I can't view or delete what sits in Replit's logs.
    log.info("voice: %d bytes of audio, %d characters, kind=%s", len(audio), len(transcript), task["kind"])
    return pushed(request, {
        "ok": True,
        "title": "\u2713 Received",
        "message": describe_task(task, local_tz),
        "app_url": None,  # Milestone 1: a link to the approval this request created
        "transcript": transcript,
        "task": task,
    })


class Ask(BaseModel):
    text: str
    timezone: str = DEFAULT_TIMEZONE
    latitude: float | None = None
    longitude: float | None = None
    progress_id: str | None = None
    mode: Mode = "auto"


@app.get("/api/progress/{progress_id}")
def show_progress(progress_id: str):
    return {"step": progress.get_step(progress_id)}


@app.post("/ask")
def ask(request: Request, body: Ask):
    local_tz = get_timezone(body.timezone)
    if local_tz is None:
        raise HTTPException(400, f"Unknown time zone {body.timezone!r}.")
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "There's no request to answer.")
    if len(text) > MAX_ASK_CHARACTERS:
        raise HTTPException(413, "That request is too long.")

    if is_whats_new(text):
        return pushed(request, whats_new())

    mode = modes.sort(text) if body.mode == "auto" else body.mode
    if mode == "reflect":
        try:
            return reflected(request, text, local_tz)
        except reflecting.ReflectionError as error:
            if body.mode == "reflect":
                raise HTTPException(400, str(error)) from error
    question = modes.as_decision(text) if mode == "decide" else text

    progress_id = body.progress_id if body.progress_id and progress.PROGRESS_ID.fullmatch(body.progress_id) else None
    earlier = conversation.list()
    try:
        result = run_agent(
            question, local_tz, earlier=earlier, location=rough_place(body.latitude, body.longitude),
            on_step=lambda step: progress.set_step(progress_id, step),
        )
    except AgentError as e:
        log.error("ask failed: %s", e.kind)  # the code only: the message can hold content
        raise HTTPException(502, str(e))
    finally:
        progress.finish(progress_id)

    # Sizes and counts only, never content.
    log.info(
        "ask: %d characters in, %d out, %d earlier turns, %d rounds, %d tool calls",
        len(text), len(result["answer"]), len(earlier), result["rounds"], len(result["tool_calls"]),
    )
    return pushed(request, reply(request, text, result))


@app.post("/api/ask-file")
def ask_file(
    request: Request,
    file: UploadFile,
    text: str = Form(...),
    timezone: str = Form(DEFAULT_TIMEZONE),
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
):
    local_tz = get_timezone(timezone)
    if local_tz is None:
        raise HTTPException(400, f"Unknown time zone {timezone!r}.")
    text = text.strip() or "What's in this file?"
    if len(text) > MAX_ASK_CHARACTERS:
        raise HTTPException(413, "That request is too long.")
    data = file.file.read(files.MAX_PDF_BYTES + 1)
    try:
        block = files.as_block(data)
    except files.FileProblem as error:
        raise HTTPException(400, str(error)) from error
    name = (file.filename or "a file")[:80]
    earlier = conversation.list()
    try:
        result = run_agent(text, local_tz, earlier=earlier, location=rough_place(latitude, longitude), attachments=[block])
    except AgentError as e:
        log.error("ask-file failed: %s", e.kind)
        raise HTTPException(502, str(e))
    log.info("ask-file: %s, %d bytes, %d rounds, %d tool calls", block["source"]["media_type"], len(data),
             result["rounds"], len(result["tool_calls"]))
    return reply(request, f"{text} (with {name})", result)


app.include_router(web_router)
mount_app(app)
