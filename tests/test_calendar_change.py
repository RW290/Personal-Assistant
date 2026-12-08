"""Changing and deleting a calendar event: the tool, the loop and the queue on the made-up calendar, then Google."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import httpx
from pydantic import ValidationError

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.errors import ToolError
from backend.services import google_auth, google_calendar
from backend.tools import calendar_change_tool
from backend.tools.calendar_change_tool import ChangeEventInput
from tests import fake_calendar
from tests.fake_google import all_day, timed
from tests.fake_model import FakeModel, answer, tool_call
from tests.test_google_calendar import GoogleCase

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FRIDAY = dt.date(2026, 3, 6)
SATURDAY = dt.date(2026, 3, 7)
FRIDAY_CALL = {"start_date": "2026-03-06", "end_date": "2026-03-06", "reason": "The user asked about Friday."}
DINNER_WAS = "“Dinner with Alex Moreau” (Fri, Mar 6, 7:00 PM to 9:00 PM)"


def call(event_id: str = "fake-05", action: str = "change", **new) -> dict:
    arguments = {"event_id": event_id, "action": action, "new_title": None, "new_date": None}
    arguments.update(new_start_time=None, new_duration_minutes=None, time_zone=None)
    return {**arguments, "reason": "The user asked for it.", **new}


def prepared(**new) -> dict:
    return calendar_change_tool.prepare(ChangeEventInput.model_validate(call(**new)), NEW_YORK, NOW)


class TheToolOnTheMadeUpCalendar(unittest.TestCase):
    def setUp(self):
        self.addCleanup(fake_calendar.reset)

    def test_moving_an_event_keeps_its_length(self):
        write = prepared(new_date="2026-03-07", new_start_time="18:30:00")

        self.assertEqual(write["start"], "2026-03-07T18:30:00-05:00")
        self.assertEqual(write["end"], "2026-03-07T20:30:00-05:00")
        self.assertIsNone(write["title"])
        self.assertEqual(
            calendar_change_tool.summarize(write),
            f"Move “Dinner with Alex Moreau” from Fri, Mar 6, 7:00 PM to 9:00 PM to "
            "Sat, Mar 7, 6:30 PM to 8:30 PM (America/New_York)",
        )

    def test_a_new_time_alone_keeps_the_day(self):
        write = prepared(new_start_time="20:00:00")

        self.assertEqual((write["start"], write["end"]), ("2026-03-06T20:00:00-05:00", "2026-03-06T22:00:00-05:00"))

    def test_a_new_length_alone_keeps_the_start(self):
        write = prepared(new_duration_minutes=45)

        self.assertEqual((write["start"], write["end"]), ("2026-03-06T19:00:00-05:00", "2026-03-06T19:45:00-05:00"))

    def test_a_rename_leaves_the_times_alone(self):
        write = prepared(new_title="  Dinner with Alex and Priya ")

        self.assertEqual((write["title"], write["start"], write["end"]), ("Dinner with Alex and Priya", None, None))
        self.assertEqual(calendar_change_tool.summarize(write), f"Rename {DINNER_WAS} to “Dinner with Alex and Priya”")

    def test_a_rename_and_a_move_are_one_change(self):
        write = prepared(new_title="Late dinner", new_start_time="21:00:00")

        self.assertEqual(
            calendar_change_tool.summarize(write),
            f"Change {DINNER_WAS} to “Late dinner”, Fri, Mar 6, 9:00 PM to 11:00 PM (America/New_York)",
        )

    def test_a_named_time_zone_is_where_the_new_time_is_read(self):
        write = prepared(new_start_time="17:00:00", time_zone="America/Los_Angeles")

        self.assertEqual((write["start"], write["time_zone"]), ("2026-03-06T17:00:00-08:00", "America/Los_Angeles"))

    def test_a_delete_says_which_event_goes(self):
        write = prepared(action="delete")

        self.assertEqual(write["action"], "delete")
        self.assertEqual(calendar_change_tool.summarize(write), f"Delete {DINNER_WAS} from your calendar")

    def test_a_delete_ignores_anything_new(self):
        write = prepared(action="delete", new_title="Something else")

        self.assertEqual(set(write), {"action", "event_id", "was"})

    def test_nothing_new_is_turned_down_before_the_calendar_is_read(self):
        with self.assertRaises(ValidationError) as caught:
            ChangeEventInput.model_validate(call())
        self.assertIn("a change needs a new title, date, start time or duration", str(caught.exception))

    def test_an_id_that_could_reach_another_address_is_turned_down(self):
        for event_id in ("../calendars", "abc/def", "abc?x=1", ""):
            with self.subTest(event_id), self.assertRaises(ValidationError):
                ChangeEventInput.model_validate(call(event_id=event_id, action="delete"))

    def test_the_same_values_as_now_are_not_a_change(self):
        with self.assertRaises(ToolError) as caught:
            prepared(new_title="Dinner with Alex Moreau", new_start_time="19:00:00")
        self.assertIn("already like that", str(caught.exception))

    def test_a_new_start_in_the_past_is_turned_down(self):
        with self.assertRaises(ToolError) as caught:
            prepared(new_date="2026-03-03")
        self.assertIn("already passed", str(caught.exception))

    def test_an_event_that_is_not_there_says_to_list_the_calendar_again(self):
        with self.assertRaises(ToolError) as caught:
            prepared(event_id="no-such-event", action="delete")
        self.assertEqual(str(caught.exception), google_calendar.NO_SUCH_EVENT)

    def test_a_time_zone_that_is_not_one_is_named(self):
        with self.assertRaises(ToolError) as caught:
            prepared(new_start_time="17:00:00", time_zone="Pacific")
        self.assertIn("Pacific is not a time zone name", str(caught.exception))


class ThroughTheLoopAndTheQueue(unittest.TestCase):
    def setUp(self):
        self.addCleanup(fake_calendar.reset)
        self.queue, self.actions = ApprovalQueue(), ActionLog()

    def ask(self, request: str, change: dict) -> dict:
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), tool_call("calendar_change_event", change)])
        return agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=self.actions, queue=self.queue)

    def on(self, day: dt.date) -> list[str]:
        return [event["title"] for event in fake_calendar.list_events(day, day, NEW_YORK, NOW.date())]

    def test_a_move_waits_in_the_queue_and_the_calendar_is_untouched(self):
        result = self.ask("Move dinner with Alex to Saturday", call(new_date="2026-03-07"))

        (item,) = self.queue.list()
        self.assertEqual((item.status, item.tool, item.service), ("pending", "calendar_change_event", "Google Calendar"))
        self.assertTrue(item.summary.startswith("Move “Dinner with Alex Moreau” from Fri, Mar 6"))
        self.assertEqual(result["answer"], f"Waiting for your tap in the app: {item.summary}.")
        self.assertEqual(result["waiting"], [item.id])
        self.assertEqual(self.on(FRIDAY), ["Dinner with Alex Moreau"])
        self.assertEqual(fake_calendar.CHANGED, {})

    def test_an_approved_move_changes_that_event_and_only_that(self):
        self.ask("Move dinner with Alex to Saturday", call(new_date="2026-03-07"))
        (item,) = self.queue.list()

        ok, result = agent.run_approved(item, self.actions)

        self.assertEqual((ok, result), (True, "Changed on your calendar."))
        self.assertEqual(self.on(FRIDAY), [])
        self.assertEqual(self.on(SATURDAY), ["Farmers market with Jordan Bell", "Dinner with Alex Moreau"])

    def test_an_approved_delete_removes_it(self):
        self.ask("Cancel dinner with Alex", call(action="delete"))
        (item,) = self.queue.list()
        self.assertEqual(self.on(FRIDAY), ["Dinner with Alex Moreau"])

        ok, result = agent.run_approved(item, self.actions)

        self.assertEqual((ok, result), (True, "Deleted from your calendar."))
        self.assertEqual(self.on(FRIDAY), [])

    def test_approving_a_delete_of_an_event_already_gone_fails_in_words(self):
        self.ask("Cancel dinner with Alex", call(action="delete"))
        (item,) = self.queue.list()
        fake_calendar.delete_event("fake-05")

        ok, result = agent.run_approved(item, self.actions)

        self.assertEqual((ok, result), (False, google_calendar.NO_SUCH_EVENT))

    def test_a_wrong_id_goes_back_to_the_model_as_an_error_it_can_act_on(self):
        model = FakeModel([tool_call("calendar_change_event", call(event_id="made-up", action="delete")), answer("Which one?")])

        result = agent.run_agent("Cancel it", NEW_YORK, client=model, now=NOW, actions=self.actions, queue=self.queue)

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertTrue(tool_result["is_error"])
        self.assertEqual(tool_result["content"], google_calendar.NO_SUCH_EVENT)
        self.assertEqual(self.queue.list(), [])
        self.assertEqual(result["waiting"], [])

    def test_the_activity_screen_says_what_is_proposed_in_plain_words(self):
        self.ask("Cancel dinner with Alex", call(action="delete"))

        proposed = self.actions.list()[0]
        self.assertEqual(proposed["what"], f"Delete {DINNER_WAS} from your calendar")


DINNER = timed("made-up-id-1", "Dinner with Alex Moreau", "2026-03-06T16:00:00-08:00", "2026-03-06T18:00:00-08:00")


class OnGoogle(GoogleCase):
    def test_reading_one_event_gives_its_times_in_my_zone(self):
        self.use_google(events=[DINNER])

        event = google_calendar.get_event("made-up-id-1", NEW_YORK, NOW.date())

        self.assertEqual(event["title"], "Dinner with Alex Moreau")
        self.assertEqual((event["start"], event["all_day"]), ("2026-03-06T19:00:00-05:00", False))

    def test_an_all_day_event_is_marked(self):
        self.use_google(events=[all_day("made-up-id-2", "Conference", "2026-03-06", "2026-03-07")])

        self.assertTrue(google_calendar.get_event("made-up-id-2", NEW_YORK, NOW.date())["all_day"])

    def test_an_all_day_event_can_be_renamed_but_not_moved(self):
        self.use_google(events=[all_day("made-up-id-2", "Conference", "2026-03-06", "2026-03-07")])
        swap = mock.patch.object(calendar_change_tool.calendar_tool, "CALENDAR", google_calendar)
        swap.start()
        self.addCleanup(swap.stop)

        self.assertEqual(prepared(event_id="made-up-id-2", new_title="Offsite")["title"], "Offsite")
        with self.assertRaises(ToolError) as caught:
            prepared(event_id="made-up-id-2", new_start_time="09:00:00")
        self.assertIn("all-day event", str(caught.exception))

    def test_a_move_sends_only_the_new_times_to_that_event(self):
        google = self.use_google(events=[DINNER])
        start = dt.datetime(2026, 3, 7, 18, 30, tzinfo=NEW_YORK)

        google_calendar.update_event("made-up-id-1", None, start, start + dt.timedelta(hours=2), "America/New_York")

        (request,) = [request for request in google.calendar_requests() if request.method == "PATCH"]
        self.assertTrue(request.url.path.endswith("/calendars/primary/events/made-up-id-1"))
        self.assertEqual(
            json.loads(request.content),
            {
                "start": {"dateTime": "2026-03-07T18:30:00-05:00", "timeZone": "America/New_York"},
                "end": {"dateTime": "2026-03-07T20:30:00-05:00", "timeZone": "America/New_York"},
            },
        )

    def test_a_rename_sends_only_the_title(self):
        google = self.use_google(events=[DINNER])

        google_calendar.update_event("made-up-id-1", "Late dinner", None, None, None)

        (request,) = [request for request in google.calendar_requests() if request.method == "PATCH"]
        self.assertEqual(json.loads(request.content), {"summary": "Late dinner"})

    def test_a_delete_is_one_delete_request_for_that_event(self):
        google = self.use_google(events=[DINNER])

        google_calendar.delete_event("made-up-id-1")

        (request,) = [request for request in google.calendar_requests() if request.method == "DELETE"]
        self.assertTrue(request.url.path.endswith("/calendars/primary/events/made-up-id-1"))

    def test_an_event_google_does_not_have_is_said_plainly(self):
        self.use_google(events=[])

        for attempt in (
            lambda: google_calendar.get_event("gone", NEW_YORK, NOW.date()),
            lambda: google_calendar.update_event("gone", "New name", None, None, None),
            lambda: google_calendar.delete_event("gone"),
        ):
            with self.assertRaises(ToolError) as caught:
                attempt()
            self.assertEqual(str(caught.exception), google_calendar.NO_SUCH_EVENT)

    def test_a_cancelled_event_counts_as_gone(self):
        self.use_google(events=[{**DINNER, "status": "cancelled"}])

        with self.assertRaises(ToolError) as caught:
            google_calendar.get_event("made-up-id-1", NEW_YORK, NOW.date())
        self.assertEqual(str(caught.exception), google_calendar.NO_SUCH_EVENT)

    def test_a_sign_in_that_may_only_read_says_to_sign_in_again(self):
        self.use_google(events=[DINNER], one_reply=httpx.Response(403, json={"error": {"code": 403}}))

        with self.assertRaises(ToolError) as caught:
            google_calendar.delete_event("made-up-id-1")
        self.assertEqual(str(caught.exception), google_auth.NOT_ALLOWED_TO_WRITE)

    def test_another_google_error_says_nothing_was_changed(self):
        self.use_google(events=[DINNER], one_reply=httpx.Response(500, text="made-up failure text"))

        with self.assertRaises(ToolError) as caught:
            google_calendar.update_event("made-up-id-1", "Late dinner", None, None, None)
        self.assertEqual(str(caught.exception), "Google Calendar returned an error (500), so the event was not changed.")


if __name__ == "__main__":
    unittest.main()
