"""A made-up calendar for demos. Every event and person is invented; never put real data here (the repo is public)."""
import datetime as dt
from zoneinfo import ZoneInfo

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


def add_event(title: str, start: dt.datetime, end: dt.datetime, time_zone: str) -> dict:
    event = {"id": f"fake-added-{len(ADDED) + 1}", "title": title, "start": start.isoformat(), "end": end.isoformat()}
    ADDED.append((start, event))
    return event


def list_events(start_date: dt.date, end_date: dt.date, local_tz: ZoneInfo, today: dt.date) -> list[dict]:
    found = []
    for event_id, week, weekday, start, end, title in EVENTS:
        day = today + dt.timedelta(days=7 * week + (weekday - today.weekday()) % 7)
        if not start_date <= day <= end_date:
            continue
        starts = dt.datetime.combine(day, dt.time.fromisoformat(start), tzinfo=local_tz)
        ends = dt.datetime.combine(day, dt.time.fromisoformat(end), tzinfo=local_tz)
        found.append((starts, {"id": event_id, "title": title, "start": starts.isoformat(), "end": ends.isoformat()}))
    for starts, event in ADDED:
        if start_date <= starts.astimezone(local_tz).date() <= end_date:
            shown = {**event, "start": starts.astimezone(local_tz).isoformat()}
            shown["end"] = dt.datetime.fromisoformat(event["end"]).astimezone(local_tz).isoformat()
            found.append((starts, shown))
    found.sort(key=lambda pair: pair[0])
    return [event for _, event in found]
