"""Settings, read once from the environment: .env locally, Replit Secrets when deployed."""
import os

from dotenv import load_dotenv

load_dotenv()


def _required(name: str, *aliases: str) -> str:
    for candidate in (name, *aliases):
        value = os.environ.get(candidate, "").strip()
        if value:
            return value
    # Refuse to start rather than run half-configured (and, without a token, wide open).
    accepted_names = " or ".join((name, *aliases))
    raise RuntimeError(f"{accepted_names} is not set (.env locally, Replit Secrets when deployed)")


def _https_address(name: str, default: str) -> str:
    address = os.environ.get(name, "").strip().rstrip("/") or default
    if not address.startswith("https://"):
        raise RuntimeError(f"{name} must start with https://")
    return address


ASSISTANT_TOKEN = _required("ASSISTANT_TOKEN")
ANTHROPIC_API_KEY = _required("ANTHROPIC_KEY", "ANTHROPIC_API_KEY")
ELEVENLABS_API_KEY = _required("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
ELEVENLABS_TTS_MODEL = os.environ.get("ELEVENLABS_TTS_MODEL", "").strip() or "eleven_v4_turbo"

AGENT_MODEL = "claude-haiku-5-5"
REFLECTION_MODEL = "claude-opus-5-5"
AGENT_RUNTIME = os.environ.get("AGENT_RUNTIME", "").strip().lower() or "langgraph"
if AGENT_RUNTIME not in ("langgraph", "router", "loop"):
    raise RuntimeError("AGENT_RUNTIME must be langgraph, router or loop")
WEB_SEARCH = os.environ.get("WEB_SEARCH", "").strip().lower() or "off"
if WEB_SEARCH not in ("on", "off"):
    raise RuntimeError("WEB_SEARCH must be on or off")
GOOGLE_DRIVE = os.environ.get("GOOGLE_DRIVE", "").strip().lower() or "off"
if GOOGLE_DRIVE not in ("on", "off"):
    raise RuntimeError("GOOGLE_DRIVE must be on or off")
GOOGLE_MCP = os.environ.get("GOOGLE_MCP", "").strip().lower() or "off"
if GOOGLE_MCP not in ("on", "off"):
    raise RuntimeError("GOOGLE_MCP must be on or off")
TALK_LLM_TOKEN = os.environ.get("TALK_LLM_TOKEN", "").strip()
CALENDAR_ON_ITS_OWN = os.environ.get("CALENDAR_ON_ITS_OWN", "").strip().lower() or "on"
if CALENDAR_ON_ITS_OWN not in ("on", "off"):
    raise RuntimeError("CALENDAR_ON_ITS_OWN must be on or off")
WEB_FETCH = os.environ.get("WEB_FETCH", "").strip().lower() or "off"
if WEB_FETCH not in ("on", "off"):
    raise RuntimeError("WEB_FETCH must be on or off")
try:
    COST_CAP_DOLLARS = float(os.environ.get("COST_CAP_DOLLARS", "").strip() or "10")
except ValueError:
    raise RuntimeError("COST_CAP_DOLLARS must be a number of dollars, or 0 for no cap")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = _https_address("OPENAI_BASE_URL", "https://api.openai.com/v1")
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "").strip() or "text-embedding-3-small"
# Claude reorders the hybrid search's best memories before they're sent: one small Haiku call per request.
RERANK = os.environ.get("RERANK", "").strip().lower() == "on"

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REFRESH_TOKEN = os.environ.get("GOOGLE_REFRESH_TOKEN", "").strip()
GOOGLE_SHOPPING_REFRESH_TOKEN = os.environ.get("GOOGLE_SHOPPING_REFRESH_TOKEN", "").strip()

VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "").strip() or "https://github.com/RW290/Personal-Assistant"

