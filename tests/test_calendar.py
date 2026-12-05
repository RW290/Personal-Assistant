"""The calendar tool and the made-up calendar behind it."""
import datetime as dt
import json
import unittest
from zoneinfo import ZoneInfo

import calendar_tool
import fake_calendar
from calendar_tool import CALENDAR_LIST_EVENTS, ListEventsInput

NEW_YORK = ZoneInfo("America/New_York")
FRIDAY = 4  # Monday is 0


class TheToolDefinition(unittest.TestCase):
    """The parts of README's "Tool design rules" that code can check."""

    definition = CALENDAR_LIST_EVENTS["definition"]

    def test_the_name_starts_with_the_service(self):
        self.assertEqual(self.definition["name"], "calendar_list_events")

    def test_the_description_has_at_least_four_sentences(self):
        self.assertGreaterEqual(self.definition["description"].count(". "), 4)

    def test_strict_mode_is_on_and_the_schema_fits_it(self):
        schema = self.definition["input_schema"]
        self.assertIs(self.definition["strict"], True)
        self.assertIs(schema["additionalProperties"], False)
        # Every argument is required, the reason included.
        self.assertEqual(sorted(schema["required"]), ["end_date", "reason", "start_date"])
        self.assertEqual(sorted(schema["properties"]), ["end_date", "reason", "start_date"])
        # Dates are YYYY-MM-DD strings.
        self.assertEqual(schema["properties"]["start_date"]["format"], "date")
        self.assertEqual(schema["properties"]["end_date"]["format"], "date")
        # The limits strict mode rejects must not have slipped into the schema.
        text = json.dumps(schema)
        for unsupported in ("minimum", "maximum", "minLength", "maxLength", "multipleOf"):
            self.assertNotIn(unsupported, text)

    def test_every_input_example_passes_the_schema(self):
        # An example that doesn't fit makes the API answer 400.
        examples = self.definition["input_examples"]
        self.assertGreaterEqual(len(examples), 1)
        for example in examples:
            ListEventsInput.model_validate(example)

    def test_the_definition_is_plain_data_with_fixed_example_dates(self):
        # It is sent to the API as JSON, and it must be identical on every request or the
        # prompt cache never hits. So the example dates are written out, not worked out.
        json.dumps(self.definition)
        self.assertEqual(self.definition["input_examples"][0]["start_date"], "2026-03-06")

    def test_a_range_longer_than_the_limit_is_refused(self):
        ListEventsInput(start_date="2026-03-01", end_date="2026-03-31", reason="A month.")  # 31 days: fine
        with self.assertRaises(ValueError):
            ListEventsInput(start_date="2026-03-01", end_date="2026-04-01", reason="Too long.")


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
            self.assertIsNotNone(starts.utcoffset())  # an exact moment, offset included
            self.assertLess(starts, ends)
        starts = [dt.datetime.fromisoformat(event["start"]) for event in result["events"]]
        self.assertEqual(starts, sorted(starts))  # earliest first

    def test_times_are_clock_times_in_my_time_zone(self):
        los_angeles = ZoneInfo("America/Los_Angeles")
        now = dt.datetime(2026, 3, 4, 9, 0, tzinfo=los_angeles)
        friday = ListEventsInput(start_date="2026-03-06", end_date="2026-03-06", reason="Friday.")

        (event,) = json.loads(calendar_tool.list_events(friday, los_angeles, now))["events"]

        self.assertEqual(event["start"], "2026-03-06T19:00:00-08:00")


class TheFakeCalendar(unittest.TestCase):
    def test_every_friday_in_the_next_two_weeks_has_an_event_whatever_today_is(self):
        first_day = dt.date(2026, 3, 1)
        for offset in range(28):  # four weeks of possible "todays", so every weekday is covered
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
        today = dt.date(2026, 3, 4)  # a Wednesday; the first Sunday is left empty
        sunday = dt.date(2026, 3, 8)
        self.assertEqual(fake_calendar.list_events(sunday, sunday, NEW_YORK, today), [])


if __name__ == "__main__":
    unittest.main()
