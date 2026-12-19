"""Calendar adds and changes run on their own and are logged (decided Dec 19); deletes and clashes still stop for me."""
import datetime as dt
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from backend.core import agent, config, safety
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from tests import fake_calendar
from tests.fake_model import FakeModel, answer, tool_call
from tests.test_calendar_change import FRIDAY_CALL, call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
LUNCH = {
    "title": "Lunch with Priya Nair", "date": "2026-03-09", "start_time": "12:00:00", "duration_minutes": 60,
    "time_zone": None, "user_confirmed": False, "reason": "The user asked to add lunch on Monday.",
}


class OnItsOwn(unittest.TestCase):
    def setUp(self):
        self.addCleanup(fake_calendar.reset)
        swap = mock.patch.object(config, "CALENDAR_ON_ITS_OWN", "on")
        swap.start()
        self.addCleanup(swap.stop)
        self.queue, self.actions = ApprovalQueue(), ActionLog()

    def run_with(self, replies: list, request: str = "Add lunch with Priya on Monday at noon") -> tuple[dict, FakeModel]:
        model = FakeModel(replies)
        result = agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=self.actions, queue=self.queue)
        return result, model

    def test_an_add_runs_straight_away_and_claude_writes_the_answer(self):
        result, model = self.run_with([tool_call("calendar_add_event", LUNCH), answer("Added lunch with Priya.")])

        self.assertEqual(len(fake_calendar.ADDED), 1)
        self.assertEqual(result["answer"], "Added lunch with Priya.")
        self.assertEqual(result["waiting"], [])
        (item,) = self.queue.list()
        self.assertEqual(item.status, "done")
        sent_back = model.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(sent_back["content"].startswith("Done, no tap needed: Add “Lunch with Priya Nair”"))
        self.assertFalse(sent_back["is_error"])

    def test_it_is_logged_as_having_run_on_its_own(self):
        self.run_with([tool_call("calendar_add_event", LUNCH), answer("Added.")])

        (entry,) = self.actions.list()
        self.assertEqual(entry["note"], agent.RAN_ON_ITS_OWN)
        self.assertTrue(entry["ok"])

    def test_a_move_runs_straight_away(self):
        self.run_with(
            [tool_call("calendar_list_events", FRIDAY_CALL), tool_call("calendar_change_event", call(new_date="2026-03-07")),
             answer("Moved.")],
            "Move dinner with Alex to Saturday",
        )

        self.assertIn("fake-05", fake_calendar.CHANGED)

    def test_a_delete_still_waits_for_a_tap(self):
        result, _ = self.run_with(
            [tool_call("calendar_list_events", FRIDAY_CALL), tool_call("calendar_change_event", call(action="delete"))],
            "Cancel dinner with Alex",
        )

        (item,) = self.queue.list()
        self.assertEqual(item.status, "pending")
        self.assertEqual(result["waiting"], [item.id])
        self.assertEqual(fake_calendar.DELETED, set())

    def test_a_clash_still_asks_first(self):
        clash = {**LUNCH, "title": "Second dinner", "date": "2026-03-06", "start_time": "19:30:00"}
        self.run_with([tool_call("calendar_add_event", clash), answer("That clashes with dinner. Add it anyway?")])

        self.assertEqual(fake_calendar.ADDED, [])
        self.assertEqual(self.queue.list(), [])

    def test_changes_turned_off_stops_it_too(self):
        with mock.patch.object(safety.safety, "writes_on", return_value=False):
            self.run_with([tool_call("calendar_add_event", LUNCH), answer("Changes are off.")])

        self.assertEqual(fake_calendar.ADDED, [])

    def test_off_means_it_waits_as_before(self):
        with mock.patch.object(config, "CALENDAR_ON_ITS_OWN", "off"):
            result, _ = self.run_with([tool_call("calendar_add_event", LUNCH)])

        self.assertEqual(fake_calendar.ADDED, [])
        self.assertEqual(len(result["waiting"]), 1)


if __name__ == "__main__":
    unittest.main()
