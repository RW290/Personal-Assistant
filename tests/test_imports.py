"""Imports: Apple Notes sorted by Claude and Instagram saved posts read by code, every find waiting for a tap."""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import imports
from backend.core import records as records_module
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.memory import Memory
from backend.core.people import People
from backend.core.records import Records
from backend.tools import memory_tool, records_tool, tasks_tool
from tests import fake_tasks
from tests.fake_model import FakeModel, _Parsed

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
NOTES = [{"title": "Gifts", "body": "Jordan wants a record player"}, {"title": "Trips", "body": "Lisbon in spring"}]
EXPORT = {"saved_saved_media": [
    {"title": "made_up_baker", "string_map_data": {"Saved on": {"href": "https://www.instagram.com/p/AAA111/",
                                                                "timestamp": 1760000000}}},
    {"title": "made_up_hiker", "string_map_data": {"Saved on": {"href": "https://www.instagram.com/reel/BBB222/"}}},
    {"title": "elsewhere", "string_map_data": {"Saved on": {"href": "https://evil.example/p/x"}}},
]}


def found(*items) -> _Parsed:
    return _Parsed(imports.Sorted(found=[imports.Found(kind=k, text=t, name=n, url=u) for k, t, n, u in items]))


class Importing(unittest.TestCase):
    def setUp(self):
        self.model, self.people, self.records = FakeModel([]), People(), Records()
        for target, name, value in (
            (imports, "client", self.model), (imports, "people", self.people),
            (records_tool, "people", self.people), (records_tool, "records", self.records),
            (records_module, "records", self.records), (memory_tool, "memory", Memory()),
            (tasks_tool, "TASKS", fake_tasks), (webapp, "approvals", ApprovalQueue()),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.server = TestClient(main.app)
        self.jordan = self.people.add("Jordan Bell", "my friend")

    def post(self, body):
        return self.server.post("/api/imports", headers=SIGNED_IN, json=body)

    def test_notes_are_sorted_and_each_find_waits_for_a_tap(self):
        self.model.reviews = [found(("gift_idea", "A record player", "jordan bell", ""), ("travel", "Lisbon in spring", "", ""),
                                    ("memory", "I like early flights", "", ""), ("page", "Bad link", "", "http://x.example"))]
        reply = self.post({"source": "notes", "notes": NOTES})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual((reply.json()["proposed"], len(reply.json()["skipped"])), (3, 1))
        summaries = [item.summary for item in webapp.approvals.list(status="pending")]
        self.assertIn("Keep a gift idea: A record player (Jordan Bell)", summaries)
        self.assertEqual(self.records.list_items(), [])
        self.assertTrue(all(item.request == "(an Apple Notes import)" for item in webapp.approvals.list()))
        self.assertIn("Lisbon in spring", self.model.requests[0]["messages"][0]["content"])

    def test_instagram_saved_posts_need_no_model_and_only_instagram_links(self):
        reply = self.post({"source": "instagram", "export": EXPORT})
        self.assertEqual(reply.json(), {"proposed": 2, "skipped": []})
        self.assertEqual(self.model.requests, [])
        waiting = webapp.approvals.list(status="pending")
        self.assertEqual({item.arguments["url"] for item in waiting},
                         {"https://www.instagram.com/p/AAA111/", "https://www.instagram.com/reel/BBB222/"})
        self.assertTrue(any("@made_up_baker" in item.summary for item in waiting))

    def test_bad_imports_are_refused_with_a_reason(self):
        self.assertEqual(self.post({"source": "notes", "notes": []}).status_code, 400)
        self.assertEqual(self.post({"source": "notes", "notes": [{"title": "x", "body": "y"}] * 51}).status_code, 400)
        self.assertIn("No saved posts", self.post({"source": "instagram", "export": {"x": 1}}).json()["detail"])
        self.assertEqual(self.post({"source": "contacts"}).status_code, 400)
        self.assertEqual(self.server.post("/api/imports", json={"source": "notes", "notes": NOTES}).status_code, 401)

    def test_a_failed_sort_saves_nothing(self):
        import anthropic
        import httpx

        def broken(**request):
            raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

        self.model.parse = broken
        reply = self.post({"source": "notes", "notes": NOTES})
        self.assertEqual(reply.status_code, 400)
        self.assertEqual(webapp.approvals.list(), [])
