"""A made-up calendar that stands in for Google Calendar in tests and demos. Every event and person is invented."""
import datetime as dt
from zoneinfo import ZoneInfo

from backend.core.errors import ToolError
from backend.services.google_calendar import NO_SUCH_EVENT

MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY = range(7)

# id, week (0 is the seven days starting today, 1 the seven after), weekday, start, end, title.
EVENTS = [
    ("fake-01", 0, MONDAY, "09:30", "10:00", "Project check-in with Priya Raman"),
    ("fake-02", 0, TUESDAY, "14:00", "15:00", "Dentist appointment with Dr. Imani Castellanos"),
    ("fake-03", 0, WEDNESDAY, "12:30", "13:30", "Lunch with Theo Lindqvist"),
    ("fake-04", 0, THURSDAY, "18:00", "19:30", "Book club at Maya Okafor's place"),
    ("fake-05", 0, FRIDAY, "19:00", "21:00", "Dinner with Alex Moreau"),
    ("fake-06", 0, SATURDAY, "10:00", "11:30", "Farmers market with Jordan Bell"),
    ("fake-07", 1, MONDAY, "11:00", "11:30", "Call with Sam Whitfield"),
    ("fake-08", 1, TUESDAY, "09:00", "10:00", "Team planning meeting"),
    ("fake-09", 1, WEDNESDAY, "17:30", "18:30", "Climbing gym with Maya Okafor"),
    ("fake-10", 1, THURSDAY, "13:00", "14:00", "Coffee with Priya Raman"),
    ("fake-11", 1, FRIDAY, "15:00", "16:00", "Review slides with Theo Lindqvist"),
    ("fake-12", 1, FRIDAY, "20:00", "22:30", "Movie night with Jordan Bell"),
    ("fake-13", 1, SUNDAY, "12:00", "14:00", "Brunch with Alex Moreau"),
]

ADDED = []  # events approved while the server runs, kept in memory only
CHANGED = {}  # id -> the title, start and end an approved change gave it
DELETED = set()


def add_event(title: str, start: dt.datetime, end: dt.datetime, time_zone: str) -> dict:
    event = {"id": f"fake-added-{len(ADDED) + 1}", "title": title, "start": start.isoformat(), "end": end.isoformat()}
    ADDED.append((start, event))
    return event


def every_event(local_tz: ZoneInfo, today: dt.date) -> list[dict]:
    events = []
    for event_id, week, weekday, start, end, title in EVENTS:
        day = today + dt.timedelta(days=7 * week + (weekday - today.weekday()) % 7)
        starts = dt.datetime.combine(day, dt.time.fromisoformat(start), tzinfo=local_tz)
        ends = dt.datetime.combine(day, dt.time.fromisoformat(end), tzinfo=local_tz)
        events.append({"id": event_id, "title": title, "start": starts.isoformat(), "end": ends.isoformat()})
    events += [event for _, event in ADDED]
    events = [{**event, **CHANGED.get(event["id"], {})} for event in events if event["id"] not in DELETED]
    for event in events:
        for edge in ("start", "end"):
            event[edge] = dt.datetime.fromisoformat(event[edge]).astimezone(local_tz).isoformat()
    return sorted(events, key=lambda event: dt.datetime.fromisoformat(event["start"]))


def list_events(start_date: dt.date, end_date: dt.date, local_tz: ZoneInfo, today: dt.date) -> list[dict]:
    return [
        event
        for event in every_event(local_tz, today)
        if start_date <= dt.datetime.fromisoformat(event["start"]).date() <= end_date
    ]


def get_event(event_id: str, local_tz: ZoneInfo, today: dt.date) -> dict:
    for event in every_event(local_tz, today):
        if event["id"] == event_id:
            return {**event, "all_day": False}
    raise ToolError(NO_SUCH_EVENT)


def update_event(
    event_id: str, title: str | None, start: dt.datetime | None, end: dt.datetime | None, time_zone: str | None
) -> None:
    if event_id in DELETED:
        raise ToolError(NO_SUCH_EVENT)
    change = CHANGED.setdefault(event_id, {})
    if title is not None:
        change["title"] = title
    if start is not None and end is not None:
        change["start"], change["end"] = start.isoformat(), end.isoformat()


def delete_event(event_id: str) -> None:
    if event_id in DELETED:
        raise ToolError(NO_SUCH_EVENT)
    DELETED.add(event_id)


def reset() -> None:
    ADDED.clear()
    CHANGED.clear()
    DELETED.clear()
