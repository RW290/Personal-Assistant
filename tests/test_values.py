"""The values model: written only by me, kept only encrypted, read to help me decide, with old versions kept."""
import datetime as dt
import json
import os
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.values import Values
from backend.core.vault import MemorySetupStore, Vault
from backend.tools import values_tool
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
PRF = os.urandom(32)
CONSULT = {"reason": "The user asked for help deciding."}


class TheStore:
    def new_store(self):
        return Values()

    def setUp(self):
        self.store = self.new_store()

    def test_a_change_keeps_the_old_version_and_forget_takes_them_all(self):
        first = self.store.add("principle", "sealed-1", "")
        newer = self.store.change(first["id"], "sealed-2", "sealed-e")
        self.assertEqual([item["text"] for item in self.store.current()], ["sealed-2"])
        self.assertEqual(len(self.store.list()), 2)
        self.assertEqual(self.store.get(newer["id"])["replaces"], first["id"])
        self.assertIsNone(self.store.change(first["id"], "x", ""))
        self.store.add("core", "sealed-3", "")
        self.assertTrue(self.store.forget(newer["id"]))
        self.assertEqual([item["text"] for item in self.store.list()], ["sealed-3"])
        self.assertFalse(self.store.forget(newer["id"]))


class InMemory(TheStore, unittest.TestCase):
    pass


class Deciding(unittest.TestCase):
    def setUp(self):
        self.store, self.vault = Values(), Vault(MemorySetupStore())
        for target, name, value in (
            (values_tool, "values", self.store), (values_tool, "vault", self.vault),
            (webapp, "values", self.store), (webapp, "vault", self.vault), (webapp, "approvals", ApprovalQueue()),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.server = TestClient(main.app)

    def write(self, layer, text, example=""):
        return self.server.post("/api/values", headers=SIGNED_IN, json={"layer": layer, "text": text, "example": example})

    def run_agent(self, model, queue=None, actions=None, request="Should I take the Seattle internship?"):
        return agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=actions or ActionLog(), queue=queue or ApprovalQueue())

    def test_writing_needs_the_lock_and_is_kept_sealed(self):
        self.assertEqual(self.write("core", "Be honest").status_code, 409)
        self.vault.set_up(PRF, "cred-1", "salt")
        self.assertEqual(self.write("core", "Be honest, even when it costs me.", "Told my manager the plan slipped").status_code, 200)
        (stored,) = self.store.list()
        self.assertNotIn("honest", stored["text"])
        self.vault.lock()
        self.assertEqual(self.server.get("/api/values", headers=SIGNED_IN).json()[0]["text"], None)
        self.assertEqual(self.write("nonsense", "x").status_code, 400)

    def test_changing_keeps_history_through_the_routes(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        first = self.write("principle", "Friends come first on weekends.").json()["id"]
        newer = self.server.post(f"/api/values/{first}/change", headers=SIGNED_IN, json={"text": "Friends first on Saturdays."})
        listed = self.server.get("/api/values", headers=SIGNED_IN).json()
        self.assertEqual([(v["text"], v["retired"] is None) for v in listed],
                         [("Friends come first on weekends.", False), ("Friends first on Saturdays.", True)])
        self.assertEqual(self.server.post(f"/api/values/{newer.json()['id']}/forget", headers=SIGNED_IN).status_code, 200)
        self.assertEqual(self.server.get("/api/values", headers=SIGNED_IN).json(), [])

    def test_help_me_decide_reads_them_in_order_and_the_log_keeps_nothing(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        self.write("principle", "Relationships should be equal.")
        self.write("core", "No tolerance for hypocrisy.", "Left a club that preached what it didn't do")
        model = FakeModel([tool_call("values_consult", CONSULT), answer("By your principle that relationships should be equal…")])
        actions = ActionLog()
        self.run_agent(model, actions=actions)
        result = json.loads(model.requests[1]["messages"][-1]["content"][0]["content"])
        self.assertEqual([(v["layer"], v["text"]) for v in result["values"]],
                         [("core", "No tolerance for hypocrisy."), ("principle", "Relationships should be equal.")])
        self.assertEqual(result["values"][0]["example"], "Left a club that preached what it didn't do")
        (logged,) = actions.list()
        self.assertNotIn("Seattle", json.dumps(logged, default=str))

    def test_locked_values_say_to_unlock_and_none_written_is_an_empty_list(self):
        model = FakeModel([tool_call("values_consult", CONSULT), answer("You haven't written any values yet.")])
        self.run_agent(model)
        self.assertEqual(json.loads(model.requests[1]["messages"][-1]["content"][0]["content"]), {"values": [], "decisions": []})
        self.vault.set_up(PRF, "cred-1", "salt")
        self.write("core", "Be kind.")
        self.vault.lock()
        model = FakeModel([tool_call("values_consult", CONSULT), answer("Unlock first.")])
        self.run_agent(model)
        sent = model.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(sent["is_error"])
        self.assertIn("unlock", sent["content"])

    def test_a_suggested_value_is_sealed_and_waits_for_my_tap(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("values_suggest", {"layer": "principle", "text": "Rest is part of the work.",
                                                               "example": "", "reason": "The user asked to add it."})]),
                       queue=queue, request="Add 'rest is part of the work' as a principle")
        (item,) = queue.list(status="pending")
        self.assertEqual(item.summary, "Add a principle to your values")
        self.assertNotIn("Rest", json.dumps(item.arguments))
        self.assertNotIn("Rest", item.request)
        self.assertEqual(self.store.list(), [])
        self.assertEqual(agent.run_approved(queue.decide(item.id, approve=True), ActionLog())[0], True)
        (saved,) = self.store.list()
        self.assertEqual(self.vault.read(saved["text"]), "Rest is part of the work.")


class TheDecisionEval(unittest.TestCase):
    def test_the_made_up_world_has_the_made_up_values_readable(self):
        from evals import cases, runner

        with runner.made_up_world():
            runner.fresh_start(NOW.date())
            listed = json.loads(values_tool.consult(values_tool.ConsultInput(reason="x"), NEW_YORK, NOW))
        self.assertEqual(len(listed["values"]), len(cases.VALUES))
        self.assertEqual(listed["values"][0]["layer"], "core")
        self.assertIsNot(values_tool.values, runner.MADE_UP_VALUES)
