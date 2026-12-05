"""POST /ask through the real server code, with the fake model in Claude's place."""
import datetime as dt
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import agent
import main
from config import ASSISTANT_TOKEN
from tests.fake_model import FakeModel, answer, tool_call

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}  # the random token made in tests/__init__.py


class Ask(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)

    def use_model(self, replies: list) -> FakeModel:
        """Swap the real Claude client for a scripted one until the test ends."""
        model = FakeModel(replies)
        swap = mock.patch.object(agent, "claude", model)
        swap.start()
        self.addCleanup(swap.stop)
        return model

    def next_two_weeks(self) -> dict:
        """Arguments for a tool call covering the two weeks the made-up calendar fills."""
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
        self.assertEqual(model.requests, [])  # the loop never ran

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
        self.assertEqual(body["tool_calls"], [{"tool": "calendar_list_events", "arguments": self.next_two_weeks()}])
        # The phone's time zone reached the prompt, and the tool's result reached the model.
        self.assertIn("America/Los_Angeles", model.requests[0]["system"][1]["text"])
        self.assertIn("Dinner with Alex Moreau", model.requests[1]["messages"][2]["content"][0]["content"])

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

    def test_a_loop_error_comes_back_as_a_short_error_in_the_usual_shape(self):
        self.use_model([tool_call("calendar_list_events", {"start_date": "soon", "end_date": "later", "reason": "x"})])

        response = self.server.post("/ask", json={"text": "What's on Friday?"}, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 502)
        body = response.json()
        self.assertEqual(body["ok"], False)
        self.assertEqual(body["title"], "✗ Error 502")
        self.assertIn("start_date", body["message"])

    def test_the_server_log_holds_no_content(self):
        self.use_model([tool_call("calendar_list_events", self.next_two_weeks()), answer("A private answer.")])

        with self.assertLogs("assistant", level="INFO") as logs:
            self.server.post("/ask", json={"text": "A private question about Friday"}, headers=SIGNED_IN)

        written = "\n".join(logs.output)
        self.assertIn("ask:", written)  # it did log something
        # Not the question, the answer, the model's reason, the dates asked for, or an event.
        for content in ("private question", "private answer", "only the model wrote", "start_date", "Alex Moreau"):
            self.assertNotIn(content, written)
        self.assertNotIn(self.next_two_weeks()["start_date"], written)


if __name__ == "__main__":
    unittest.main()
