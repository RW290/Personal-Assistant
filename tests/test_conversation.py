"""The current conversation: what is kept, for how long, and how the Action button hands over to the web app."""
import datetime as dt
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.core import agent
from backend.core.config import ASSISTANT_TOKEN
from backend.core.conversation import KEEP_MINUTES, MAX_TURNS, Conversation
from tests.fake_model import FakeModel, answer, tool_call

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
RECORDING = {"file": ("recording.m4a", b"made-up audio bytes", "audio/m4a")}
NOON = dt.datetime(2026, 3, 4, 12, 0, tzinfo=dt.timezone.utc)
DINNER = {
    "title": "Dinner with Alex Moreau",
    "date": (dt.date.today() + dt.timedelta(days=2)).isoformat(),
    "start_time": "19:00:00",
    "duration_minutes": 120,
    "time_zone": None,
    "reason": "The user asked to add dinner with Alex.",
}


def minutes(count: int) -> dt.timedelta:
    return dt.timedelta(minutes=count)


class TheStore(unittest.TestCase):
    def setUp(self):
        self.conversation = self.new_store()

    def new_store(self):
        return Conversation()

    def test_turns_come_back_oldest_first(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)
        self.conversation.add("At noon", "Waiting for your tap.", "✓ Waiting for your tap", ["abc"], now=NOON + minutes(1))

        turns = self.conversation.list(now=NOON + minutes(2))

        self.assertEqual([turn["asked"] for turn in turns], ["Put lunch on Friday", "At noon"])
        self.assertEqual(turns[1]["answer"], "Waiting for your tap.")
        self.assertEqual(turns[1]["title"], "✓ Waiting for your tap")
        self.assertEqual(turns[1]["waiting"], ["abc"])
        self.assertNotEqual(turns[0]["id"], turns[1]["id"])

    def test_only_the_last_six_turns_are_kept(self):
        for number in range(1, 10):
            self.conversation.add(f"Question {number}", f"Answer {number}", "✓ Answer", [], now=NOON + minutes(number))

        turns = self.conversation.list(now=NOON + minutes(10))

        self.assertEqual(len(turns), MAX_TURNS)
        self.assertEqual(turns[0]["asked"], "Question 4")
        self.assertEqual(turns[-1]["asked"], "Question 9")

    def test_it_is_all_gone_after_ten_quiet_minutes(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)

        self.assertEqual(len(self.conversation.list(now=NOON + minutes(KEEP_MINUTES))), 1)
        self.assertEqual(self.conversation.list(now=NOON + minutes(KEEP_MINUTES) + dt.timedelta(seconds=1)), [])
        self.assertEqual(self.conversation.list(now=NOON + minutes(1)), [])

    def test_a_new_turn_keeps_the_older_ones_alive(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)
        self.conversation.add("At noon", "Done.", "✓ Answer", [], now=NOON + minutes(8))

        self.assertEqual(len(self.conversation.list(now=NOON + minutes(15))), 2)

    def test_clear_empties_it(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)

        self.conversation.clear()

        self.assertEqual(self.conversation.list(now=NOON), [])


class TheRoutes(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()
        self.addCleanup(main.conversation.clear)

    def use_model(self, replies: list) -> FakeModel:
        model = FakeModel(replies)
        swap = mock.patch.object(agent, "claude", model)
        swap.start()
        self.addCleanup(swap.stop)
        return model

    def say(self, words: str, **extra):
        with mock.patch.object(main, "VOICE_MODE", "agent"), mock.patch.object(main, "transcribe", lambda *_: words):
            return self.server.post("/voice", files=RECORDING, headers={**SIGNED_IN, **extra.get("headers", {})})

    def test_the_conversation_needs_a_sign_in(self):
        self.assertEqual(self.server.get("/api/conversation").status_code, 401)
        self.assertEqual(self.server.post("/api/conversation/clear").status_code, 401)

    def test_the_web_app_can_read_what_was_said_to_the_action_button(self):
        self.use_model([answer("What day and time?")])
        spoken = self.say("Put lunch on my calendar").json()

        shown = self.server.get("/api/conversation", headers=SIGNED_IN).json()

        self.assertEqual(
            shown,
            [
                {
                    "id": spoken["id"],
                    "asked": "Put lunch on my calendar",
                    "title": "✓ Answer",
                    "message": "What day and time?",
                    "waiting": [],
                }
            ],
        )

    def test_a_typed_follow_up_continues_what_was_said_to_the_action_button(self):
        model = self.use_model([answer("What day and time?"), answer("Friday at noon it is.")])
        self.say("Put lunch on my calendar")

        self.server.post("/ask", json={"text": "Friday at noon"}, headers=SIGNED_IN)

        self.assertEqual(
            model.requests[1]["messages"],
            [
                {"role": "user", "content": "Put lunch on my calendar"},
                {"role": "assistant", "content": "What day and time?"},
                {"role": "user", "content": "Friday at noon"},
            ],
        )

    def test_a_second_press_continues_too(self):
        model = self.use_model([answer("What day and time?"), answer("Friday at noon it is.")])
        self.say("Put lunch on my calendar")

        self.say("Friday at noon")

        self.assertEqual(len(model.requests[1]["messages"]), 3)

    def test_a_request_after_ten_quiet_minutes_starts_fresh(self):
        model = self.use_model([answer("Hello.")])
        long_ago = dt.datetime.now(dt.timezone.utc) - minutes(KEEP_MINUTES + 1)
        main.conversation.add("Put lunch on my calendar", "What day and time?", "✓ Answer", [], now=long_ago)

        self.server.post("/ask", json={"text": "Hi"}, headers=SIGNED_IN)

        self.assertEqual(model.requests[0]["messages"], [{"role": "user", "content": "Hi"}])

    def test_new_conversation_forgets_it(self):
        model = self.use_model([answer("What day and time?"), answer("Hello.")])
        self.say("Put lunch on my calendar")

        cleared = self.server.post("/api/conversation/clear", headers=SIGNED_IN)
        self.server.post("/ask", json={"text": "Hi"}, headers=SIGNED_IN)

        self.assertEqual(cleared.json(), [])
        self.assertEqual(self.server.get("/api/conversation", headers=SIGNED_IN).json()[0]["asked"], "Hi")
        self.assertEqual(model.requests[1]["messages"], [{"role": "user", "content": "Hi"}])

    def test_a_question_back_comes_with_a_link_to_the_ask_screen(self):
        self.use_model([answer("What day and time? ")])

        body = self.say("Put lunch on my calendar", headers={"X-Forwarded-Proto": "https"}).json()

        self.assertEqual(body["app_url"], "https://testserver/app/?screen=ask")

    def test_something_waiting_comes_with_a_link_to_approvals(self):
        self.use_model([tool_call("calendar_add_event", DINNER)])

        body = self.say("Add dinner with Alex", headers={"X-Forwarded-Proto": "https"}).json()

        self.assertEqual(body["title"], "✓ Waiting for your tap")
        self.assertEqual(body["app_url"], "https://testserver/app/?screen=approvals")

    def test_a_plain_answer_has_no_link(self):
        self.use_model([answer("Nothing on Friday.")])

        self.assertIsNone(self.say("What's on Friday?").json()["app_url"])


if __name__ == "__main__":
    unittest.main()
