"""The replies queue: what I haven't heard yet, read out by "what's new?" or the Action button with no speech."""
import datetime as dt
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent, approvals, replies
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.replies import Replies, is_whats_new, read_out
from tests import fake_calendar
from tests.fake_model import FakeModel, tool_call

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
NOON = dt.datetime(2026, 3, 4, 12, 0, tzinfo=dt.timezone.utc)


class TheQueue(unittest.TestCase):
    def test_unheard_replies_come_back_oldest_first_and_only_once(self):
        queue = Replies()
        queue.add("✓ Done", "first", NOON)
        queue.add("✓ Done", "second", NOON + dt.timedelta(minutes=1))

        self.assertEqual([reply["message"] for reply in queue.take_unheard(NOON)], ["first", "second"])
        self.assertEqual(queue.take_unheard(NOON), [])
        self.assertEqual(len(queue.list(NOON)), 2)

    def test_replies_older_than_a_week_are_dropped(self):
        queue = Replies()
        queue.add("✓ Done", "old", NOON)

        self.assertEqual(queue.list(NOON + dt.timedelta(days=7)), [])

    def test_reading_out_names_each_reply_and_caps_how_many(self):
        many = [{"title": "✓ Done", "message": f"number {n}."} for n in range(7)]

        self.assertEqual(read_out([]), "Nothing new.")
        self.assertEqual(read_out(many[:1]), "✓ Done: number 0.")
        self.assertTrue(read_out(many).endswith("And 2 more in the app."))

    def test_the_fixed_command_matches_only_whole_phrases(self):
        for said in ("What's new?", "whats new", "What is new.", "Anything new for me?", "Catch me up"):
            self.assertTrue(is_whats_new(said), said)
        for said in ("What's new on my calendar this week?", "Remember that I'm new in town", ""):
            self.assertFalse(is_whats_new(said), said)


class TheRoutes(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()
        self.queue, self.replies = ApprovalQueue(), Replies()
        for target, name, value in (
            (approvals, "approvals", self.queue),
            (agent, "approvals", self.queue),
            (webapp, "approvals", self.queue),
            (agent, "action_log", ActionLog()),
            (webapp, "replies", self.replies),
            (main, "replies", self.replies),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.addCleanup(fake_calendar.ADDED.clear)

    def approve_a_dinner(self) -> None:
        call = {
            "title": "Dinner with Alex Moreau",
            "date": (dt.date.today() + dt.timedelta(days=2)).isoformat(),
            "start_time": "19:00:00",
            "duration_minutes": 60,
            "time_zone": None,
            "reason": "The user asked to add dinner with Alex.",
        }
        with mock.patch.object(agent, "claude", FakeModel([tool_call("calendar_add_event", call)])):
            waiting = self.server.post("/ask", json={"text": "Add dinner with Alex"}, headers=SIGNED_IN).json()["waiting"]
        self.server.post(f"/api/approvals/{waiting[0]}/approve", headers=SIGNED_IN)

    def test_an_approved_write_leaves_a_reply(self):
        self.approve_a_dinner()

        (reply,) = self.replies.list()
        self.assertEqual(reply["title"], "✓ Done")
        self.assertIn("Dinner with Alex Moreau", reply["message"])
        self.assertIn("Added to your calendar.", reply["message"])

    def test_whats_new_reads_the_queue_without_asking_claude(self):
        self.approve_a_dinner()

        with mock.patch.object(agent, "claude", FakeModel([])):
            body = self.server.post("/ask", json={"text": "What's new?"}, headers=SIGNED_IN).json()

        self.assertEqual(body["title"], "✓ What's new")
        self.assertIn("Added to your calendar.", body["message"])
        second = self.server.post("/ask", json={"text": "what's new"}, headers=SIGNED_IN).json()
        self.assertEqual(second["message"], "Nothing new.")

    def test_the_action_button_with_no_speech_reads_the_queue(self):
        self.replies.add("✓ Done", "A made-up reply.")

        with mock.patch.object(main, "transcribe", lambda audio, filename: ""):
            body = self.server.post(
                "/voice", files={"file": ("recording.m4a", b"silence")}, headers=SIGNED_IN
            ).json()

        self.assertEqual(body["message"], "✓ Done: A made-up reply.")
        self.assertEqual(body["transcript"], "")

    def test_the_web_app_can_list_replies(self):
        self.replies.add("✓ Done", "A made-up reply.")

        (shown,) = self.server.get("/api/replies", headers=SIGNED_IN).json()

        self.assertEqual((shown["message"], shown["heard"]), ("A made-up reply.", False))
