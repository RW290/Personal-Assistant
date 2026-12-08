"""Pinned memories: always sent with a request, chosen and forgotten on the web app's Memory screen."""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent, memory, recall
from backend.core.action_log import ActionLog
from backend.core.config import ASSISTANT_TOKEN
from backend.core.memory import MAX_PINNED, Memory
from tests import fake_embeddings

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}


class Pinned(unittest.TestCase):
    def setUp(self):
        self.memory, self.actions = Memory(), ActionLog()
        for target, name, value in (
            (memory, "memory", self.memory),
            (recall, "memory", self.memory),
            (webapp, "memory", self.memory),
            (webapp, "action_log", self.actions),
            (fake_embeddings, "AVAILABLE", True),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.server = TestClient(main.app)

    def fill(self, count: int) -> list[dict]:
        return [self.memory.add(f"Made-up fact number {n}") for n in range(count)]

    def test_a_pinned_memory_is_sent_even_when_the_search_would_leave_it_out(self):
        items = self.fill(12)
        self.memory.set_pinned(items[0]["id"], True)
        with mock.patch.object(recall, "closest", lambda question, rest, count: rest[-count:]):
            sent, total = recall.relevant("Anything")

        self.assertEqual(total, 12)
        self.assertIn(items[0]["id"], [item["id"] for item in sent])
        self.assertEqual(len(sent), recall.MATCHES + 1)

    def test_pinned_memories_are_marked_for_claude(self):
        (item,) = self.fill(1)
        self.memory.set_pinned(item["id"], True)

        text = agent.build_memory_context(self.memory.list(), 1, main.get_timezone("America/New_York"))

        self.assertIn("Made-up fact number 0 (pinned)", text)

    def test_the_memory_screen_lists_pins_and_forgets(self):
        first, second = self.fill(2)

        shown = self.server.get("/api/memories", headers=SIGNED_IN).json()
        self.assertEqual([item["id"] for item in shown], [second["id"], first["id"]])

        pinned = self.server.post(f"/api/memories/{first['id']}/pin", json={"pinned": True}, headers=SIGNED_IN).json()
        self.assertIs(pinned["pinned"], True)
        self.assertIs(self.memory.get(first["id"])["pinned"], True)

        self.server.post(f"/api/memories/{second['id']}/forget", headers=SIGNED_IN)
        self.assertIsNone(self.memory.get(second["id"]))
        (logged,) = self.actions.list()
        self.assertEqual(logged["what"], "Forget: “Made-up fact number 1”")

    def test_pins_are_capped(self):
        items = self.fill(MAX_PINNED + 1)
        for item in items[:MAX_PINNED]:
            self.memory.set_pinned(item["id"], True)

        response = self.server.post(f"/api/memories/{items[-1]['id']}/pin", json={"pinned": True}, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 409)

    def test_an_unknown_memory_is_a_404(self):
        self.assertEqual(self.server.post("/api/memories/deadbeef/forget", headers=SIGNED_IN).status_code, 404)
