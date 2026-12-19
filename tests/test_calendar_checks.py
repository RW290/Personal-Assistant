"""The calendar sense checks: clashes with events already there, very early starts and very long events stop a
proposal with a question, until the user confirms. All on the made-up calendar."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from backend.core.errors import ToolError
from backend.tools import calendar_change_tool, calendar_checks, calendar_tool, calendar_write_tool
from tests import fake_calendar

TZ = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=TZ)  # a Wednesday; the made-up Friday dinner is 7 to 9 pm


def add(**changes):
    arguments = {"title": "Coffee with Sam", "date": "2026-03-06", "start_time": "19:30:00", "duration_minutes": 60,
                 "time_zone": None, "reason": "Asked."} | changes
    return calendar_write_tool.prepare(calendar_write_tool.AddEventInput.model_validate(arguments), TZ, NOW)


class Checks(unittest.TestCase):
    def setUp(self):
        fake_calendar.reset()
        self.saved = calendar_tool.CALENDAR
        calendar_tool.CALENDAR = fake_calendar

    def tearDown(self):
        calendar_tool.CALENDAR = self.saved
        fake_calendar.reset()

    def test_a_clash_stops_the_proposal_with_a_question_naming_the_event(self):
        with self.assertRaises(ToolError) as raised:
            add()
        said = str(raised.exception)
        self.assertIn("Dinner with Alex Moreau", said)
        self.assertIn("keep both", said)
        self.assertIn("user_confirmed true", said)

    def test_once_confirmed_it_is_proposed_and_the_card_names_the_clash(self):
        write = add(user_confirmed=True)
        self.assertEqual(write["overlaps"], ["Dinner with Alex Moreau"])
        self.assertTrue(calendar_write_tool.summarize(write).endswith("overlapping “Dinner with Alex Moreau”"))

    def test_a_free_slot_goes_straight_through(self):
        write = add(start_time="12:00:00")
        self.assertEqual(write["overlaps"], [])
        self.assertNotIn("overlapping", calendar_write_tool.summarize(write))

    def test_back_to_back_is_not_a_clash(self):
        self.assertEqual(add(start_time="21:00:00")["overlaps"], [])
        self.assertEqual(add(start_time="18:00:00")["overlaps"], [])

    def test_a_3_am_start_is_asked_about(self):
        with self.assertRaises(ToolError) as raised:
            add(start_time="03:00:00")
        self.assertIn("3:00 AM", str(raised.exception))
        self.assertEqual(add(start_time="03:00:00", user_confirmed=True)["overlaps"], [])

    def test_a_very_long_event_is_asked_about(self):
        with self.assertRaises(ToolError) as raised:
            add(start_time="08:00:00", duration_minutes=600)
        self.assertIn("10 hours", str(raised.exception))

    def test_all_day_events_are_not_clashes(self):
        event = {"id": "x", "title": "Mom's birthday", "start": "2026-03-06T00:00:00-05:00",
                 "end": "2026-03-07T00:00:00-05:00"}
        self.assertTrue(calendar_checks.is_all_day(event))

    def test_an_unreadable_calendar_skips_the_check_rather_than_blocking(self):
        class Down:
            @staticmethod
            def list_events(*args):
                raise ToolError("Couldn't reach Google Calendar.")

        calendar_tool.CALENDAR = Down
        start = dt.datetime(2026, 3, 6, 19, 30, tzinfo=TZ)
        self.assertEqual(calendar_checks.overlaps(start, start + dt.timedelta(hours=1), TZ, NOW), [])

    def test_moving_an_event_ignores_itself_but_not_others(self):
        def move(event_id, new_date, start_time, confirmed=False):
            arguments = calendar_change_tool.ChangeEventInput.model_validate({
                "event_id": event_id, "action": "change", "new_title": None, "new_date": new_date,
                "new_start_time": start_time, "new_duration_minutes": None, "time_zone": None,
                "user_confirmed": confirmed, "reason": "Asked.",
            })
            return calendar_change_tool.prepare(arguments, TZ, NOW)

        # The Friday dinner 30 minutes later overlaps only its old self, which doesn't count.
        self.assertEqual(move("fake-05", None, "19:30:00")["overlaps"], [])
        # Thursday's book club moved onto Friday at 7 lands on the dinner.
        with self.assertRaises(ToolError) as raised:
            move("fake-04", "2026-03-06", "19:00:00")
        self.assertIn("Dinner with Alex Moreau", str(raised.exception))
        write = move("fake-04", "2026-03-06", "19:00:00", confirmed=True)
        self.assertIn("overlapping “Dinner with Alex Moreau”", calendar_change_tool.summarize(write))
