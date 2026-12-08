"""The server for demos: the made-up calendar from tests/ stands in for Google Calendar. Usage: python scripts/demo_server.py"""
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import calendar_tool
import calendar_write_tool
import fake_calendar
import main

SERVICE = "Practice calendar (made-up events)"


def use_the_made_up_calendar() -> None:
    calendar_tool.CALENDAR = fake_calendar
    calendar_tool.CALENDAR_LIST_EVENTS["service"] = SERVICE
    calendar_write_tool.CALENDAR_ADD_EVENT["service"] = SERVICE


if __name__ == "__main__":
    use_the_made_up_calendar()
    print("Demo: the calendar is made up. Nothing is read from or added to Google Calendar.")
    uvicorn.run(main.app, host="127.0.0.1", port=8000)
