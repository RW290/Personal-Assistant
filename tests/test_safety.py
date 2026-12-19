"""The kill switch and the monthly cost cap."""
import datetime as dt
import unittest
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent, safety
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from tests import fake_calendar
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
DINNER = {"title": "Dinner with Sam", "date": "2026-03-06", "start_time": "19:00:00", "duration_minutes": 90,
          "time_zone": None, "reason": "The user asked to add dinner."}


class Brakes(unittest.TestCase):
    def setUp(self):
        fresh = safety.Safety()
        patch = mock.patch.object(safety, "safety", fresh)
        patch.start()
        self.addCleanup(patch.stop)
        self.brakes = fresh
        fake_calendar.reset()
        self.addCleanup(fake_calendar.reset)

    def run_agent(self, model, queue=None):
        return agent.run_agent("Add dinner with Sam Friday at 7", NEW_YORK, client=model, now=NOW,
                               actions=ActionLog(), queue=queue or ApprovalQueue())

    def test_cost_counts_every_kind_of_token_and_each_search(self):
        usage = SimpleNamespace(input_tokens=1_000_000, output_tokens=1_000_000, cache_read_input_tokens=1_000_000,
                                cache_creation_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=2))
        self.assertAlmostEqual(safety.cost("claude-haiku-5-5", usage), 0.10 + 0.50 + 0.01 + 0.02)

    def test_each_reply_is_added_to_this_months_spending(self):
        self.run_agent(FakeModel([answer("Hi.")]))

        self.assertAlmostEqual(self.brakes.spent_in(safety.month()), (100 * 0.10 + 20 * 0.50) / 1_000_000)

    def test_over_the_cap_it_stops_before_asking_claude(self):
        self.brakes.add_spend(safety.month(), 50.0)
        model = FakeModel([answer("Hi.")])

        with mock.patch.object(safety, "COST_CAP_DOLLARS", 10.0), self.assertRaises(agent.AgentError) as stopped:
            self.run_agent(model)
        self.assertEqual(stopped.exception.kind, "over_budget")
        self.assertIn("spending cap of $10", str(stopped.exception))
        self.assertEqual(model.requests, [])

    def test_a_cap_of_zero_means_no_cap(self):
        self.brakes.add_spend(safety.month(), 50.0)
        with mock.patch.object(safety, "COST_CAP_DOLLARS", 0.0):
            self.assertEqual(self.run_agent(FakeModel([answer("Hi.")]))["answer"], "Hi.")

    def test_with_changes_off_a_write_is_refused_and_nothing_queued(self):
        self.brakes.set_writes(False)
        queue = ApprovalQueue()

        result = self.run_agent(FakeModel([tool_call("calendar_add_event", DINNER), answer("Changes are off.")]), queue)

        self.assertEqual(queue.list(), [])
        self.assertEqual(result["tool_calls"][0]["ok"], False)

    def test_with_changes_off_a_tap_is_refused_and_the_change_keeps_waiting(self):
        server = TestClient(main.app)
        item = webapp.approvals.add(summary="Add dinner", service="Google Calendar", reason="r", tool="calendar_add_event",
                                    arguments={}, tools_used=[], request="r", request_id="x")
        self.brakes.set_writes(False)

        response = server.post(f"/api/approvals/{item.id}/approve", headers=SIGNED_IN)

        self.assertEqual(response.status_code, 423)
        self.assertEqual(response.json()["detail"], "Changes are turned off. Turn them back on in the menu, then approve it.")

    def test_the_menu_reads_and_flips_the_switch(self):
        server = TestClient(main.app)

        flipped = server.post("/api/safety/writes", json={"on": False}, headers=SIGNED_IN).json()

        self.assertEqual((flipped["writes"], self.brakes.writes_on()), (False, False))
        self.assertEqual(set(server.get("/api/safety", headers=SIGNED_IN).json()), {"writes", "month", "spent", "cap"})


if __name__ == "__main__":
    unittest.main()
