"""Saved conversations: what is kept, for how long, reopening one, and how the Action button hands over to the web app."""
import datetime as dt
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.core import agent
from backend.core.config import ASSISTANT_TOKEN
from backend.core.conversation import KEEP_DAYS, MAX_TURNS, QUIET_HOURS, Conversation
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

    def test_the_whole_conversation_is_kept_up_to_the_limit(self):
        for number in range(1, MAX_TURNS + 4):
            self.conversation.add(f"Question {number}", f"Answer {number}", "✓ Answer", [], now=NOON + minutes(number))

        turns = self.conversation.list(now=NOON + minutes(MAX_TURNS + 4))

        self.assertEqual(len(turns), MAX_TURNS)
        self.assertEqual(turns[0]["asked"], "Question 4")

    def test_quiet_hours_start_a_new_conversation_and_keep_the_old_one(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)
        later = NOON + dt.timedelta(hours=QUIET_HOURS, seconds=1)

        self.assertEqual(self.conversation.list(now=NOON + dt.timedelta(hours=QUIET_HOURS)) != [], True)
        self.assertEqual(self.conversation.list(now=later), [])
        self.conversation.add("Hi", "Hello.", "✓ Answer", [], now=later)

        saved = self.conversation.saved(now=later)
        self.assertEqual([chat["title"] for chat in saved], ["Hi", "Put lunch on Friday"])
        self.assertEqual([turn["asked"] for turn in self.conversation.list(now=later)], ["Hi"])

    def test_a_new_turn_keeps_the_conversation_going(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)
        self.conversation.add("At noon", "Done.", "✓ Answer", [], now=NOON + dt.timedelta(hours=2))

        self.assertEqual(len(self.conversation.list(now=NOON + dt.timedelta(hours=4))), 2)

    def test_clear_starts_a_new_one_and_saves_the_old(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)

        self.conversation.clear(now=NOON + minutes(1))
        self.conversation.clear(now=NOON + minutes(2))

        self.assertEqual(self.conversation.list(now=NOON + minutes(3)), [])
        self.assertEqual([chat["title"] for chat in self.conversation.saved(now=NOON)], ["Put lunch on Friday"])

    def test_reopening_a_saved_conversation_continues_it(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)
        self.conversation.clear(now=NOON + minutes(1))
        self.conversation.add("Hi", "Hello.", "✓ Answer", [], now=NOON + minutes(2))
        lunch = self.conversation.saved(now=NOON)[1]

        reopened = self.conversation.open(lunch["id"], now=NOON + minutes(3))
        self.conversation.add("At noon", "Done.", "✓ Answer", [], now=NOON + minutes(4))

        self.assertEqual([turn["asked"] for turn in reopened], ["Put lunch on Friday"])
        self.assertEqual(
            [turn["asked"] for turn in self.conversation.list(now=NOON + minutes(5))], ["Put lunch on Friday", "At noon"]
        )
        self.assertEqual(self.conversation.saved(now=NOON)[0]["turns"], 2)

    def test_a_long_title_is_cut(self):
        self.conversation.add("word " * 40, "Hello.", "✓ Answer", [], now=NOON)

        self.assertTrue(self.conversation.saved(now=NOON)[0]["title"].endswith("…"))
        self.assertLessEqual(len(self.conversation.saved(now=NOON)[0]["title"]), 60)

    def test_deleting_one_leaves_the_others(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)
        self.conversation.clear(now=NOON + minutes(1))
        self.conversation.add("Hi", "Hello.", "✓ Answer", [], now=NOON + minutes(2))
        hi = self.conversation.saved(now=NOON)[0]

        self.conversation.delete(hi["id"])

        self.assertEqual([chat["title"] for chat in self.conversation.saved(now=NOON)], ["Put lunch on Friday"])
        with self.assertRaises(LookupError):
            self.conversation.delete(hi["id"])
        with self.assertRaises(LookupError):
            self.conversation.open(hi["id"])

    def test_conversations_go_after_thirty_quiet_days(self):
        self.conversation.add("Put lunch on Friday", "What time?", "✓ Answer", [], now=NOON)

        self.assertEqual(len(self.conversation.saved(now=NOON + dt.timedelta(days=KEEP_DAYS))), 1)
        self.assertEqual(self.conversation.saved(now=NOON + dt.timedelta(days=KEEP_DAYS, seconds=1)), [])
        self.assertEqual(self.conversation.saved(now=NOON), [])


class TheRoutes(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.forget_all()
        self.addCleanup(main.conversation.forget_all)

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

    def test_a_request_after_quiet_hours_starts_fresh(self):
        model = self.use_model([answer("Hello.")])
        long_ago = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=QUIET_HOURS, minutes=1)
        main.conversation.add("Put lunch on my calendar", "What day and time?", "✓ Answer", [], now=long_ago)

        self.server.post("/ask", json={"text": "Hi"}, headers=SIGNED_IN)

        self.assertEqual(model.requests[0]["messages"], [{"role": "user", "content": "Hi"}])

    def test_new_conversation_starts_fresh(self):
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

    def test_saved_conversations_can_be_listed_reopened_and_deleted(self):
        model = self.use_model([answer("What day and time?"), answer("Hello."), answer("Friday at noon it is.")])
        self.say("Put lunch on my calendar")
        self.server.post("/api/conversation/clear", headers=SIGNED_IN)
        self.server.post("/ask", json={"text": "Hi"}, headers=SIGNED_IN)

        saved = self.server.get("/api/conversations", headers=SIGNED_IN).json()
        self.assertEqual([chat["title"] for chat in saved], ["Hi", "Put lunch on my calendar"])
        opened = self.server.post(f"/api/conversations/{saved[1]['id']}/open", headers=SIGNED_IN).json()
        self.server.post("/ask", json={"text": "Friday at noon"}, headers=SIGNED_IN)

        self.assertEqual([turn["asked"] for turn in opened], ["Put lunch on my calendar"])
        self.assertEqual(len(model.requests[2]["messages"]), 3)
        self.assertEqual(self.server.delete(f"/api/conversations/{saved[0]['id']}", headers=SIGNED_IN).status_code, 200)
        self.assertEqual(self.server.delete(f"/api/conversations/{saved[0]['id']}", headers=SIGNED_IN).status_code, 404)
        self.assertEqual(self.server.post("/api/conversations/nope/open", headers=SIGNED_IN).status_code, 404)
        self.assertEqual(self.server.get("/api/conversations").status_code, 401)

    def test_a_plain_answer_has_no_link(self):
        self.use_model([answer("Nothing on Friday.")])

        self.assertIsNone(self.say("What's on Friday?").json()["app_url"])


if __name__ == "__main__":
    unittest.main()
