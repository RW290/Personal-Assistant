"""Reflections: kept only encrypted, with the people, notes, memories and to-dos Claude finds proposed for my tap."""
import datetime as dt
import json
import os
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent
from backend.core import people as people_module
from backend.core import reflections as reflections_module
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.memory import Memory
from backend.core.people import People
from backend.core.reflections import KEPT_REQUEST, Proposal, Proposals, Reflections
from backend.core.vault import MemorySetupStore, Vault
from backend.tools import memory_tool, people_tool, tasks_tool
from tests import fake_tasks
from tests.fake_model import FakeModel, _Parsed

NEW_YORK = ZoneInfo("America/New_York")
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
PRF = os.urandom(32)
REFLECTION = "Dinner with Maya Okafor. She's nervous about her new job. I need to send her the recipe by Friday."


def found(*proposals) -> _Parsed:
    return _Parsed(Proposals(proposals=list(proposals)))


def proposal(kind, name="", other_name="", text="", due=None) -> Proposal:
    return Proposal(kind=kind, name=name, other_name=other_name, text=text, due=due)


class Reflecting(unittest.TestCase):
    def setUp(self):
        self.people, self.vault, self.kept = People(), Vault(MemorySetupStore()), Reflections()
        self.model = FakeModel([])
        fake_tasks.reset()
        for target, name, value in (
            (people_module, "people", self.people),
            (people_tool, "people", self.people),
            (reflections_module, "people", self.people),
            (people_module, "vault", self.vault),
            (people_tool, "vault", self.vault),
            (reflections_module, "vault", self.vault),
            (webapp, "vault", self.vault),
            (reflections_module, "reflections", self.kept),
            (reflections_module, "client", self.model),
            (memory_tool, "memory", Memory()),
            (tasks_tool, "TASKS", fake_tasks),
            (webapp, "approvals", ApprovalQueue()),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.queue = webapp.approvals
        self.server = TestClient(main.app)
        self.maya = self.people.add("Maya Okafor", "my sister")

    def reflect(self, text=REFLECTION):
        return self.server.post("/api/reflections", headers=SIGNED_IN, json={"text": text, "timezone": "America/New_York"})

    def test_without_the_lock_nothing_is_saved_or_sent_to_claude(self):
        response = self.reflect()
        self.assertEqual(response.status_code, 400)
        self.assertIn("Face ID lock", response.json()["detail"])
        self.assertEqual(self.kept.list(), [])
        self.assertEqual(self.model.requests, [])

    def test_a_reflection_is_sealed_and_what_it_finds_waits_for_my_tap(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        self.model.reviews = [found(
            proposal("note", "maya okafor", text="Nervous about her new job."),
            proposal("todo", text="Send Maya the recipe", due="2099-01-02"),
            proposal("memory", text="I cook for my family on Sundays."),
            proposal("person", "Jordan Bell", text="Maya's partner"),
            proposal("link", "Maya Okafor", "Jordan Bell", text="partners"),
        )]
        result = self.reflect().json()

        self.assertEqual(result["proposed"], 4)
        self.assertEqual(len(result["skipped"]), 1)
        self.assertIn("add Maya Okafor and Jordan Bell first", result["skipped"][0])
        (stored,) = self.kept.list()
        self.assertNotIn("nervous", stored["sealed"])

        pending = self.queue.list(status="pending")
        self.assertEqual({item.tool for item in pending}, {"people_update", "tasks_update", "memory_update"})
        self.assertTrue(all(item.request == KEPT_REQUEST for item in pending))
        self.assertEqual(len({item.request_id for item in pending}), 1)
        note = next(item for item in pending if item.arguments.get("action") == "note")
        self.assertNotIn("nervous", json.dumps(note.model_dump(mode="json")).lower())

        sent = json.loads(self.model.requests[0]["messages"][0]["content"])
        self.assertIn("today", sent)
        self.assertEqual(sent["people_they_know"], ["Maya Okafor (my sister)"])

    def test_approving_a_found_note_keeps_it_encrypted(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        self.model.reviews = [found(proposal("note", "Maya Okafor", text="Nervous about her new job."))]
        self.reflect()
        (item,) = self.queue.list(status="pending")
        ok, _ = agent.run_approved(self.queue.decide(item.id, approve=True), ActionLog())
        self.assertTrue(ok)
        (stored,) = self.people.list_notes()
        self.assertEqual(self.vault.read(stored["sealed"]), "Nervous about her new job.")

    def test_reading_back_only_while_unlocked_and_forgetting(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        self.model.reviews = [found()]
        saved = self.reflect().json()
        self.assertEqual(saved["proposed"], 0)

        (shown,) = self.server.get("/api/reflections", headers=SIGNED_IN).json()
        self.assertEqual(shown["text"], REFLECTION)
        self.vault.lock()
        (shown,) = self.server.get("/api/reflections", headers=SIGNED_IN).json()
        self.assertIsNone(shown["text"])

        self.assertEqual(self.server.post(f"/api/reflections/{saved['id']}/forget", headers=SIGNED_IN).status_code, 200)
        self.assertEqual(self.kept.list(), [])
        self.assertEqual(self.server.post(f"/api/reflections/{saved['id']}/forget", headers=SIGNED_IN).status_code, 404)

    def test_a_past_due_date_and_an_unknown_person_are_left_out_with_a_reason(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        self.model.reviews = [found(
            proposal("todo", text="Pay the deposit", due="2020-01-01"),
            proposal("note", "Theo Lindqvist", text="Moving to Oslo."),
            proposal("person", "Maya Okafor", text="my sister"),
        )]
        result = self.reflect().json()
        self.assertEqual(result["proposed"], 0)
        self.assertEqual(len(result["skipped"]), 3)
        self.assertIn("already passed", result["skipped"][0])
        self.assertIn("add Theo Lindqvist first", result["skipped"][1])
        self.assertIn("already known", result["skipped"][2])

    def test_an_empty_or_huge_reflection_is_turned_down(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        self.assertEqual(self.reflect("   ").status_code, 400)
        self.assertEqual(self.reflect("x" * 20001).status_code, 400)
        self.assertEqual(self.model.requests, [])


if __name__ == "__main__":
    unittest.main()
