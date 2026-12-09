"""Speech to text with ElevenLabs Scribe, and text to speech in the voice I chose."""
import httpx

from backend.core.config import ELEVENLABS_API_KEY, ELEVENLABS_TTS_MODEL, ELEVENLABS_VOICE_ID

SCRIBE_URL = "https://api.elevenlabs.io/v1/speech-to-text"
SCRIBE_MODEL = "scribe_v2"
SPEECH_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}"
MAX_SPOKEN_CHARACTERS = 3000


class TranscriptionError(Exception):
    pass


class SpeechError(Exception):
    pass


def transcribe(audio: bytes, filename: str) -> str:
    try:
        response = httpx.post(
            SCRIBE_URL,
            headers={"xi-api-key": ELEVENLABS_API_KEY},
            data={
                "model_id": SCRIBE_MODEL,
                "language_code": "en",
                # Leave out sound tags like "(laughs)": we only want the words.
                "tag_audio_events": "false",
            },
            files={"file": (filename, audio)},
            timeout=60,
        )
    except httpx.HTTPError as error:
        raise TranscriptionError(f"Couldn't reach Scribe: {type(error).__name__}") from error
    if response.status_code != 200:
        raise TranscriptionError(f"Scribe returned {response.status_code}: {response.text[:200]}")
    return response.json()["text"].strip()


def speak(text: str) -> bytes:
    if not ELEVENLABS_VOICE_ID:
        raise SpeechError("No voice is chosen yet: set ELEVENLABS_VOICE_ID.")
    try:
        response = httpx.post(
            SPEECH_URL.format(voice=ELEVENLABS_VOICE_ID),
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": ELEVENLABS_API_KEY},
            json={"text": text[:MAX_SPOKEN_CHARACTERS], "model_id": ELEVENLABS_TTS_MODEL},
            timeout=60,
        )
    except httpx.HTTPError as error:
        raise SpeechError(f"Couldn't reach text to speech: {type(error).__name__}") from error
    if response.status_code != 200:
        raise SpeechError(f"Text to speech returned {response.status_code}: {response.text[:200]}")
    return response.content
