"""What the Ask screen shows while a request runs: the step it is on, never content."""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.core import agent, progress
from backend.core.config import ASSISTANT_TOKEN
from tests.fake_model import FakeModel, answer, tool_call

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
FRIDAY_CALL = {"start_date": "2026-03-06", "end_date": "2026-03-06", "reason": "The user asked about Friday."}


class TheSteps(unittest.TestCase):
    def test_the_loop_names_each_step_in_plain_words(self):
        steps = []
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Dinner at 7.")])

        agent.run_agent("What's on Friday?", main.get_timezone("America/New_York"), client=model, on_step=steps.append)

        self.assertEqual(steps, ["Thinking", "Checking your calendar", "Putting the answer together"])

    def test_every_tool_has_a_step_name(self):
        for tool in agent.TOOLS:
            self.assertTrue(tool.get("doing"), tool["definition"]["name"])


class TheRoute(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()

    def test_the_step_can_be_read_while_the_request_runs_and_is_gone_after(self):
        seen = []

        def look_then_answer(**request):
            seen.append(self.server.get("/api/progress/abcdef0123456789", headers=SIGNED_IN).json())
            return answer("Hello.")

        model = FakeModel([])
        model.create = look_then_answer
        with mock.patch.object(agent, "claude", model):
            self.server.post("/ask", json={"text": "Hi", "progress_id": "abcdef0123456789"}, headers=SIGNED_IN)

        self.assertEqual(seen, [{"step": "Thinking"}])
        self.assertEqual(self.server.get("/api/progress/abcdef0123456789", headers=SIGNED_IN).json(), {"step": None})

    def test_an_id_that_isnt_hex_is_ignored(self):
        with mock.patch.object(agent, "claude", FakeModel([answer("Hello.")])):
            self.server.post("/ask", json={"text": "Hi", "progress_id": "../../etc"}, headers=SIGNED_IN)
        self.assertEqual(progress._steps, {})

    def test_the_progress_route_needs_sign_in(self):
        self.assertEqual(self.server.get("/api/progress/abcdef0123456789").status_code, 401)
