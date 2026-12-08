"""Run with `python -m unittest`. No test can reach a paid API, a database or Google: the keys are random values here."""
import os
import secrets

for name in ("ASSISTANT_TOKEN", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
    os.environ[name] = secrets.token_urlsafe(32)
for name in ("DATABASE_URL", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"):
    os.environ[name] = ""

import calendar_tool
from tests import fake_calendar

calendar_tool.CALENDAR = fake_calendar
