"""The first write tool, `calendar_add_event`: what Claude sees, and the code that checks, describes and runs it."""
import datetime as dt
from backend.core import config
from zoneinfo import ZoneInfo

import anthropic
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.core.errors import ToolError
from backend.services.task_parser import get_timezone
from backend.tools import calendar_checks, calendar_tool

NAME = "calendar_add_event"
MAX_MINUTES = 24 * 60
MAX_TITLE_CHARACTERS = 200

DESCRIPTION = f"""Adds one new event to the user's calendar. Usually it is added straight \
away and the result starts with "Done"; when it isn't, it waits in the user's app for their \
tap and the result says so. Only say it was added when the result says Done. Use it when the user asks to add, schedule or put something on their calendar. \
Don't use it to change, move or cancel an event that already exists, and don't use it to \
answer a question about the calendar.

title is what the event is called, in the user's words. date is the day it starts, written \
as YYYY-MM-DD: look the day up in the list of coming dates, don't work it out. start_time is \
when it starts, on a 24-hour clock, like 19:00:00. duration_minutes is how long it lasts, \
from 1 to {MAX_MINUTES}: use what the user said, and 60 when they didn't say. time_zone is \
an IANA name such as America/Los_Angeles. Give it only when the user named a zone or a place \
for the time. Otherwise give null, and the user's own time zone is used.

If the user didn't give a day or a start time, don't guess: ask them one short question \
instead of calling this tool. Call it once for each event.

Before proposing, the tool checks the calendar: if the new event overlaps one already there, \
starts between midnight and 6 am, or lasts over 8 hours, it proposes nothing and tells you \
what to ask the user. Ask, and call it again with user_confirmed true only after they confirm.

It can't add all-day events, repeating events, guests, a location or notes, and it adds to \
the user's main calendar only. Once you call it the request is over, and the user is told \
what is waiting for their approval."""


class AddEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(description="What the event is called, in the user's words.")
    date: dt.date = Field(description="The day it starts, as YYYY-MM-DD.")
    start_time: dt.time = Field(description="When it starts, on a 24-hour clock, like 19:00:00.")
    duration_minutes: int = Field(description="How long it lasts, in minutes. Use 60 when the user didn't say.")
    time_zone: str | None = Field(
        description="An IANA time zone name, only when the user named a zone or a place for the time. Otherwise null."
    )
    user_confirmed: bool = Field(default=False, description=calendar_checks.CONFIRMED)
    reason: str = Field(description="One short sentence on why this call is needed.")

    @model_validator(mode="after")
    def check_limits(self):
        if not self.title.strip():
            raise ValueError("title is empty")
        if len(self.title) > MAX_TITLE_CHARACTERS:
            raise ValueError(f"title is longer than {MAX_TITLE_CHARACTERS} characters")
        if not 1 <= self.duration_minutes <= MAX_MINUTES:
            raise ValueError(f"duration_minutes must be between 1 and {MAX_MINUTES}")
        return self


INPUT_EXAMPLES = [
    {
        "title": "Dinner with Alex",
        "date": "2026-03-06",
        "start_time": "19:00:00",
        "duration_minutes": 60,
        "time_zone": None,
        "user_confirmed": False,
        "reason": "The user asked to put dinner with Alex on their calendar on Friday at 7.",
    },
    {
        "title": "Call with the Seattle team",
        "date": "2026-03-10",
        "start_time": "15:00:00",
        "duration_minutes": 30,
        "time_zone": "America/Los_Angeles",
        "user_confirmed": False,
        "reason": "The user asked for a half-hour call on Tuesday at 3 pm Pacific.",
    },
]


def zone_for(name: str | None, local_tz: ZoneInfo) -> ZoneInfo:
    if not name:
        return local_tz
    zone = get_timezone(name)
    if zone is None:
        raise ToolError(
            f"{name} is not a time zone name. Use an IANA name such as America/Los_Angeles, "
            "or null for the user's own time zone, and call the tool again."
        )
    return zone


def prepare(arguments: AddEventInput, local_tz: ZoneInfo, now: dt.datetime) -> dict:
    zone = zone_for(arguments.time_zone, local_tz)
    start = dt.datetime.combine(arguments.date, arguments.start_time.replace(tzinfo=None), tzinfo=zone)
    if start < now:
        raise ToolError(
            "That start time has already passed. If the user meant a later day, look it up in the list of "
            "coming dates and call the tool again. Otherwise ask them which day they meant."
        )
    # Through UTC, so an event that crosses a daylight saving change still lasts as long as asked.
    end = (start.astimezone(dt.timezone.utc) + dt.timedelta(minutes=arguments.duration_minutes)).astimezone(zone)
    clashes = calendar_checks.check(start, end, local_tz, now, arguments.user_confirmed)
    return {"title": arguments.title.strip(), "start": start.isoformat(), "end": end.isoformat(), "time_zone": zone.key,
            "overlaps": [clash["title"] for clash in clashes]}


def clock(moment: dt.datetime) -> str:
    return f"{moment.hour % 12 or 12}:{moment:%M %p}"


def span(start: str, end: str) -> str:
    start, end = dt.datetime.fromisoformat(start), dt.datetime.fromisoformat(end)
    until = clock(end) if end.date() == start.date() else f"{end:%a, %b} {end.day}, {clock(end)}"
    return f"{start:%a, %b} {start.day}, {clock(start)} to {until}"


def summarize(event: dict) -> str:
    clashes = "".join(f", overlapping “{title}”" for title in event.get("overlaps", []))
    return f"Add “{event['title']}” to your calendar on {span(event['start'], event['end'])} ({event['time_zone']}){clashes}"


def add_event(event: dict) -> str:
    calendar_tool.CALENDAR.add_event(
        event["title"],
        dt.datetime.fromisoformat(event["start"]),
        dt.datetime.fromisoformat(event["end"]),
        event["time_zone"],
    )
    return "Added to your calendar."


CALENDAR_ADD_EVENT = {
    "definition": {
        "name": NAME,
        "description": DESCRIPTION,
        "strict": True,
        "input_schema": anthropic.transform_schema(AddEventInput),
        "input_examples": INPUT_EXAMPLES,
    },
    "input_model": AddEventInput,
    "prepare": prepare,
    "summarize": summarize,
    "run": add_event,
    "kind": lambda write: "add",
    "is_write": True,
    "runs_now": lambda write: config.CALENDAR_ON_ITS_OWN == "on",
    "label": "Add a calendar event",
    "service": calendar_tool.SERVICE,
    "doing": "Drafting the event for your approval",
}
