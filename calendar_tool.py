"""The calendar read tool: `calendar_list_events`.

A tool has two halves. The definition is what Claude sees: a name, a description, and
the shape of the arguments. The code is what runs when Claude asks for the tool. Both
halves live here, bundled in one plain dict at the bottom (CALENDAR_LIST_EVENTS), which
is what the agent loop uses.

Built to README's "Tool design rules". The description is a first draft written with
Claude Code; I rewrite it in my own words.
"""
import datetime as dt
import json
from zoneinfo import ZoneInfo

import anthropic
from pydantic import BaseModel, ConfigDict, Field, model_validator

import fake_calendar
from config import CALENDAR_SOURCE

NAME = "calendar_list_events"
MAX_DAYS = 31  # the longest range one call may ask for
MAX_EVENTS = 50  # the most events one call returns

# Where the events come from, chosen by the CALENDAR_SOURCE setting. Each source is a
# function (start_date, end_date, local_tz, today) -> list of event dicts with exactly
# id, title, start and end. A later change adds "google" here.
SOURCES = {"fake": fake_calendar.list_events}

if CALENDAR_SOURCE not in SOURCES:
    # Refuse to start rather than quietly read a different calendar than the one asked for.
    raise RuntimeError(f"CALENDAR_SOURCE must be one of: {', '.join(SOURCES)}")

DESCRIPTION = f"""Lists the events on the user's calendar between two dates, including both \
dates. Use it whenever the user asks what is on their calendar, whether they are free, or \
when something is; always look here instead of guessing. It only reads: do not use it to \
add, change or delete an event. start_date and end_date are calendar days written as \
YYYY-MM-DD, in the user's own time zone. Give the same date twice to ask about a single \
day. One call can cover at most {MAX_DAYS} days, so ask about a longer stretch in several \
calls. It returns a JSON object: "events" is a list, earliest first, where each event has \
only an id, a title, and a start and an end written as ISO 8601 date-times with the user's \
UTC offset; "truncated" is true when more than {MAX_EVENTS} events matched and only the \
first {MAX_EVENTS} are returned. An empty list means nothing is on the calendar on those \
days. It reads the user's main calendar only, and it does not return locations, guests or \
notes, so say so if the user asks for those."""


class ListEventsInput(BaseModel):
    """The arguments Claude must send. Strict mode makes the API enforce this shape, and
    the loop validates with this same model, so the two can't drift apart."""

    # extra="forbid" writes "additionalProperties": false into the schema, which strict
    # mode requires. It also makes validation reject any argument not listed here.
    model_config = ConfigDict(extra="forbid")

    start_date: dt.date = Field(description="The first day to list, as YYYY-MM-DD.")
    end_date: dt.date = Field(
        description="The last day to list, as YYYY-MM-DD. It is included. Use the same date "
        "as start_date to list a single day."
    )
    reason: str = Field(description="One short sentence on why this call is needed.")

    @model_validator(mode="after")
    def check_range(self):
        # Checks a JSON schema can't express. They run whenever code validates the
        # arguments, and they don't change the schema Claude sees.
        if self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        if (self.end_date - self.start_date).days >= MAX_DAYS:
            raise ValueError(f"the range is longer than {MAX_DAYS} days")
        return self


# Examples of a good call: one day, then a week. The dates are fixed on purpose. The tool
# definition must stay byte-for-byte identical between requests so the prompt cache holds,
# so nothing here may depend on today's date. Each example must pass the schema, or the
# API answers 400; tests/test_calendar.py checks them.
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
    """Run the tool: fetch the events from the chosen calendar and return them as the JSON
    text Claude reads. `local_tz` and `now` come from code (the phone's time zone and the
    server's clock), never from the model."""
    events = SOURCES[CALENDAR_SOURCE](arguments.start_date, arguments.end_date, local_tz, now.date())
    return json.dumps({"events": events[:MAX_EVENTS], "truncated": len(events) > MAX_EVENTS})


CALENDAR_LIST_EVENTS = {
    # What Claude sees. This dict is sent to the API as is.
    "definition": {
        "name": NAME,
        "description": DESCRIPTION,
        # Strict mode: the API guarantees the arguments match input_schema.
        "strict": True,
        # transform_schema turns the Pydantic model into JSON Schema that strict mode accepts.
        "input_schema": anthropic.transform_schema(ListEventsInput),
        "input_examples": INPUT_EXAMPLES,
    },
    # What code uses.
    "input_model": ListEventsInput,  # validates the arguments Claude sent
    "run": list_events,  # runs the tool: (arguments, local_tz, now) -> text for Claude
    "is_write": False,  # a read tool: the loop may run it without asking me
}
