"""The calendar tool and the made-up calendar behind it."""
import datetime as dt
import json
import unittest
from zoneinfo import ZoneInfo

from backend.tools import calendar_tool
from backend.tools.calendar_tool import CALENDAR_LIST_EVENTS, ListEventsInput
from backend.tools.calendar_write_tool import CALENDAR_ADD_EVENT, AddEventInput
from tests import fake_calendar

NEW_YORK = ZoneInfo("America/New_York")
FRIDAY = 4  # Monday is 0


class TheToolDefinition(unittest.TestCase):
    definition = CALENDAR_LIST_EVENTS["definition"]

    def test_the_name_starts_with_the_service(self):
        self.assertEqual(self.definition["name"], "calendar_list_events")

    def test_the_description_has_at_least_four_sentences(self):
        self.assertGreaterEqual(self.definition["description"].count(". "), 4)

    def test_a_read_is_not_strict_but_its_schema_still_fits_strict_mode(self):
        schema = self.definition["input_schema"]
        self.assertNotIn("strict", self.definition)
        self.assertIs(schema["additionalProperties"], False)
        self.assertEqual(sorted(schema["required"]), ["end_date", "reason", "start_date"])
        self.assertEqual(sorted(schema["properties"]), ["end_date", "reason", "start_date"])
        self.assertEqual(schema["properties"]["start_date"]["format"], "date")
        self.assertEqual(schema["properties"]["end_date"]["format"], "date")
        text = json.dumps(schema)
        for unsupported in ("minimum", "maximum", "minLength", "maxLength", "multipleOf"):
            self.assertNotIn(unsupported, text)

    def test_every_input_example_passes_the_schema(self):
        examples = self.definition["input_examples"]
        self.assertGreaterEqual(len(examples), 1)
        for example in examples:
            ListEventsInput.model_validate(example)

    def test_the_definition_is_plain_data_with_fixed_example_dates(self):
        json.dumps(self.definition)
        self.assertEqual(self.definition["input_examples"][0]["start_date"], "2026-03-06")

    def test_a_range_longer_than_the_limit_is_refused(self):
        ListEventsInput(start_date="2026-03-01", end_date="2026-03-31", reason="A month.")
        with self.assertRaises(ValueError):
            ListEventsInput(start_date="2026-03-01", end_date="2026-04-01", reason="Too long.")



class TheAddToolDefinition(unittest.TestCase):
    definition = CALENDAR_ADD_EVENT["definition"]
    FIELDS = ["date", "duration_minutes", "reason", "start_time", "time_zone", "title"]

    def test_the_name_starts_with_the_service_and_it_is_a_write_tool(self):
        self.assertEqual(self.definition["name"], "calendar_add_event")
        self.assertIs(CALENDAR_ADD_EVENT["is_write"], True)
        self.assertIs(CALENDAR_LIST_EVENTS["is_write"], False)

    def test_the_description_says_it_only_proposes(self):
        self.assertGreaterEqual(self.definition["description"].count(". "), 4)
        self.assertIn("Only say it was added when the result says Done.", self.definition["description"])

    def test_strict_mode_is_on_and_the_schema_fits_it(self):
        schema = self.definition["input_schema"]
        self.assertIs(self.definition["strict"], True)
        self.assertIs(schema["additionalProperties"], False)
        self.assertEqual(sorted(schema["required"]), self.FIELDS)
        # user_confirmed is the one optional field: false unless the user already answered a clash question.
        self.assertEqual(sorted(schema["properties"]), sorted(self.FIELDS + ["user_confirmed"]))
        self.assertEqual(schema["properties"]["date"]["format"], "date")
        self.assertEqual(schema["properties"]["start_time"]["format"], "time")
        text = json.dumps(schema)
        for unsupported in ("minimum", "maximum", "minLength", "maxLength", "multipleOf"):
            self.assertNotIn(unsupported, text)

    def test_every_input_example_passes_the_schema(self):
        for example in self.definition["input_examples"]:
            AddEventInput.model_validate(example)

    def test_the_definition_is_plain_data_with_fixed_example_dates(self):
        json.dumps(self.definition)
        self.assertEqual(self.definition["input_examples"][0]["date"], "2026-03-06")

    def test_limits_a_schema_cannot_express_are_checked_in_code(self):
        good = self.definition["input_examples"][0]
        for change in ({"title": "   "}, {"title": "x" * 201}, {"duration_minutes": 0}, {"duration_minutes": 1441}):
            with self.assertRaises(ValueError):
                AddEventInput.model_validate({**good, **change})


class TheToolResult(unittest.TestCase):
    def test_each_event_has_only_an_id_title_start_and_end(self):
        now = dt.datetime(2026, 3, 4, 9, 0, tzinfo=NEW_YORK)
        arguments = ListEventsInput(start_date="2026-03-04", end_date="2026-03-17", reason="Two weeks.")

        result = json.loads(calendar_tool.list_events(arguments, NEW_YORK, now))

        self.assertEqual(sorted(result), ["events", "truncated"])
        self.assertIs(result["truncated"], False)
        self.assertEqual(len(result["events"]), len(fake_calendar.EVENTS))
        for event in result["events"]:
            self.assertEqual(sorted(event), ["end", "id", "start", "title"])
            starts, ends = dt.datetime.fromisoformat(event["start"]), dt.datetime.fromisoformat(event["end"])
            self.assertIsNotNone(starts.utcoffset())
            self.assertLess(starts, ends)
        starts = [dt.datetime.fromisoformat(event["start"]) for event in result["events"]]
        self.assertEqual(starts, sorted(starts))

    def test_times_are_clock_times_in_my_time_zone(self):
        los_angeles = ZoneInfo("America/Los_Angeles")
        now = dt.datetime(2026, 3, 4, 9, 0, tzinfo=los_angeles)
        friday = ListEventsInput(start_date="2026-03-06", end_date="2026-03-06", reason="Friday.")

        (event,) = json.loads(calendar_tool.list_events(friday, los_angeles, now))["events"]

        self.assertEqual(event["start"], "2026-03-06T19:00:00-08:00")


class TheFakeCalendar(unittest.TestCase):
    def test_every_friday_in_the_next_two_weeks_has_an_event_whatever_today_is(self):
        first_day = dt.date(2026, 3, 1)
        for offset in range(28):
            today = first_day + dt.timedelta(days=offset)
            window = [today + dt.timedelta(days=i) for i in range(14)]
            for day in window:
                events = fake_calendar.list_events(day, day, NEW_YORK, today)
                if day.weekday() == FRIDAY:
                    self.assertTrue(events, f"nothing on Friday {day} when today is {today}")

    def test_all_events_fall_in_the_next_two_weeks(self):
        today = dt.date(2026, 3, 4)
        everything = fake_calendar.list_events(dt.date.min, dt.date.max, NEW_YORK, today)
        in_two_weeks = fake_calendar.list_events(today, today + dt.timedelta(days=13), NEW_YORK, today)
        self.assertEqual(everything, in_two_weeks)
        self.assertEqual(len(everything), len(fake_calendar.EVENTS))

    def test_ids_are_unique_and_stay_the_same_from_day_to_day(self):
        ids = [event[0] for event in fake_calendar.EVENTS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_a_day_with_nothing_on_it_gives_an_empty_list(self):
        today = dt.date(2026, 3, 4)
        sunday = dt.date(2026, 3, 8)
        self.assertEqual(fake_calendar.list_events(sunday, sunday, NEW_YORK, today), [])


if __name__ == "__main__":
    unittest.main()
