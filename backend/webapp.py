"""The web app's server side: sign-in, the approval routes, and serving the built React app (frontend/dist) at /app."""
import hashlib
import hmac
import datetime as dt
import time
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.core.action_log import action_log
from backend.core.agent import TOOLS_BY_NAME, run_approved
from backend.core.approvals import AlreadyDecided, Approval, NotFound, Status, approvals
from backend.core.config import ASSISTANT_TOKEN
from backend.core.conversation import conversation
from backend.core.memory import MAX_PINNED, memory
from backend.core import push, safety
from backend.core import imports as importing
from backend.core import talk
from backend.core import reflections as reflecting
from backend.core.people import people
from backend.core.replies import replies
from backend.core.decisions import MAX_DECISIONS, MAX_TEXT as MAX_DECISION_TEXT, decisions
from backend.core.values import LAYERS, MAX_TEXT as MAX_VALUE_TEXT, MAX_VALUES, values
from backend.services.task_parser import DEFAULT_TIMEZONE, get_timezone
from backend.core.vault import MINUTES_ALLOWED, VaultError, new_salt, unb64, vault

SESSION_COOKIE = "assistant_session"
SESSION_SECONDS = 14 * 24 * 3600  # two weeks; Face ID passkeys in Milestone 4 make this shorter
APP_DIR = Path(__file__).parent.parent / "frontend" / "dist"

router = APIRouter(prefix="/api")


def _sign(text: str) -> str:
    # The signing key comes from the token, so changing ASSISTANT_TOKEN signs every session out.
    key = hmac.new(ASSISTANT_TOKEN.encode(), b"web-session", hashlib.sha256).digest()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


def new_session() -> str:
    # A session is its expiry time plus a signature only this server can make, so there's nothing to store.
    expires = str(int(time.time()) + SESSION_SECONDS)
    return f"{expires}.{_sign(expires)}"


def valid_session(value: str) -> bool:
    expires, _, signature = value.partition(".")
    if not expires.isdigit():
        return False
    return hmac.compare_digest(signature, _sign(expires)) and int(expires) > time.time()


class SignIn(BaseModel):
    token: str


@router.post("/login")
def login(body: SignIn, response: Response):
    if not hmac.compare_digest(body.token.strip().encode(), ASSISTANT_TOKEN.encode()):
        raise HTTPException(401, "That token isn't right.")
    response.set_cookie(
        SESSION_COOKIE, new_session(), max_age=SESSION_SECONDS, httponly=True, secure=True, samesite="strict"
    )
    return {"signed_in": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=True, samesite="strict")
    return {"signed_in": False}


@router.get("/me")
def me():
    # Reaching this route means the middleware let us in.
    return {"signed_in": True}


class ShownApproval(Approval):
    kind: str  # add, change, delete, remember or forget: worked out by code, and it picks the card's color
    preview: str | None = None  # a private note's text, only while it is unlocked


def shown(item: Approval) -> ShownApproval:
    tool = TOOLS_BY_NAME.get(item.tool)
    kind = tool["kind"](item.arguments) if tool else "change"
    preview = tool["reveal"](item.arguments) if tool and "reveal" in tool else None
    return ShownApproval(**item.model_dump(), kind=kind, preview=preview)


@router.get("/approvals")
def list_approvals(status: Status | None = None) -> list[ShownApproval]:
    return [shown(item) for item in approvals.list(status)]


@router.get("/actions")
def list_actions() -> list[dict]:
    return action_log.list()


def shown_memory(item: dict) -> dict:
    return {"id": item["id"], "time": item["time"].isoformat(), "text": item["text"], "pinned": bool(item.get("pinned"))}


@router.get("/memories")
def list_memories() -> list[dict]:
    return [shown_memory(item) for item in reversed(memory.list())]


class Pin(BaseModel):
    pinned: bool


@router.post("/memories/{memory_id}/pin")
def pin_memory(memory_id: str, body: Pin) -> dict:
    item = memory.get(memory_id)
    if item is None:
        raise HTTPException(404, "No such memory.")
    if body.pinned and not item.get("pinned") and sum(1 for each in memory.list() if each.get("pinned")) >= MAX_PINNED:
        raise HTTPException(409, f"At most {MAX_PINNED} memories can be pinned. Unpin one first.")
    memory.set_pinned(memory_id, body.pinned)
    return shown_memory({**item, "pinned": body.pinned})


@router.post("/memories/{memory_id}/forget")
def forget_memory(memory_id: str) -> dict:
    # My own tap on Forget in the web app is the approval, so it is deleted right away and logged.
    item = memory.get(memory_id)
    if item is None or not memory.delete(memory_id):
        raise HTTPException(404, "No such memory.")
    action_log.add(
        request_id="web-app",
        request="Forget, tapped in the web app",
        tool="memory_update",
        arguments={"action": "forget", "memory_id": memory_id},
        reason="I tapped Forget on the Memory screen.",
        ok=True,
        error=None,
        duration_ms=0,
        note="ran after I approved it",
        what=f"Forget: “{item['text']}”",
        service="Memory",
    )
    return {"forgotten": memory_id}


@router.get("/people")
def list_people() -> dict:
    everyone = people.list()
    by_id = {person["id"]: person for person in everyone}
    return {
        "people": [{"id": p["id"], "name": p["name"], "relation": p["relation"]} for p in everyone],
        "notes": [
            {"id": note["id"], "name": by_id[note["person_id"]]["name"], "text": vault.read(note["sealed"]),
             "time": note["time"].isoformat()}
            for note in people.list_notes()
            if note["person_id"] in by_id
        ],
        "links": [
            {"id": link["id"], "names": [by_id[link["a"]]["name"], by_id[link["b"]]["name"]], "relation": link["relation"]}
            for link in people.list_links()
            if link["a"] in by_id and link["b"] in by_id
        ],
    }


def log_tap(what: str, arguments: dict) -> None:
    action_log.add(
        request_id="web-app",
        request="Forget, tapped in the web app",
        tool="people_update",
        arguments=arguments,
        reason="I tapped Forget on the Memory screen.",
        ok=True,
        error=None,
        duration_ms=0,
        note="ran after I approved it",
        what=what,
        service="People",
    )


@router.post("/people/{person_id}/forget")
def forget_person(person_id: str) -> dict:
    person = people.get(person_id)
    if person is None or not people.forget(person_id):
        raise HTTPException(404, "No such person.")
    log_tap(f"Forget {person['name']}", {"action": "forget", "person_id": person_id})
    return {"forgotten": person_id}


@router.post("/people/links/{link_id}/forget")
def forget_link(link_id: str) -> dict:
    if not people.unlink(link_id):
        raise HTTPException(404, "No such link.")
    log_tap("Forget a link between two people", {"action": "unlink", "link_id": link_id})
    return {"forgotten": link_id}


@router.post("/people/notes/{note_id}/forget")
def forget_note(note_id: str) -> dict:
    if not people.forget_note(note_id):
        raise HTTPException(404, "No such note.")
    log_tap("Forget a private note", {"action": "forget_note", "note_id": note_id})
    return {"forgotten": note_id}


@router.get("/vault")
def vault_status() -> dict:
    status = vault.status()
    return {**status, "salt": status["salt"] or new_salt(), "minutes_allowed": list(MINUTES_ALLOWED)}


class VaultSetup(BaseModel):
    prf: str
    credential_id: str
    salt: str


class VaultUnlock(BaseModel):
    prf: str = ""
    recovery_key: str = ""


class VaultMinutes(BaseModel):
    minutes: int


def vault_call(call):
    try:
        return call()
    except VaultError as error:
        raise HTTPException(400, str(error)) from error


@router.post("/vault/setup")
def vault_setup(body: VaultSetup) -> dict:
    recovery = vault_call(lambda: vault.set_up(unb64(body.prf), body.credential_id, body.salt))
    return {**vault.status(), "recovery_key": recovery}


@router.post("/vault/unlock")
def vault_unlock(body: VaultUnlock) -> dict:
    if body.prf:
        vault_call(lambda: vault.unlock(prf_secret=unb64(body.prf)))
    else:
        vault_call(lambda: vault.unlock(recovery=body.recovery_key))
    return vault.status()


@router.post("/vault/lock")
def vault_lock() -> dict:
    vault.lock()
    return vault.status()


@router.post("/vault/minutes")
def vault_minutes(body: VaultMinutes) -> dict:
    vault_call(lambda: vault.set_minutes(body.minutes))
    return vault.status()


@router.get("/replies")
def list_replies() -> list[dict]:
    return [{**reply, "time": reply["time"].isoformat()} for reply in replies.list()]


def shown_turns(turns: list[dict]) -> list[dict]:
    return [
        {"id": turn["id"], "asked": turn["asked"], "title": turn["title"], "message": turn["answer"],
         "waiting": turn["waiting"]}
        for turn in turns
    ]


@router.get("/conversation")
def show_conversation() -> list[dict]:
    return shown_turns(conversation.list())


@router.post("/conversation/clear")
def clear_conversation() -> list:
    conversation.clear()
    return []


@router.get("/conversations")
def list_conversations() -> list[dict]:
    return [{**chat, "updated": chat["updated"].isoformat()} for chat in conversation.saved()]


@router.post("/conversations/{chat_id}/open")
def open_conversation(chat_id: str) -> list[dict]:
    try:
        return shown_turns(conversation.open(chat_id))
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.delete("/conversations/{chat_id}")
def delete_conversation(chat_id: str) -> dict:
    try:
        conversation.delete(chat_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


class Reflection(BaseModel):
    text: str
    timezone: str = DEFAULT_TIMEZONE


@router.get("/reflections")
def list_reflections() -> list[dict]:
    return [{"id": item["id"], "time": item["time"].isoformat(), "text": vault.read(item["sealed"])}
            for item in reflecting.reflections.list()]


@router.post("/reflections")
def add_reflection(body: Reflection) -> dict:
    local_tz = get_timezone(body.timezone)
    if local_tz is None:
        raise HTTPException(400, f"Unknown time zone {body.timezone!r}.")
    try:
        done = reflecting.reflect(body.text, TOOLS_BY_NAME, approvals, local_tz, dt.datetime.now(local_tz))
    except reflecting.ReflectionError as error:
        raise HTTPException(400, str(error)) from error
    return {key: done[key] for key in ("id", "proposed", "skipped", "problem")}


@router.post("/reflections/{reflection_id}/forget")
def forget_reflection(reflection_id: str) -> dict:
    if not reflecting.reflections.delete(reflection_id):
        raise HTTPException(404, "No such reflection.")
    return {"forgotten": reflection_id}



class Import(BaseModel):
    source: str
    notes: list[dict] = []
    export: object = None
    texts: list[dict] = []
    timezone: str = DEFAULT_TIMEZONE


@router.post("/imports")
def run_import(body: Import) -> dict:
    local_tz = get_timezone(body.timezone)
    if local_tz is None:
        raise HTTPException(400, f"Unknown time zone {body.timezone!r}.")
    now = dt.datetime.now(local_tz)
    try:
        if body.source == "notes":
            queued, skipped = importing.import_notes(body.notes, TOOLS_BY_NAME, approvals, local_tz, now)
        elif body.source == "instagram":
            queued, skipped = importing.import_instagram(body.export, TOOLS_BY_NAME, approvals, local_tz, now)
        elif body.source == "texts":
            queued, skipped = importing.import_texts(body.texts, TOOLS_BY_NAME, approvals, local_tz, now)
        else:
            raise HTTPException(400, "source is notes, instagram or texts.")
    except importing.ImportFailed as error:
        raise HTTPException(400, str(error)) from error
    return {"proposed": len(queued), "skipped": skipped}

class TalkSummary(BaseModel):
    person_id: str
    transcript: list[dict]
    timezone: str = DEFAULT_TIMEZONE


@router.post("/talk/summary")
def talk_summary(body: TalkSummary) -> dict:
    local_tz = get_timezone(body.timezone)
    if local_tz is None:
        raise HTTPException(400, f"Unknown time zone {body.timezone!r}.")
    try:
        queued = talk.propose_note(body.person_id, body.transcript, TOOLS_BY_NAME, approvals, local_tz,
                                   dt.datetime.now(local_tz))
    except talk.TalkError as error:
        raise HTTPException(400, str(error)) from error
    return {"proposed": 1, "approval_id": queued.id}


class ValueEntry(BaseModel):
    layer: str = "principle"
    text: str
    example: str = ""


def sealed_value(body: ValueEntry) -> tuple[str, str]:
    text, example = " ".join(body.text.split()), " ".join(body.example.split())
    if not text:
        raise HTTPException(400, "Write the value first.")
    if len(text) > MAX_VALUE_TEXT or len(example) > MAX_VALUE_TEXT:
        raise HTTPException(413, f"Keep it to {MAX_VALUE_TEXT} characters.")
    if not vault.can_seal():
        raise HTTPException(409, "Set up the Face ID lock first: values are kept only encrypted.")
    return vault.seal(text), vault.seal(example) if example else ""


@router.get("/values")
def list_values() -> list[dict]:
    return [
        {"id": item["id"], "layer": item["layer"], "text": vault.read(item["text"]),
         "example": vault.read(item["example"]) if item["example"] else "", "time": item["time"].isoformat(),
         "retired": item["retired"].isoformat() if item["retired"] else None, "replaces": item["replaces"]}
        for item in values.list()
    ]


@router.post("/values")
def add_value(body: ValueEntry) -> dict:
    if body.layer not in LAYERS:
        raise HTTPException(400, f"layer is one of {', '.join(LAYERS)}.")
    if len(values.current()) >= MAX_VALUES:
        raise HTTPException(409, f"You have {MAX_VALUES} entries, the most it keeps. Forget one first.")
    text, example = sealed_value(body)
    return {"id": values.add(body.layer, text, example)["id"]}


@router.post("/values/{value_id}/change")
def change_value(value_id: str, body: ValueEntry) -> dict:
    text, example = sealed_value(body)
    changed = values.change(value_id, text, example)
    if changed is None:
        raise HTTPException(404, "No current value has that id.")
    return {"id": changed["id"]}


@router.post("/values/{value_id}/forget")
def forget_value(value_id: str) -> dict:
    if not values.forget(value_id):
        raise HTTPException(404, "No such value.")
    return {"forgotten": value_id}


class DecisionEntry(BaseModel):
    situation: str
    chose: str
    why: str = ""
    value_ids: list[str] = []
    source: str = "app"


@router.get("/decisions")
def list_decisions() -> list[dict]:
    """Newest first. Locked: the words come back as null, like values."""
    return [
        {"id": item["id"], "situation": vault.read(item["situation"]), "chose": vault.read(item["chose"]),
         "why": vault.read(item["why"]) if item["why"] else "", "value_ids": item["value_ids"],
         "source": item["source"], "time": item["time"].isoformat()}
        for item in reversed(decisions.list())
    ]


@router.post("/decisions")
def add_decision(body: DecisionEntry) -> dict:
    situation, chose, why = (" ".join(text.split()) for text in (body.situation, body.chose, body.why))
    if not situation or not chose:
        raise HTTPException(400, "Write what you faced and what you chose.")
    if max(len(situation), len(chose), len(why)) > MAX_DECISION_TEXT:
        raise HTTPException(413, f"Keep each part to {MAX_DECISION_TEXT} characters.")
    if not vault.can_seal():
        raise HTTPException(409, "Set up the Face ID lock first: decisions are kept only encrypted.")
    if len(decisions.list()) >= MAX_DECISIONS:
        raise HTTPException(409, f"The log keeps {MAX_DECISIONS} decisions. Forget some first.")
    known = {item["id"] for item in values.current()}
    source = body.source if body.source in {"app", "scenario"} else "app"
    item = decisions.add(vault.seal(situation), vault.seal(chose), vault.seal(why) if why else "",
                         [value_id for value_id in body.value_ids if value_id in known], source)
    return {"id": item["id"]}


@router.post("/decisions/{decision_id}/forget")
def forget_decision(decision_id: str) -> dict:
    if not decisions.forget(decision_id):
        raise HTTPException(404, "No such decision.")
    return {"forgotten": decision_id}


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubscription(BaseModel):
    endpoint: str
    keys: PushKeys


class PushEndpoint(BaseModel):
    endpoint: str


@router.get("/push/key")
def push_key() -> dict:
    return {"key": push.VAPID_PUBLIC_KEY if push.is_set_up() else None}


@router.post("/push/subscribe")
def push_subscribe(body: PushSubscription) -> dict:
    if not push.is_set_up():
        raise HTTPException(503, "Notifications aren't set up on the server yet: VAPID keys are missing.")
    if not push.is_push_service(body.endpoint):
        raise HTTPException(400, "That isn't a browser's push service.")
    push.subscriptions.add(body.endpoint, body.keys.p256dh, body.keys.auth)
    sent = push.notify("\u2713 Notifications are on", "Answers to the Action button will show up here.", "/app/?screen=ask")
    return {"on": True, "sent": sent}


@router.post("/push/unsubscribe")
def push_unsubscribe(body: PushEndpoint) -> dict:
    push.subscriptions.remove(body.endpoint)
    return {"on": False}


class WritesSwitch(BaseModel):
    on: bool


@router.get("/safety")
def show_safety():
    return safety.report()


@router.post("/safety/writes")
def switch_writes(body: WritesSwitch):
    safety.safety.set_writes(body.on)
    return safety.report()


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: str) -> ShownApproval:
    return shown(_decide(approval_id, approve=True))


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: str) -> ShownApproval:
    return shown(_decide(approval_id, approve=False))


def _decide(approval_id: str, approve: bool) -> Approval:
    if approve and not safety.safety.writes_on():
        raise HTTPException(423, "Changes are turned off. Turn them back on in the menu, then approve it.")
    try:
        item = approvals.decide(approval_id, approve)
    except NotFound:
        raise HTTPException(404, "No such approval.")
    except AlreadyDecided:
        raise HTTPException(409, "That one was already decided.")
    if not approve:
        return item
    # The only place a write runs: after my tap, with the arguments exactly as they were queued.
    ok, result = run_approved(item)
    replies.add("\u2713 Done" if ok else "\u2717 Didn't work", f"{item.summary}. {result}")
    return approvals.finish(item.id, ok, result)


def mount_app(app: FastAPI) -> None:
    if APP_DIR.is_dir():
        app.mount("/app", StaticFiles(directory=APP_DIR, html=True), name="app")
