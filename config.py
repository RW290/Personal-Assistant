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
VOICE_MODE = os.environ.get("VOICE_MODE", "").strip().lower() or "task"
if VOICE_MODE not in ("task", "agent"):
    raise RuntimeError("VOICE_MODE must be task or agent")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REFRESH_TOKEN = os.environ.get("GOOGLE_REFRESH_TOKEN", "").strip()
GOOGLE_SHOPPING_REFRESH_TOKEN = os.environ.get("GOOGLE_SHOPPING_REFRESH_TOKEN", "").strip()


def _list(name: str) -> list[str]:
    return [item.strip().lower() for item in os.environ.get(name, "").split(",") if item.strip()]


GMAIL_SKIP_SENDERS = _list("GMAIL_SKIP_SENDERS")
GMAIL_SKIP_LABELS = _list("GMAIL_SKIP_LABELS")
