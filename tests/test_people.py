"""People memory: who I know and how they connect, names and relationships only, each change behind a tap."""
import datetime as dt
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent
from backend.core import people as people_module
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.people import People
from backend.tools import people_tool
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}


def change(action, name="", relation="", person_id="", other_person_id="", note="") -> dict:
    return {"action": action, "name": name, "relation": relation, "person_id": person_id,
            "other_person_id": other_person_id, "note": note, "reason": "The user told me about someone."}


class TheStore:
    def new_store(self):
        return People()

    def setUp(self):
        self.store = self.new_store()

    def test_add_change_link_and_forget(self):
        maya = self.store.add("Maya Okafor", "my sister")
        jordan = self.store.add("Jordan Bell", "")
        self.assertTrue(self.store.change(jordan["id"], "Jordan Bell", "my friend from college"))
        link = self.store.link(maya["id"], jordan["id"], "partners")

        self.assertEqual([p["relation"] for p in self.store.list()], ["my sister", "my friend from college"])
        self.assertEqual([l["id"] for l in self.store.list_links()], [link["id"]])

        self.assertTrue(self.store.forget(maya["id"]))
        self.assertEqual([p["name"] for p in self.store.list()], ["Jordan Bell"])
        self.assertEqual(self.store.list_links(), [])
        self.assertFalse(self.store.forget(maya["id"]))
        self.assertFalse(self.store.change("no-such", "x", ""))

    def test_unlink(self):
        a, b = self.store.add("Priya Raman", ""), self.store.add("Theo Lindqvist", "")
        link = self.store.link(a["id"], b["id"], "Priya is Theo's manager")
        self.assertTrue(self.store.unlink(link["id"]))
        self.assertFalse(self.store.unlink(link["id"]))


class InMemory(TheStore, unittest.TestCase):
    pass


class ThroughTheLoop(unittest.TestCase):
    def setUp(self):
        self.store = People()
        for target in (people_module, people_tool, webapp):
            swap = mock.patch.object(target, "people", self.store)
            swap.start()
            self.addCleanup(swap.stop)

    def run_agent(self, model, queue):
        return agent.run_agent("Maya is my sister", NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=queue)

    def approve(self, queue):
        (item,) = queue.list(status="pending")
        return agent.run_approved(queue.decide(item.id, approve=True), ActionLog())

    def test_adding_someone_waits_for_my_tap_and_then_goes_with_every_request(self):
        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("people_update", change("add", "Maya  Okafor", "my sister"))]), queue)

        (item,) = queue.list(status="pending")
        self.assertEqual(item.summary, "Add Maya Okafor (my sister)")
        self.assertEqual(self.store.list(), [])
        self.assertEqual(self.approve(queue), (True, "Added Maya Okafor."))

        model = FakeModel([answer("Maya is your sister.")])
        self.run_agent(model, ApprovalQueue())
        (maya,) = self.store.list()
        self.assertIn(f"[{maya['id']}] Maya Okafor: my sister", model.requests[0]["system"][2]["text"])

    def test_linking_two_people_and_forgetting_one(self):
        maya, jordan = self.store.add("Maya Okafor", "my sister"), self.store.add("Jordan Bell", "")
        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("people_update", change("link", relation="partners", person_id=maya["id"],
                                                                     other_person_id=jordan["id"]))]), queue)
        self.assertEqual(queue.list()[0].summary, "Link Maya Okafor and Jordan Bell: partners")
        self.approve(queue)

        model = FakeModel([answer("They're partners.")])
        self.run_agent(model, ApprovalQueue())
        self.assertIn("Maya Okafor and Jordan Bell: partners", model.requests[0]["system"][2]["text"])

        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("people_update", change("forget", person_id=maya["id"]))]), queue)
        self.assertEqual(queue.list()[0].summary, "Forget Maya Okafor")
        self.approve(queue)
        self.assertEqual([p["name"] for p in self.store.list()], ["Jordan Bell"])
        self.assertEqual(self.store.list_links(), [])

    def test_mistakes_go_back_as_errors(self):
        maya = self.store.add("Maya Okafor", "my sister")
        for arguments, words in [
            (change("add", "maya okafor", "sister"), "already in the list"),
            (change("change", "Maya", "", person_id="nobody00"), "No one has that id"),
            (change("link", relation="same", person_id=maya["id"], other_person_id=maya["id"]), "two different people"),
            (change("link", person_id=maya["id"], other_person_id=maya["id"]), "link needs other_person_id and a relation"),
            (change("add"), "add needs a name"),
        ]:
            queue = ApprovalQueue()
            model = FakeModel([tool_call("people_update", arguments), answer("Sorry.")])
            self.run_agent(model, queue)
            (result,) = model.requests[1]["messages"][-1]["content"]
            self.assertTrue(result["is_error"], words)
            self.assertIn(words, result["content"])
            self.assertEqual(queue.list(), [])

    def test_with_no_people_nothing_is_added_to_the_prompt(self):
        model = FakeModel([answer("Hi.")])
        self.run_agent(model, ApprovalQueue())
        self.assertNotIn("People they know", model.requests[0]["system"][2]["text"])

    def test_the_memory_screen_lists_and_forgets_people_and_links(self):
        server = TestClient(main.app)
        actions = ActionLog()
        swap = mock.patch.object(webapp, "action_log", actions)
        swap.start()
        self.addCleanup(swap.stop)
        maya, jordan = self.store.add("Maya Okafor", "my sister"), self.store.add("Jordan Bell", "")
        link = self.store.link(maya["id"], jordan["id"], "partners")

        shown = server.get("/api/people", headers=SIGNED_IN).json()
        self.assertEqual([p["name"] for p in shown["people"]], ["Maya Okafor", "Jordan Bell"])
        self.assertEqual(shown["links"], [{"id": link["id"], "names": ["Maya Okafor", "Jordan Bell"], "relation": "partners"}])

        self.assertEqual(server.post(f"/api/people/links/{link['id']}/forget", headers=SIGNED_IN).status_code, 200)
        self.assertEqual(server.post(f"/api/people/{maya['id']}/forget", headers=SIGNED_IN).status_code, 200)
        self.assertEqual(server.post(f"/api/people/{maya['id']}/forget", headers=SIGNED_IN).status_code, 404)
        self.assertEqual([p["name"] for p in self.store.list()], ["Jordan Bell"])
        self.assertEqual(sorted(a["what"] for a in actions.list()), ["Forget Maya Okafor", "Forget a link between two people"])
        self.assertEqual(server.get("/api/people").status_code, 401)


if __name__ == "__main__":
    unittest.main()
