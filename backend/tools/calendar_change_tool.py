"""The second write tool, `calendar_change_event`: what Claude sees, and the code that checks, describes and runs it."""
import datetime as dt
import re
from backend.core import config
from typing import Literal
from zoneinfo import ZoneInfo

import anthropic
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.core.errors import ToolError
from backend.tools import calendar_checks, calendar_tool
from backend.tools.calendar_write_tool import MAX_MINUTES, MAX_TITLE_CHARACTERS, span, zone_for

NAME = "calendar_change_event"
EVENT_ID = re.compile(r"[A-Za-z0-9_-]{1,1024}")

DESCRIPTION = f"""Changes or deletes one event that is already on the user's calendar. A \
change usually happens straight away and the result starts with "Done". A delete always \
waits in the user's app until they approve it with a tap, and so does a change when the \
result says it is waiting. Only say it happened when the result says Done. Use it when the user asks to move, \
reschedule, rename, shorten, lengthen, cancel or delete an event. Don't use it to add a new \
event, and don't use it to answer a question about the calendar.

event_id is the event's id, exactly as calendar_list_events returned it during this request. \
List the calendar first to get it. Never make an id up, and never reuse one from an earlier \
answer. If more than one event could be the one the user means, ask them which one instead \
of calling this tool. action is "change" or "delete".

For "change", give only what should be different, and null for everything else. new_title \
is the new name. new_date is the new day, written as YYYY-MM-DD: look it up in the list of \
coming dates, don't work it out. new_start_time is the new start, on a 24-hour clock, like \
19:00:00. new_duration_minutes is the new length, from 1 to {MAX_MINUTES}. A null keeps \
what the event has now, so moving an event keeps its length. time_zone is an IANA name such \
as America/Los_Angeles. Give it only when the user named a zone or a place for the new \
time. Otherwise give null, and the user's own time zone is used. For "delete", give null for \
all of these.

It changes the user's main calendar only. On a repeating event it changes only that one \
day's event. It can't move an all-day event, and it can't change guests, a location or \
notes. Call it once for each event. Once you call it the request is over, and the user is \
told what is waiting for their approval."""


class ChangeEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(description="The event's id, exactly as calendar_list_events returned it.")
    action: Literal["change", "delete"] = Field(description="change to move or rename the event, delete to remove it.")
    new_title: str | None = Field(description="The new name, or null to keep the name.")
    new_date: dt.date | None = Field(description="The new day, as YYYY-MM-DD, or null to keep the day.")
    new_start_time: dt.time | None = Field(
        description="The new start, on a 24-hour clock, like 19:00:00, or null to keep the start time."
    )
    new_duration_minutes: int | None = Field(description="The new length in minutes, or null to keep the length.")
    time_zone: str | None = Field(
        description="An IANA time zone name, only when the user named a zone or a place for the new time. "
        "Otherwise null."
    )
    user_confirmed: bool = Field(default=False, description=calendar_checks.CONFIRMED)
    reason: str = Field(description="One short sentence on why this call is needed.")

    @model_validator(mode="after")
    def check_limits(self):
        if not EVENT_ID.fullmatch(self.event_id):
            raise ValueError("event_id is not an id that calendar_list_events returns")
        if self.action == "delete":
            return self
        if self.new_title is not None:
            if not self.new_title.strip():
                raise ValueError("new_title is empty")
            if len(self.new_title) > MAX_TITLE_CHARACTERS:
                raise ValueError(f"new_title is longer than {MAX_TITLE_CHARACTERS} characters")
        if self.new_duration_minutes is not None and not 1 <= self.new_duration_minutes <= MAX_MINUTES:
            raise ValueError(f"new_duration_minutes must be between 1 and {MAX_MINUTES}")
        if (self.new_title, self.new_date, self.new_start_time, self.new_duration_minutes) == (None,) * 4:
            raise ValueError("a change needs a new title, date, start time or duration")
        return self


INPUT_EXAMPLES = [
    {
        "event_id": "4q8e7n2c1b5s9d0f3g6h7j8k9m",
        "action": "change",
        "new_title": None,
        "new_date": "2026-03-07",
        "new_start_time": "18:30:00",
        "new_duration_minutes": None,
        "time_zone": None,
        "user_confirmed": False,
        "reason": "The user asked to move dinner with Alex to Saturday at 6:30.",
    },
    {
        "event_id": "7t2v9x4z6a1c3e5g8i0k2m4o6q",
        "action": "delete",
        "new_title": None,
        "new_date": None,
        "new_start_time": None,
        "new_duration_minutes": None,
        "time_zone": None,
        "user_confirmed": False,
        "reason": "The user asked to cancel Tuesday's dentist appointment.",
    },
]


def prepare(arguments: ChangeEventInput, local_tz: ZoneInfo, now: dt.datetime) -> dict:
    event = calendar_tool.CALENDAR.get_event(arguments.event_id, local_tz, now.date())
    was = {"title": event["title"], "start": event["start"], "end": event["end"]}
    if arguments.action == "delete":
        return {"action": "delete", "event_id": event["id"], "was": was}

    write = {"action": "change", "event_id": event["id"], "was": was}
    write.update(title=None, start=None, end=None, time_zone=None)
    if arguments.new_title is not None and arguments.new_title.strip() != event["title"]:
        write["title"] = arguments.new_title.strip()

    if arguments.new_date or arguments.new_start_time or arguments.new_duration_minutes:
        if event["all_day"]:
            raise ToolError(
                "That is an all-day event, and this tool can't move those. Calling it again won't help: "
                "tell the user to move it in their calendar app."
            )
        zone = zone_for(arguments.time_zone, local_tz)
        old_start, old_end = dt.datetime.fromisoformat(event["start"]), dt.datetime.fromisoformat(event["end"])
        in_zone = old_start.astimezone(zone)
        new_time = arguments.new_start_time or in_zone.time()
        start = dt.datetime.combine(arguments.new_date or in_zone.date(), new_time.replace(tzinfo=None), tzinfo=zone)
        length = old_end - old_start
        if arguments.new_duration_minutes:
            length = dt.timedelta(minutes=arguments.new_duration_minutes)
        end = (start.astimezone(dt.timezone.utc) + length).astimezone(zone)
        if start != old_start and start < now:
            raise ToolError(
                "That new start time has already passed. If the user meant a later day, look it up in the "
                "list of coming dates and call the tool again. Otherwise ask them which day they meant."
            )
        if (start, end) != (old_start, old_end):
            clashes = calendar_checks.check(start, end, local_tz, now, arguments.user_confirmed, ignore_id=event["id"])
            write.update(start=start.isoformat(), end=end.isoformat(), time_zone=zone.key,
                         overlaps=[clash["title"] for clash in clashes])

    if write["title"] is None and write["start"] is None:
        raise ToolError(
            "The event is already like that, so there is nothing to change. Calling the tool again with the "
            "same values won't help: tell the user, or ask what they want different."
        )
    return write


def summarize(write: dict) -> str:
    was = write["was"]
    before = span(was["start"], was["end"])
    if write["action"] == "delete":
        return f"Delete “{was['title']}” ({before}) from your calendar"
    if write["start"] is None:
        return f"Rename “{was['title']}” ({before}) to “{write['title']}”"
    after = f"{span(write['start'], write['end'])} ({write['time_zone']})" + "".join(
        f", overlapping “{title}”" for title in write.get("overlaps", [])
    )
    if write["title"] is None:
        return f"Move “{was['title']}” from {before} to {after}"
    return f"Change “{was['title']}” ({before}) to “{write['title']}”, {after}"


def change_event(write: dict) -> str:
    if write["action"] == "delete":
        calendar_tool.CALENDAR.delete_event(write["event_id"])
        return "Deleted from your calendar."
    start = dt.datetime.fromisoformat(write["start"]) if write["start"] else None
    end = dt.datetime.fromisoformat(write["end"]) if write["end"] else None
    calendar_tool.CALENDAR.update_event(write["event_id"], write["title"], start, end, write["time_zone"])
    return "Changed on your calendar."


CALENDAR_CHANGE_EVENT = {
    "definition": {
        "name": NAME,
        "description": DESCRIPTION,
        "input_schema": anthropic.transform_schema(ChangeEventInput),
        "input_examples": INPUT_EXAMPLES,
    },
    "input_model": ChangeEventInput,
    "prepare": prepare,
    "summarize": summarize,
    "run": change_event,
    "kind": lambda write: write["action"],
    "is_write": True,
    "runs_now": lambda write: config.CALENDAR_ON_ITS_OWN == "on" and write["action"] == "change",
    "label": "Change or delete a calendar event",
    "service": calendar_tool.SERVICE,
    "doing": "Drafting the change for your approval",
}
