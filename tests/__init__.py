"""Run with `python -m unittest`. The keys are replaced with random values here, so no test can reach a paid API, and no database is used."""
import os
import secrets

for name in ("ASSISTANT_TOKEN", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
    os.environ[name] = secrets.token_urlsafe(32)
os.environ["CALENDAR_SOURCE"] = "fake"
os.environ["DATABASE_URL"] = ""
