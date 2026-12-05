"""Settings, read once from the environment. Every other module gets its keys from here.

Locally the values come from .env. On Replit there is no .env file; the same names come
from Replit Secrets, and load_dotenv does nothing.
"""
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

# The model the agent loop runs on. This is the only place it is named, so changing
# models is a one-line change (and the evals can show whether the change helped).
AGENT_MODEL = "claude-haiku-5-5"

# Which calendar the calendar tool reads. "fake" is a small list of made-up events, used
# for demos and until Google sign-in is built; a later change adds "google". Not a secret.
CALENDAR_SOURCE = os.environ.get("CALENDAR_SOURCE", "").strip().lower() or "fake"
