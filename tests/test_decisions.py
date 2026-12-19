"""The decision log: the store, the routes, the decisions_log tool behind a tap, values_consult reading decisions,
reflections proposing values and decisions, and the "would Ryan do this?" eval plumbing. All made up."""
import datetime as dt
import json
import os
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent, reflections
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.decisions import Decisions, PostgresDecisions
from backend.core.values import Values
from backend.core.vault import MemorySetupStore, Vault
from backend.tools import values_tool
from evals import ryan, runner
from tests.fake_model import FakeModel, _Parsed, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
PRF = os.urandom(32)
URL = os.environ.get("TEST_DATABASE_URL", "")
IS_A_TEST_DATABASE = URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test")
LOG = {"situation": "Free concert tickets the day I promised to help Jordan move", "chose": "Helped Jordan move",
       "why": "I said I would", "value_ids": [], "reason": "The user said what they decided."}


class TheStore:
    def test_newest_last_recent_and_forget(self):
        first = self.store.add("s1", "c1", "", [])
        self.store.add("s2", "c2", "w2", ["v1"], source="scenario")
        self.assertEqual([item["chose"] for item in self.store.recent(1)], ["c2"])
        self.assertEqual(self.store.list()[1]["value_ids"], ["v1"])
        self.assertTrue(self.store.forget(first["id"]))
        self.assertFalse(self.store.forget(first["id"]))
        self.assertEqual(len(self.store.list()), 1)


class InMemory(TheStore, unittest.TestCase):
    def setUp(self):
        self.store = Decisions()


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class OnPostgres(TheStore, unittest.TestCase):
    def setUp(self):
        self.store = PostgresDecisions(URL)
        self.store.clear()
        self.addCleanup(self.store.clear)


class TheLog(unittest.TestCase):
    def setUp(self):
        self.values, self.decisions, self.vault = Values(), Decisions(), Vault(MemorySetupStore())
        for target, name, value in (
            (values_tool, "values", self.values), (values_tool, "decisions", self.decisions),
            (values_tool, "vault", self.vault), (webapp, "values", self.values),
            (webapp, "decisions", self.decisions), (webapp, "vault", self.vault),
            (webapp, "approvals", ApprovalQueue()),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.server = TestClient(main.app)

    def run_agent(self, model, queue=None, request="Should I take the Seattle internship?"):
        return agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=ActionLog(),
                               queue=queue or ApprovalQueue())

    def test_routes_need_the_lock_seal_everything_and_hide_it_when_locked(self):
        body = {"situation": "Gym or party", "chose": "Gym", "why": "Health first"}
        self.assertEqual(self.server.post("/api/decisions", headers=SIGNED_IN, json=body).status_code, 409)
        self.vault.set_up(PRF, "cred-1", "salt")
        made = self.server.post("/api/decisions", headers=SIGNED_IN, json=body).json()["id"]
        (stored,) = self.decisions.list()
        self.assertNotIn("Gym", json.dumps(stored, default=str))
        listed = self.server.get("/api/decisions", headers=SIGNED_IN).json()
        self.assertEqual((listed[0]["chose"], listed[0]["why"]), ("Gym", "Health first"))
        self.vault.lock()
        self.assertIsNone(self.server.get("/api/decisions", headers=SIGNED_IN).json()[0]["chose"])
        self.assertEqual(self.server.post("/api/decisions", headers=SIGNED_IN, json={"situation": "x", "chose": ""}).status_code, 400)
        self.assertEqual(self.server.post(f"/api/decisions/{made}/forget", headers=SIGNED_IN).status_code, 200)
        self.assertEqual(self.decisions.list(), [])

    def test_a_stated_decision_is_sealed_and_waits_for_my_tap(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("decisions_log", LOG)]), queue=queue,
                       request="Log that I helped Jordan move instead of the concert")
        (item,) = queue.list(status="pending")
        self.assertEqual(item.summary, "Log a decision in your decision log")
        self.assertNotIn("Jordan", json.dumps(item.arguments))
        self.assertEqual(self.decisions.list(), [])
        self.assertTrue(agent.run_approved(queue.decide(item.id, approve=True), ActionLog())[0])
        (saved,) = self.decisions.list()
        self.assertEqual(self.vault.read(saved["chose"]), "Helped Jordan move")
        self.assertEqual(saved["source"], "assistant")

    def test_unknown_value_ids_are_dropped(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        kept = self.values.add("core", self.vault.seal("Keep promises"), "")
        write = values_tool.prepare_log(values_tool.LogInput.model_validate({**LOG, "value_ids": [kept["id"], "made-up"]}),
                                        NEW_YORK, NOW)
        self.assertEqual(write["value_ids"], [kept["id"]])

    def test_consult_reads_values_and_the_latest_decisions(self):
        self.vault.set_up(PRF, "cred-1", "salt")
        self.values.add("core", self.vault.seal("Keep promises"), "")
        self.decisions.add(self.vault.seal("Concert or helping Jordan"), self.vault.seal("Helped Jordan"),
                           self.vault.seal("Promised"), [])
        model = FakeModel([tool_call("values_consult", {"reason": "A decision."}), answer("Like last time…")])
        self.run_agent(model)
        result = json.loads(model.requests[1]["messages"][-1]["content"][0]["content"])
        self.assertEqual(result["decisions"][0]["chose"], "Helped Jordan")
        self.assertEqual(result["decisions"][0]["why"], "Promised")


class FromReflections(unittest.TestCase):
    def test_a_value_becomes_a_values_suggestion(self):
        proposal = reflections.Proposal(kind="value", name="", other_name="", text="I never cancel on friends last minute.",
                                        due=None, layer="core", why="Went to Maya's even though I was tired")
        name, arguments = reflections.as_tool_call(proposal, {})
        self.assertEqual(name, "values_suggest")
        self.assertEqual((arguments["layer"], arguments["example"]), ("core", "Went to Maya's even though I was tired"))

    def test_a_decision_becomes_a_log_entry_and_needs_what_was_chosen(self):
        made = reflections.Proposal(kind="decision", name="", other_name="", text="Party or study", due=None,
                                    chose="Studied", why="Exam Monday")
        self.assertEqual(reflections.as_tool_call(made, {})[0], "decisions_log")
        empty = reflections.Proposal(kind="decision", name="", other_name="", text="Party or study", due=None)
        self.assertIsInstance(reflections.as_tool_call(empty, {}), str)


class WouldRyan(unittest.TestCase):
    DATA = {"values": [{"layer": "core", "text": "Keep promises", "example": ""}],
            "decisions": [{"id": "a", "situation": "Concert or move", "options": ["move", "concert"], "chose": "move"},
                          {"id": "b", "situation": "Gym or party", "options": ["gym", "party"], "chose": "gym", "why": "health"}]}

    def test_the_held_out_decision_is_left_out_of_the_log(self):
        with runner.made_up_world():
            ryan.seed(self.DATA, "a")
            seeded = [runner.MADE_UP_VAULT.read(item["chose"]) for item in runner.MADE_UP_DECISIONS.list()]
        self.assertEqual(seeded, ["gym"])

    def test_the_question_lists_the_options(self):
        self.assertEqual(ryan.question(self.DATA["decisions"][0]), "Concert or move My options: move; concert. What should I do?")

    def test_a_full_run_scores_matches(self):
        model = FakeModel([answer("Help him move."), answer("Go to the party.")])
        model.reviews = [_Parsed(ryan.Match(matches=True, leaned_to="move")),
                         _Parsed(ryan.Match(matches=False, leaned_to="party"))]
        results = ryan.run(model, self.DATA, NOW, say=lambda line: None)
        self.assertEqual([r["matches"] for r in results], [True, False])
        self.assertEqual(ryan.summary(results)[0], "Predicted my real choice: 1/2 (50%)")

    def test_missing_fields_are_refused(self):
        with self.assertRaises(ValueError):
            path = __import__("pathlib").Path(self.id() + ".json")
            path.write_text(json.dumps({"decisions": [{"id": "x", "situation": "s", "options": [], "chose": "c"}]}))
            try:
                ryan.load(path)
            finally:
                path.unlink()

    def test_the_example_file_loads(self):
        data = ryan.load(__import__("pathlib").Path("evals/private_example.json"))
        self.assertEqual(data["decisions"][0]["chose"], "help him move")
