"""POST /ask through the real server code, with the fake model in Claude's place."""
import datetime as dt
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.core import agent
from backend.core.config import ASSISTANT_TOKEN
from tests.fake_model import FakeModel, answer, tool_call

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}


class Ask(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()

    def use_model(self, replies: list) -> FakeModel:
        model = FakeModel(replies)
        swap = mock.patch.object(agent, "claude", model)
        swap.start()
        self.addCleanup(swap.stop)
        return model

    def next_two_weeks(self) -> dict:
        today = dt.date.today()
        return {
            "start_date": (today - dt.timedelta(days=1)).isoformat(),  # a day early, in case of time zones
            "end_date": (today + dt.timedelta(days=14)).isoformat(),
            "reason": "A reason only the model wrote.",
        }

    def test_it_is_rejected_without_the_token(self):
        model = self.use_model([])

        response = self.server.post("/ask", json={"text": "What's on Friday?"})

        self.assertEqual(response.status_code, 401)
        self.assertEqual(model.requests, [])

    def test_it_is_rejected_with_the_wrong_token(self):
        self.use_model([])
        response = self.server.post("/ask", json={"text": "Hi"}, headers={"X-Assistant-Token": "not-the-token"})
        self.assertEqual(response.status_code, 401)

    def test_a_question_goes_through_the_loop_and_the_answer_comes_back(self):
        model = self.use_model([tool_call("calendar_list_events", self.next_two_weeks()), answer("Nothing much.")])

        response = self.server.post(
            "/ask", json={"text": "What's on tomorrow?", "timezone": "America/Los_Angeles"}, headers=SIGNED_IN
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ok"], True)
        self.assertEqual(body["message"], "Nothing much.")
        self.assertEqual(body["rounds"], 2)
        self.assertEqual(
            body["tool_calls"], [{"tool": "calendar_list_events", "arguments": self.next_two_weeks(), "ok": True}]
        )
        self.assertIn("America/Los_Angeles", model.requests[0]["system"][1]["text"])
        self.assertIn("Dinner with Alex Moreau", model.requests[1]["messages"][2]["content"][0]["content"])

    def test_a_follow_up_carries_the_earlier_request_and_answer(self):
        model = self.use_model([answer("What time?"), answer("Lunch on Friday at noon, then.")])

        self.server.post("/ask", json={"text": "Put lunch on Friday"}, headers=SIGNED_IN)
        response = self.server.post("/ask", json={"text": "At noon"}, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            model.requests[1]["messages"],
            [
                {"role": "user", "content": "Put lunch on Friday"},
                {"role": "assistant", "content": "What time?"},
                {"role": "user", "content": "At noon"},
            ],
        )

    def test_a_request_that_fails_is_not_remembered(self):
        model = self.use_model([answer(""), answer("Hello.")])

        self.server.post("/ask", json={"text": "A request that goes wrong"}, headers=SIGNED_IN)
        self.server.post("/ask", json={"text": "Hi"}, headers=SIGNED_IN)

        self.assertEqual(model.requests[1]["messages"], [{"role": "user", "content": "Hi"}])

    def test_the_server_log_gets_the_count_of_earlier_turns_and_none_of_their_words(self):
        self.use_model([answer("What time?"), answer("Noon it is.")])
        self.server.post("/ask", json={"text": "Put lunch on Friday"}, headers=SIGNED_IN)

        with self.assertLogs("assistant", level="INFO") as logged:
            self.server.post("/ask", json={"text": "At noon"}, headers=SIGNED_IN)

        everything = "\n".join(logged.output)
        self.assertIn("1 earlier turns", everything)
        for words in ("lunch", "What time", "noon"):
            self.assertNotIn(words, everything)

    def test_the_time_zone_defaults_to_new_york(self):
        model = self.use_model([answer("Hello.")])
        self.server.post("/ask", json={"text": "Hi"}, headers=SIGNED_IN)
        self.assertIn("America/New_York", model.requests[0]["system"][1]["text"])

    def test_an_unknown_time_zone_is_a_400(self):
        self.use_model([])
        response = self.server.post("/ask", json={"text": "Hi", "timezone": "Mars/Olympus"}, headers=SIGNED_IN)
        self.assertEqual(response.status_code, 400)

    def test_an_empty_request_is_a_400(self):
        self.use_model([])
        response = self.server.post("/ask", json={"text": "   "}, headers=SIGNED_IN)
        self.assertEqual(response.status_code, 400)

    def test_missing_text_is_a_422(self):
        self.use_model([])
        response = self.server.post("/ask", json={}, headers=SIGNED_IN)
        self.assertEqual(response.status_code, 422)

    def test_a_request_that_is_too_long_is_a_413(self):
        self.use_model([])
        response = self.server.post("/ask", json={"text": "x" * (main.MAX_ASK_CHARACTERS + 1)}, headers=SIGNED_IN)
        self.assertEqual(response.status_code, 413)

    def test_a_bad_tool_call_is_fixed_inside_the_request_and_the_answer_still_comes_back(self):
        bad = {"start_date": "soon", "end_date": "later", "reason": "x"}
        self.use_model(
            [
                tool_call("calendar_list_events", bad),
                tool_call("calendar_list_events", self.next_two_weeks()),
                answer("Nothing much."),
            ]
        )

        response = self.server.post("/ask", json={"text": "What's on Friday?"}, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["message"], "Nothing much.")
        self.assertEqual([call["ok"] for call in body["tool_calls"]], [False, True])

    def test_a_loop_error_comes_back_as_a_short_error_in_the_usual_shape(self):
        bad = {"start_date": "soon", "end_date": "later", "reason": "x"}
        self.use_model([tool_call("calendar_list_events", bad, call_id=f"toolu_test_{i}") for i in range(5)])

        response = self.server.post("/ask", json={"text": "What's on Friday?"}, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 502)
        body = response.json()
        self.assertEqual(body["ok"], False)
        self.assertEqual(body["title"], "✗ Error 502")
        self.assertIn("5 rounds", body["message"])
        self.assertNotIn("Traceback", response.text)

    def test_the_action_log_route_needs_sign_in_and_returns_what_the_loop_did(self):
        self.assertEqual(self.server.get("/api/actions").status_code, 401)
        self.use_model([tool_call("calendar_list_events", self.next_two_weeks()), answer("Nothing much.")])
        self.server.post("/ask", json={"text": "A question only this test asks"}, headers=SIGNED_IN)

        response = self.server.get("/api/actions", headers=SIGNED_IN)

        self.assertEqual(response.status_code, 200)
        newest = response.json()[0]
        self.assertEqual(newest["request"], "A question only this test asks")
        self.assertEqual(newest["tool"], "calendar_list_events")
        self.assertEqual(newest["reason"], "A reason only the model wrote.")
        self.assertIs(newest["ok"], True)

    def test_the_server_log_holds_no_content(self):
        self.use_model([tool_call("calendar_list_events", self.next_two_weeks()), answer("A private answer.")])

        with self.assertLogs("assistant", level="INFO") as logs:
            self.server.post("/ask", json={"text": "A private question about Friday"}, headers=SIGNED_IN)

        written = "\n".join(logs.output)
        self.assertIn("ask:", written)
        for content in ("private question", "private answer", "only the model wrote", "start_date", "Alex Moreau"):
            self.assertNotIn(content, written)
        self.assertNotIn(self.next_two_weeks()["start_date"], written)


if __name__ == "__main__":
    unittest.main()


class NeedsUnlock(unittest.TestCase):
    def outcome(self, calls=(), text="Done."):
        return {"answer": text, "tool_calls": list(calls), "waiting": [], "rounds": 1, "cards": []}

    def test_a_values_tool_that_hit_the_lock_asks_for_face_id(self):
        with mock.patch.object(main.vault, "unlocked_until", return_value=None):
            self.assertTrue(main.needs_unlock(self.outcome([{"tool": "values_consult", "arguments": {}, "ok": False}])))
            self.assertTrue(main.needs_unlock(self.outcome(text="Your notes are locked; the app will ask for Face ID.")))
            self.assertFalse(main.needs_unlock(self.outcome([{"tool": "calendar_list_events", "arguments": {}, "ok": False}])))

    def test_nothing_is_asked_while_it_is_unlocked(self):
        with mock.patch.object(main.vault, "unlocked_until", return_value=dt.datetime.now()):
            self.assertFalse(main.needs_unlock(self.outcome([{"tool": "values_consult", "arguments": {}, "ok": False}])))
