"""Settings, read once from the environment: .env locally, Replit Secrets when deployed."""
import os

from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        # Refuse to start rather than run half-configured (and, without a token, wide open).
        raise RuntimeError(f"{name} is not set (.env locally, Replit Secrets when deployed)")
    return value


ASSISTANT_TOKEN = _required("ASSISTANT_TOKEN")
ANTHROPIC_API_KEY = _required("ANTHROPIC_API_KEY")
ELEVENLABS_API_KEY = _required("ELEVENLABS_API_KEY")

AGENT_MODEL = "claude-haiku-5-5"
CALENDAR_SOURCE = os.environ.get("CALENDAR_SOURCE", "").strip().lower() or "fake"
VOICE_MODE = os.environ.get("VOICE_MODE", "").strip().lower() or "task"
if VOICE_MODE not in ("task", "agent"):
    raise RuntimeError("VOICE_MODE must be task or agent")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

GOOGLE_CLIENT_ID = GOOGLE_CLIENT_SECRET = GOOGLE_REFRESH_TOKEN = ""
if CALENDAR_SOURCE == "google":
    GOOGLE_CLIENT_ID = _required("GOOGLE_CLIENT_ID")
    GOOGLE_CLIENT_SECRET = _required("GOOGLE_CLIENT_SECRET")
    GOOGLE_REFRESH_TOKEN = _required("GOOGLE_REFRESH_TOKEN")
