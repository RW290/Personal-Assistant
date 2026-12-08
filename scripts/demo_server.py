"""The server for demos: the made-up calendar and inbox from tests/ stand in for Google. Usage: python scripts/demo_server.py"""
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fake_calendar
import fake_gmail
import fake_weather
from backend import main
from backend.tools import calendar_change_tool, calendar_tool, calendar_write_tool, gmail_tool, weather_tool

CALENDAR_SERVICE = "Practice calendar (made-up events)"
GMAIL_SERVICE = "Practice inbox (made-up emails)"


def use_the_made_up_calendar() -> None:
    calendar_tool.CALENDAR = fake_calendar
    calendar_tool.CALENDAR_LIST_EVENTS["service"] = CALENDAR_SERVICE
    calendar_write_tool.CALENDAR_ADD_EVENT["service"] = CALENDAR_SERVICE
    calendar_change_tool.CALENDAR_CHANGE_EVENT["service"] = CALENDAR_SERVICE


def use_the_made_up_inbox() -> None:
    gmail_tool.GMAIL = fake_gmail
    gmail_tool.GMAIL_SEARCH["service"] = GMAIL_SERVICE


def use_the_made_up_weather() -> None:
    weather_tool.WEATHER = fake_weather
    weather_tool.WEATHER_FORECAST["service"] = "Practice weather (made up)"


if __name__ == "__main__":
    use_the_made_up_calendar()
    use_the_made_up_inbox()
    use_the_made_up_weather()
    print("Demo: the calendar, the inbox and the weather are made up. Nothing is read from or added to Google.")
    uvicorn.run(main.app, host="127.0.0.1", port=8000)
