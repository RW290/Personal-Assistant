"""The Face ID lock: notes about people sealed with a lock-only key, readable only after a passkey or recovery-key unlock."""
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
from backend.core import vault as vault_module
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.people import People
from backend.core.vault import MemorySetupStore, Vault, VaultError, b64, new_salt, open_sealed, seal
from backend.tools import people_tool
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
PRF = os.urandom(32)
SECRET_NOTE = "Maya is nervous about her new job and asked me not to tell anyone"


class TheLock(unittest.TestCase):
    def setUp(self):
        self.store = MemorySetupStore()
        self.vault = Vault(self.store)

    def test_set_up_gives_a_recovery_key_once_and_stores_nothing_that_opens_a_note(self):
        recovery = self.vault.set_up(PRF, "cred-1", new_salt())
        sealed = self.vault.seal(SECRET_NOTE)

        stored = json.dumps(self.store.get())
        self.assertNotIn(SECRET_NOTE, sealed)
        self.assertEqual(len(recovery.replace("-", "")), 52)
        for name in ("by_passkey", "by_recovery", "public_key"):
            with self.assertRaises(Exception):
                open_sealed(vault_module.unb64(self.store.get()[name])[:32], sealed)
        self.assertNotIn(recovery, stored)
        self.assertNotIn(b64(PRF), stored)

    def test_unlock_with_the_passkey_or_the_recovery_key_and_never_with_a_wrong_one(self):
        recovery = self.vault.set_up(PRF, "cred-1", new_salt())
        sealed = self.vault.seal(SECRET_NOTE)
        self.vault.lock()
        self.assertIsNone(self.vault.read(sealed))

        with self.assertRaises(VaultError):
            self.vault.unlock(prf_secret=os.urandom(32))
        with self.assertRaises(VaultError):
            self.vault.unlock(recovery="AAAA-BBBB")
        self.assertIsNone(self.vault.read(sealed))

        self.vault.unlock(prf_secret=PRF)
        self.assertEqual(self.vault.read(sealed), SECRET_NOTE)
        self.vault.lock()
        self.vault.unlock(recovery=recovery.lower().replace("-", " "))
        self.assertEqual(self.vault.read(sealed), SECRET_NOTE)

    def test_it_locks_itself_after_the_set_time(self):
        self.vault.set_up(PRF, "cred-1", new_salt())
        sealed = self.vault.seal(SECRET_NOTE)
        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=61)
        with mock.patch.object(self.vault, "now", return_value=later):
            self.assertIsNone(self.vault.read(sealed))
            self.assertFalse(self.vault.status()["unlocked"])

    def test_the_time_is_a_setting_from_a_short_list(self):
        self.vault.set_up(PRF, "cred-1", new_salt())
        self.vault.set_minutes(15)
        self.vault.lock()
        until = self.vault.unlock(prf_secret=PRF)
        self.assertLess(until - dt.datetime.now(dt.timezone.utc), dt.timedelta(minutes=16))
        with self.assertRaises(VaultError):
            self.vault.set_minutes(7)

    def test_set_up_only_once_and_a_passkey_with_no_secret_is_turned_down(self):
        with self.assertRaises(VaultError):
            self.vault.set_up(b"", "cred-1", new_salt())
        self.vault.set_up(PRF, "cred-1", new_salt())
        with self.assertRaises(VaultError):
            self.vault.set_up(PRF, "cred-2", new_salt())

    def test_sealing_works_with_only_the_public_key(self):
        self.vault.set_up(PRF, "cred-1", new_salt())
        public = vault_module.unb64(self.store.get()["public_key"])
        self.vault.lock()
        sealed = seal(public, "Theo likes long walks")
        self.vault.unlock(prf_secret=PRF)
        self.assertEqual(self.vault.read(sealed), "Theo likes long walks")


def note(person_id: str, text: str = SECRET_NOTE) -> dict:
    return {"action": "note", "name": "", "relation": "", "person_id": person_id, "other_person_id": "",
            "note": text, "reason": "The user told me something private about Maya."}


class NotesThroughTheLoop(unittest.TestCase):
    def setUp(self):
        self.people, self.vault = People(), Vault(MemorySetupStore())
        for target, name, value in (
            (people_module, "people", self.people),
            (people_tool, "people", self.people),
            (webapp, "people", self.people),
            (people_module, "vault", self.vault),
            (people_tool, "vault", self.vault),
            (webapp, "vault", self.vault),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.maya = self.people.add("Maya Okafor", "my sister")

    def ask(self, model, queue, actions=None):
        return agent.run_agent(
            "Remember that " + SECRET_NOTE, NEW_YORK, client=model, now=NOW, actions=actions or ActionLog(), queue=queue
        )

    def test_without_the_lock_a_note_is_turned_down(self):
        model = FakeModel([tool_call("people_update", note(self.maya["id"])), answer("Set up the lock first.")])
        queue = ApprovalQueue()
        self.ask(model, queue)
        (result,) = model.requests[1]["messages"][-1]["content"]
        self.assertIn("isn't set up yet", result["content"])
        self.assertEqual(queue.list(), [])

    def test_a_note_is_sealed_before_it_waits_and_nothing_keeps_its_text(self):
        self.vault.set_up(PRF, "cred-1", new_salt())
        queue, actions = ApprovalQueue(), ActionLog()
        self.ask(FakeModel([tool_call("people_update", note(self.maya["id"]))]), queue, actions)

        (item,) = queue.list()
        self.assertEqual(item.summary, "Keep a private note about Maya Okafor")
        kept = json.dumps([item.model_dump(mode="json"), actions.list()], default=str)
        self.assertNotIn("nervous", kept)
        self.assertEqual(agent.run_approved(queue.decide(item.id, approve=True), ActionLog())[0], True)
        (stored,) = self.people.list_notes()
        self.assertNotIn("nervous", stored["sealed"])

    def test_claude_reads_notes_only_while_unlocked(self):
        self.vault.set_up(PRF, "cred-1", new_salt())
        self.people.add_note(self.maya["id"], self.vault.seal(SECRET_NOTE))

        model = FakeModel([answer("She's nervous about her new job.")])
        self.ask(model, ApprovalQueue())
        self.assertIn(f"Maya Okafor: {SECRET_NOTE}", model.requests[0]["system"][2]["text"])

        self.vault.lock()
        model = FakeModel([answer("Your notes are locked.")])
        self.ask(model, ApprovalQueue())
        system = model.requests[0]["system"][2]["text"]
        self.assertNotIn("nervous", system)
        self.assertIn("1 private notes about these people, locked", system)

    def test_the_web_app_sets_up_unlocks_shows_and_forgets(self):
        server = TestClient(main.app)
        swap = mock.patch.object(webapp, "action_log", ActionLog())
        swap.start()
        self.addCleanup(swap.stop)

        status = server.get("/api/vault", headers=SIGNED_IN).json()
        self.assertFalse(status["set_up"])
        done = server.post("/api/vault/setup", headers=SIGNED_IN,
                           json={"prf": b64(PRF), "credential_id": "cred-1", "salt": status["salt"]}).json()
        self.assertTrue(done["unlocked"])
        recovery = done["recovery_key"]
        self.assertNotIn("recovery_key", server.get("/api/vault", headers=SIGNED_IN).json())

        saved = self.people.add_note(self.maya["id"], self.vault.seal(SECRET_NOTE))
        self.assertEqual(server.get("/api/people", headers=SIGNED_IN).json()["notes"][0]["text"], SECRET_NOTE)

        server.post("/api/vault/lock", headers=SIGNED_IN)
        self.assertIsNone(server.get("/api/people", headers=SIGNED_IN).json()["notes"][0]["text"])
        wrong = server.post("/api/vault/unlock", headers=SIGNED_IN, json={"prf": b64(os.urandom(32))})
        self.assertEqual(wrong.status_code, 400)
        self.assertTrue(server.post("/api/vault/unlock", headers=SIGNED_IN, json={"recovery_key": recovery}).json()["unlocked"])
        self.assertEqual(server.post("/api/vault/minutes", headers=SIGNED_IN, json={"minutes": 7}).status_code, 400)

        self.assertEqual(server.post(f"/api/people/notes/{saved['id']}/forget", headers=SIGNED_IN).status_code, 200)
        self.assertEqual(self.people.list_notes(), [])
        self.assertEqual(server.post("/api/vault/lock").status_code, 401)

    def test_the_approval_card_shows_the_note_only_while_unlocked(self):
        self.vault.set_up(PRF, "cred-1", new_salt())
        queue = ApprovalQueue()
        self.ask(FakeModel([tool_call("people_update", note(self.maya["id"]))]), queue)
        (item,) = queue.list()
        self.assertEqual(webapp.shown(item).preview, SECRET_NOTE)
        self.vault.lock()
        self.assertIsNone(webapp.shown(item).preview)

    def test_forgetting_someone_forgets_their_notes(self):
        self.vault.set_up(PRF, "cred-1", new_salt())
        self.people.add_note(self.maya["id"], self.vault.seal(SECRET_NOTE))
        self.people.forget(self.maya["id"])
        self.assertEqual(self.people.list_notes(), [])


if __name__ == "__main__":
    unittest.main()
