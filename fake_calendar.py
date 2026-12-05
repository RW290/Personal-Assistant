"""A made-up calendar, for demos and for building the agent before Google sign-in exists.

Every event and every person here is invented. Nothing in this file comes from a real
calendar, and nothing here should ever be replaced with real data: the repo is public.

The events aren't pinned to fixed dates. Each one says which week it falls in (0 is the
seven days starting today, 1 is the seven days after that) and which weekday, and the
actual date is worked out from today's date every time someone asks. That way the next
two weeks always have events, and both upcoming Fridays always have something on them.
"""
import datetime as dt
from zoneinfo import ZoneInfo

MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY = range(7)

# id, week (0 or 1), weekday, start "HH:MM", end "HH:MM", title.
# The first Sunday and the second Saturday are left empty on purpose, so "nothing on
# your calendar that day" can be tried too.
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


def list_events(start_date: dt.date, end_date: dt.date, local_tz: ZoneInfo, today: dt.date) -> list[dict]:
    """The made-up events from start_date to end_date (both included), earliest first.

    `today` is today's date where I am, and `local_tz` is my time zone: event times are
    clock times there. Each event comes back as a plain dict with an id, a title, and a
    start and end as ISO date-times with the right offset, e.g. 2026-03-06T19:00:00-05:00.
    """
    found = []
    for event_id, week, weekday, start, end, title in EVENTS:
        # Days from today to this event: whole weeks first, then on to the right weekday.
        day = today + dt.timedelta(days=7 * week + (weekday - today.weekday()) % 7)
        if not start_date <= day <= end_date:
            continue
        starts = dt.datetime.combine(day, dt.time.fromisoformat(start), tzinfo=local_tz)
        ends = dt.datetime.combine(day, dt.time.fromisoformat(end), tzinfo=local_tz)
        found.append((starts, {"id": event_id, "title": title, "start": starts.isoformat(), "end": ends.isoformat()}))
    found.sort(key=lambda pair: pair[0])  # by start time
    return [event for _, event in found]
