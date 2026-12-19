"""Run with `python -m unittest`. No test can reach a paid API, a database, Google or OpenAI: the keys are random values here."""
import os
import secrets

for name in ("ASSISTANT_TOKEN", "ANTHROPIC_KEY", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
    os.environ[name] = secrets.token_urlsafe(32)
for name in ("DATABASE_URL", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN",
             "GOOGLE_SHOPPING_REFRESH_TOKEN", "OPENAI_API_KEY", "OPENAI_BASE_URL", "EMBEDDING_MODEL"):
    os.environ[name] = ""
for name in ("WEB_SEARCH", "WEB_FETCH", "GOOGLE_DRIVE", "GOOGLE_MCP", "RERANK", "CALENDAR_ON_ITS_OWN"):
    os.environ[name] = "off"

from backend.core import recall
from backend.tools import calendar_tool, gmail_tool, tasks_tool, weather_tool
from tests import fake_calendar, fake_embeddings, fake_gmail, fake_tasks, fake_weather

calendar_tool.CALENDAR = fake_calendar
gmail_tool.GMAIL = fake_gmail
weather_tool.WEATHER = fake_weather
tasks_tool.TASKS = fake_tasks
recall.EMBEDDINGS = fake_embeddings
