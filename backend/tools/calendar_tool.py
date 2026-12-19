"""The calendar read tool, `calendar_list_events`: what Claude sees, and the code that runs it."""
import datetime as dt
import json
from zoneinfo import ZoneInfo

import anthropic
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.core import config
from backend.services import calendar_mcp, google_calendar

NAME = "calendar_list_events"
MAX_DAYS = 31
MAX_EVENTS = 50

CALENDAR = calendar_mcp if config.GOOGLE_MCP == "on" else google_calendar
SERVICE = "Google Calendar"

DESCRIPTION = f"""Reads the user's calendar and lists the events between two dates. Both dates \
are included. Use it for any question about what is on the calendar, when something is, or \
whether the user is free. Never guess or answer from memory: look here first. This tool only \
reads. Don't use it to add, change or delete an event.

start_date is the first day and end_date is the last day. Both are written as YYYY-MM-DD, in \
the user's own time zone. For a single day, give the same date for both. One call covers at \
most {MAX_DAYS} days, so split a longer stretch into several calls.

The result is JSON. "events" is a list, earliest first. Each event has only an id, a title, a \
start and an end. The start and end are ISO 8601 date-times with the user's UTC offset. An \
empty list means nothing is on the calendar on those days. "truncated" is true when more than \
{MAX_EVENTS} events matched. Then only the first {MAX_EVENTS} come back.

It reads the user's main calendar only. It doesn't return locations, guests or notes, so say \
that if the user asks for them."""


class ListEventsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")  # strict mode needs "additionalProperties": false

    start_date: dt.date = Field(description="The first day to list, as YYYY-MM-DD.")
    end_date: dt.date = Field(
        description="The last day to list, as YYYY-MM-DD. It is included. Use the same date "
        "as start_date to list a single day."
    )
    reason: str = Field(description="One short sentence on why this call is needed.")

    @model_validator(mode="after")
    def check_range(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        if (self.end_date - self.start_date).days >= MAX_DAYS:
            raise ValueError(f"the range is longer than {MAX_DAYS} days")
        return self


# Fixed dates on purpose: the tool definition must be identical on every request, or the prompt cache misses.
INPUT_EXAMPLES = [
    {
        "start_date": "2026-03-06",
        "end_date": "2026-03-06",
        "reason": "The user asked what is on their calendar on Friday.",
    },
    {
        "start_date": "2026-03-09",
        "end_date": "2026-03-15",
        "reason": "The user asked whether they have a free evening next week.",
    },
]


def list_events(arguments: ListEventsInput, local_tz: ZoneInfo, now: dt.datetime) -> str:
    events = CALENDAR.list_events(arguments.start_date, arguments.end_date, local_tz, now.date())
    return json.dumps({"events": events[:MAX_EVENTS], "truncated": len(events) > MAX_EVENTS})


def cards(result: str) -> list[dict]:
    return [
        {"kind": "event", "id": event["id"], "title": event["title"], "start": event["start"], "end": event["end"]}
        for event in json.loads(result)["events"]
    ]


def day(date: dt.date) -> str:
    return f"{date:%a, %b} {date.day}"


def describe(arguments: ListEventsInput) -> str:
    if arguments.start_date == arguments.end_date:
        return f"Looked at your calendar for {day(arguments.start_date)}"
    return f"Looked at your calendar from {day(arguments.start_date)} to {day(arguments.end_date)}"


CALENDAR_LIST_EVENTS = {
    "definition": {
        "name": NAME,
        "description": DESCRIPTION,
        "strict": True,
        "input_schema": anthropic.transform_schema(ListEventsInput),
        "input_examples": INPUT_EXAMPLES,
    },
    "input_model": ListEventsInput,
    "run": list_events,
    "cards": cards,
    "is_write": False,
    "label": "Look at your calendar",
    "service": SERVICE,
    "doing": "Checking your calendar",
    "describe": describe,
}
