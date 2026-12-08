"""The approval queue and its routes: a write runs only after a tap, once, and exactly as it was queued."""
import datetime as dt
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent, approvals
from backend.core.action_log import ActionLog
from backend.core.approvals import AlreadyDecided, ApprovalQueue, NotFound
from backend.core.config import ASSISTANT_TOKEN
from tests import fake_calendar
from tests.fake_model import FakeModel, tool_call

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
NOON = dt.datetime(2026, 3, 4, 12, 0, tzinfo=dt.timezone.utc)


def add(queue: ApprovalQueue, summary: str = "Add “Lunch with Theo Lindqvist” to your calendar"):
    return queue.add(
        summary=summary,
        service="Google Calendar",
        reason="A made-up reason.",
        tool="calendar_add_event",
        arguments={"title": "Lunch with Theo Lindqvist"},
        tools_used=[],
        request="Add lunch with Theo",
        request_id="made-up-request",
    )


class TheQueue(unittest.TestCase):
    def test_a_new_item_is_pending_and_listed_newest_first(self):
        queue = ApprovalQueue()
        first, second = add(queue, "first"), add(queue, "second")

        self.assertEqual(first.status, "pending")
        self.assertEqual([item.summary for item in queue.list()], ["second", "first"])
        self.assertEqual(queue.list("done"), [])

    def test_an_item_can_be_decided_only_once(self):
        queue = ApprovalQueue()
        item = add(queue)

        self.assertEqual(queue.decide(item.id, approve=False).status, "rejected")
        with self.assertRaises(AlreadyDecided):
            queue.decide(item.id, approve=True)
        with self.assertRaises(NotFound):
            queue.decide("no-such-id", approve=True)

    def test_finishing_records_how_the_write_went(self):
        queue = ApprovalQueue()
        item = add(queue)
        queue.decide(item.id, approve=True)

        done = queue.finish(item.id, ok=False, result="Google said no.")

        self.assertEqual((done.status, done.result), ("failed", "Google said no."))

    def test_a_decided_item_is_dropped_after_a_week_and_a_waiting_one_is_kept(self):
        queue = ApprovalQueue()
        decided, waiting = add(queue, "decided"), add(queue, "waiting")
        queue.decide(decided.id, approve=False)

        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=8)

        self.assertEqual([item.summary for item in queue.list(now=later)], ["waiting"])


class TheRoutes(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()
        self.queue, self.actions = ApprovalQueue(), ActionLog()
        for target, name, value in (
            (approvals, "approvals", self.queue),
            (agent, "approvals", self.queue),
            (webapp, "approvals", self.queue),
            (agent, "action_log", self.actions),
            (webapp, "action_log", self.actions),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.addCleanup(fake_calendar.ADDED.clear)

    def ask_for_dinner(self) -> dict:
        day = dt.date.today() + dt.timedelta(days=2)
        call = {
            "title": "Dinner with Alex Moreau",
            "date": day.isoformat(),
            "start_time": "19:00:00",
            "duration_minutes": 60,
            "time_zone": None,
            "reason": "The user asked to add dinner with Alex.",
        }
        with mock.patch.object(agent, "claude", FakeModel([tool_call("calendar_add_event", call)])):
            return self.server.post("/ask", json={"text": "Add dinner with Alex"}, headers=SIGNED_IN).json()

    def test_asking_for_a_write_answers_that_it_is_waiting(self):
        body = self.ask_for_dinner()

        self.assertEqual(body["title"], "✓ Waiting for your tap")
        self.assertTrue(body["message"].startswith("Waiting for your tap in the app: Add “Dinner with Alex Moreau”"))
        (waiting,) = self.server.get("/api/approvals?status=pending", headers=SIGNED_IN).json()
        self.assertEqual(body["waiting"], [waiting["id"]])
        self.assertEqual(fake_calendar.ADDED, [])

    def test_each_approval_says_what_kind_of_change_it_is(self):
        self.ask_for_dinner()
        for tool, arguments in (
            ("calendar_change_event", {"action": "change"}),
            ("calendar_change_event", {"action": "delete"}),
            ("memory_update", {"action": "remember", "text": "I don't eat shellfish"}),
            ("memory_update", {"action": "forget", "memory_id": "0123abcd", "text": "I don't eat shellfish"}),
            ("a_tool_that_was_removed", {}),
        ):
            self.queue.add(
                summary="A made-up summary",
                service="Made up",
                reason="A made-up reason.",
                tool=tool,
                arguments=arguments,
                tools_used=[],
                request="A made-up request",
                request_id="made-up-request",
            )

        kinds = [item["kind"] for item in self.server.get("/api/approvals", headers=SIGNED_IN).json()]

        self.assertEqual(kinds, ["change", "forget", "remember", "delete", "change", "add"])

    def test_a_decided_approval_keeps_its_kind(self):
        (approval_id,) = self.ask_for_dinner()["waiting"]

        rejected = self.server.post(f"/api/approvals/{approval_id}/reject", headers=SIGNED_IN).json()

        self.assertEqual((rejected["status"], rejected["kind"]), ("rejected", "add"))

    def test_approving_runs_the_write_and_marks_it_done(self):
        (approval_id,) = self.ask_for_dinner()["waiting"]

        response = self.server.post(f"/api/approvals/{approval_id}/approve", headers=SIGNED_IN)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "done")
        self.assertEqual(response.json()["result"], "Added to your calendar.")
        self.assertEqual([event["title"] for _, event in fake_calendar.ADDED], ["Dinner with Alex Moreau"])

    def test_rejecting_runs_nothing(self):
        (approval_id,) = self.ask_for_dinner()["waiting"]

        response = self.server.post(f"/api/approvals/{approval_id}/reject", headers=SIGNED_IN)

        self.assertEqual(response.json()["status"], "rejected")
        self.assertEqual(fake_calendar.ADDED, [])

    def test_a_second_tap_is_refused_and_the_write_runs_once(self):
        (approval_id,) = self.ask_for_dinner()["waiting"]
        self.server.post(f"/api/approvals/{approval_id}/approve", headers=SIGNED_IN)

        again = self.server.post(f"/api/approvals/{approval_id}/approve", headers=SIGNED_IN)

        self.assertEqual(again.status_code, 409)
        self.assertEqual(len(fake_calendar.ADDED), 1)

    def test_nobody_can_approve_without_signing_in(self):
        (approval_id,) = self.ask_for_dinner()["waiting"]

        response = self.server.post(f"/api/approvals/{approval_id}/approve")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(fake_calendar.ADDED, [])

    def test_an_unknown_approval_is_a_404(self):
        response = self.server.post("/api/approvals/no-such-id/approve", headers=SIGNED_IN)
        self.assertEqual(response.status_code, 404)

    def test_the_action_log_shows_the_proposal_and_then_the_run(self):
        (approval_id,) = self.ask_for_dinner()["waiting"]
        self.server.post(f"/api/approvals/{approval_id}/approve", headers=SIGNED_IN)

        notes = [entry["note"] for entry in self.server.get("/api/actions", headers=SIGNED_IN).json()]

        self.assertEqual(notes, ["ran after I approved it", "waiting for my approval"])

    def test_root_serves_web_app_to_browsers_and_json_health_check_otherwise(self):
        health = self.server.get("/", headers={"Accept": "application/json"})
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})

        browser = self.server.get("/", headers={"Accept": "text/html,application/xhtml+xml"})
        self.assertEqual(browser.status_code, 200)
        self.assertIn("text/html", browser.headers["content-type"])
        self.assertIn("<div id=\"root\">", browser.text)


if __name__ == "__main__":
    unittest.main()
