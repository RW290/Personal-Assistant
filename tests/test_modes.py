"""One chat for everything: which messages go to the agent, the sealed reflection flow, or the agent with my values."""
import unittest
from unittest import mock

import anthropic
import httpx
from fastapi.testclient import TestClient

from backend import main
from backend.core import agent, modes
from backend.core import reflections as reflecting
from backend.core.config import ASSISTANT_TOKEN
from tests.fake_model import FakeModel, _Parsed, answer

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
LONG = "Today was a lot. " * 20


class Sorter:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.requests = result, error, []
        self.messages = self

    def parse(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return _Parsed(modes.Sorted(kind=self.result))


class Sorting(unittest.TestCase):
    def test_a_short_message_is_a_request_without_asking_claude(self):
        sorter = Sorter("reflection")
        self.assertEqual(modes.sort("What's on Friday?", sorter), "ask")
        self.assertEqual(sorter.requests, [])

    def test_a_long_reflection_is_sorted_as_one(self):
        self.assertEqual(modes.sort(LONG, Sorter("reflection")), "reflect")
        self.assertEqual(modes.sort(LONG, Sorter("request")), "ask")

    def test_a_failure_means_a_request(self):
        failed = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
        self.assertEqual(modes.sort(LONG, Sorter(error=failed)), "ask")

    def test_a_decision_is_asked_with_values_once(self):
        once = modes.as_decision("Should I go to the party?")
        self.assertTrue(once.startswith(modes.DECIDE))
        self.assertEqual(modes.as_decision(once), once)


class TheChatRoute(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.forget_all()
        self.addCleanup(main.conversation.forget_all)

    def use_model(self, replies):
        model = FakeModel(replies)
        swap = mock.patch.object(agent, "claude", model)
        swap.start()
        self.addCleanup(swap.stop)
        return model

    def test_decide_asks_with_values_but_keeps_my_words(self):
        model = self.use_model([answer("Go, but leave early.")])

        self.server.post("/ask", json={"text": "Should I go to the party?", "mode": "decide"}, headers=SIGNED_IN)

        self.assertTrue(model.requests[0]["messages"][-1]["content"].startswith(modes.DECIDE))
        self.assertEqual(main.conversation.list()[0]["asked"], "Should I go to the party?")

    def test_a_chosen_reflection_without_the_lock_says_so(self):
        cannot = reflecting.ReflectionError("Set up the Face ID lock on the Memory screen first.")
        with mock.patch.object(reflecting, "reflect", side_effect=cannot):
            body = self.server.post("/ask", json={"text": LONG, "mode": "reflect"}, headers=SIGNED_IN)

        self.assertEqual(body.status_code, 400)
        self.assertIn("Face ID lock", body.json()["detail"])

    def test_a_sorted_reflection_without_the_lock_goes_to_the_agent(self):
        self.use_model([answer("Sounds like a big day.")])
        cannot = reflecting.ReflectionError("Set up the Face ID lock first.")
        with mock.patch.object(modes, "sort", return_value="reflect"), mock.patch.object(reflecting, "reflect", side_effect=cannot):
            body = self.server.post("/ask", json={"text": LONG}, headers=SIGNED_IN).json()

        self.assertEqual(body["message"], "Sounds like a big day.")

    def test_a_reflection_is_kept_in_the_chat_only_as_a_note(self):
        done = {"id": "r1", "proposed": 2, "waiting": ["a1", "a2"], "skipped": [], "problem": ""}
        with mock.patch.object(reflecting, "reflect", return_value=done):
            body = self.server.post("/ask", json={"text": LONG, "mode": "reflect"}, headers=SIGNED_IN).json()

        self.assertEqual(body["waiting"], ["a1", "a2"])
        self.assertIn("2 things from it are waiting for your tap", body["message"])
        kept = main.conversation.list()[0]
        self.assertEqual(kept["asked"], reflecting.KEPT_REQUEST)
        self.assertNotIn("Today was", kept["answer"])


if __name__ == "__main__":
    unittest.main()
