"""Sense checks before a calendar write is proposed: does it clash with something already there, and does the time
look like a slip (3 am, or a 10-hour coffee)? A check that finds something stops the proposal and hands Claude a
question to ask me instead. When I've already answered it ("keep both", "yes, 5 am"), Claude calls the tool again
with user_confirmed true and the proposal goes ahead, with any clash named on the card."""
import datetime as dt
import logging
from zoneinfo import ZoneInfo

from backend.core.errors import ToolError
from backend.tools import calendar_tool

EARLIEST_USUAL_HOUR = 6  # a start from midnight to 5:59 am is asked about
LONGEST_USUAL_MINUTES = 8 * 60

log = logging.getLogger("assistant")

CONFIRMED = (
    "user_confirmed: true only when the user has already answered your question about this exact event, for "
    "example said to keep both events or that the early time is right. Otherwise false."
)


def is_all_day(event: dict) -> bool:
    start, end = dt.datetime.fromisoformat(event["start"]), dt.datetime.fromisoformat(event["end"])
    return start.time() == dt.time.min and end.time() == dt.time.min and end > start


def overlaps(start: dt.datetime, end: dt.datetime, local_tz: ZoneInfo, now: dt.datetime,
             ignore_id: str | None = None) -> list[dict]:
    """Timed events that overlap start..end. All-day events (birthdays, holidays) don't count as clashes.
    If the calendar can't be read, the check is skipped rather than blocking the proposal."""
    first, last = start.astimezone(local_tz).date(), end.astimezone(local_tz).date()
    try:
        events = calendar_tool.CALENDAR.list_events(first, last, local_tz, now.date())
    except ToolError:
        log.warning("calendar checks: couldn't read the calendar, so clashes weren't checked")
        return []
    found = []
    for event in events:
        if event["id"] == ignore_id or is_all_day(event):
            continue
        if dt.datetime.fromisoformat(event["start"]) < end and dt.datetime.fromisoformat(event["end"]) > start:
            found.append({"title": event["title"], "start": event["start"], "end": event["end"]})
    return found


def clock(moment: dt.datetime) -> str:
    return f"{moment.hour % 12 or 12}:{moment:%M %p}"


def questions(start: dt.datetime, end: dt.datetime, clashes: list[dict], local_tz: ZoneInfo) -> list[str]:
    asked = []
    for clash in clashes:
        begins, ends = dt.datetime.fromisoformat(clash["start"]), dt.datetime.fromisoformat(clash["end"])
        asked.append(
            f"It overlaps “{clash['title']}” ({begins:%a} {clock(begins)} to {clock(ends)}), already on the calendar: "
            "ask whether to keep both, pick another time, or move or cancel the one that's there."
        )
    local = start.astimezone(local_tz)
    if local.hour < EARLIEST_USUAL_HOUR:
        asked.append(f"It starts at {clock(local)}, which is unusual: ask whether they meant that time or the "
                     "afternoon or evening.")
    if (end - start) > dt.timedelta(minutes=LONGEST_USUAL_MINUTES):
        asked.append(f"It lasts {int((end - start).total_seconds() // 3600)} hours: ask whether that length is right.")
    return asked


def check(start: dt.datetime, end: dt.datetime, local_tz: ZoneInfo, now: dt.datetime, confirmed: bool,
          ignore_id: str | None = None) -> list[dict]:
    """Raises a ToolError with the question to ask, unless the user already confirmed. Returns the clashes."""
    clashes = overlaps(start, end, local_tz, now, ignore_id)
    asked = questions(start, end, clashes, local_tz)
    if asked and not confirmed:
        raise ToolError(
            "Don't propose this yet. " + " ".join(asked) + " Ask the user in one short question and wait for the "
            "answer. If they confirm, call the tool again with the same details and user_confirmed true."
        )
    return clashes


def clash_note(clashes: list[dict]) -> str:
    return "" if not clashes else " (overlaps " + ", ".join(f"“{clash['title']}”" for clash in clashes) + ")"
