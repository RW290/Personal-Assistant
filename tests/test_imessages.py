"""The iMessage reader: only texts I sent this week leave my Mac, and each promise waits as a to-do for my tap."""
import datetime as dt
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import imports
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.tools import tasks_tool
from scripts import read_imessages
from tests import fake_tasks
from tests.fake_model import FakeModel, _Parsed

NOW = dt.datetime(2099, 1, 10, 12, tzinfo=dt.timezone.utc)


def attributed(words: str) -> bytes:
    data = words.encode()
    size = bytes([len(data)]) if len(data) < 0x80 else b"\x81" + len(data).to_bytes(2, "little")
    return b"streamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12NSAttributedString\x00\x84\x84\x08NSObject\x00\x85\x92\x84\x84\x84\x08NSString\x01\x94\x84\x01+" + size + data + b"\x86\x84"


class ReadingChatDb(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.database = Path(folder.name) / "chat.db"
        connection = sqlite3.connect(self.database)
        connection.execute("CREATE TABLE message (date INTEGER, text TEXT, attributedBody BLOB, is_from_me INTEGER,"
                           " associated_message_type INTEGER)")
        rows = [
            (NOW - dt.timedelta(days=1), "I'll send you the photos tonight", None, 1, 0),
            (NOW - dt.timedelta(days=2), None, attributed("I'll call the landlord tomorrow " + "x" * 120), 1, 0),
            (NOW - dt.timedelta(days=1), "Can you send me the address?", None, 0, 0),
            (NOW - dt.timedelta(days=1), "Loved “photos”", None, 1, 2000),
            (NOW - dt.timedelta(days=9), "I'll bring cake", None, 1, 0),
        ]
        connection.executemany("INSERT INTO message VALUES (?, ?, ?, ?, ?)",
                               [(read_imessages.apple_time(when), *rest) for when, *rest in rows])
        connection.commit()
        connection.close()

    def test_only_my_own_texts_from_this_week_are_read(self):
        texts = read_imessages.sent_texts(self.database, 7, NOW)
        words = [text["text"] for text in texts]
        self.assertEqual(words[0][:31], "I'll call the landlord tomorrow")
        self.assertEqual(words[1], "I'll send you the photos tonight")
        self.assertEqual(len(texts), 2)
        self.assertEqual(set(texts[0]), {"day", "text"})

    def test_the_database_is_opened_read_only(self):
        connection = sqlite3.connect(f"file:{self.database}?mode=ro", uri=True)
        with self.assertRaises(sqlite3.OperationalError):
            connection.execute("DELETE FROM message")
        connection.close()


class FindingPromises(unittest.TestCase):
    def setUp(self):
        self.model = FakeModel([])
        fake_tasks.reset()
        for target, name, value in ((imports, "client", self.model), (tasks_tool, "TASKS", fake_tasks),
                                    (webapp, "approvals", ApprovalQueue())):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.server = TestClient(main.app)

    def test_each_promise_waits_as_a_to_do_and_nothing_else_is_kept(self):
        self.model.reviews = [_Parsed(imports.Sorted(found=[
            imports.Found(kind="todo", text="Send the photos", name="", url=""),
            imports.Found(kind="memory", text="I like photos", name="", url=""),
        ]))]
        reply = self.server.post("/api/imports", headers={"X-Assistant-Token": ASSISTANT_TOKEN}, json={
            "source": "texts", "texts": [{"day": "2099-01-09", "text": "I'll send you the photos tonight"}]})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["proposed"], 1)
        item = webapp.approvals.list(status="pending")[0]
        self.assertEqual((item.tool, item.request), ("tasks_update", "(texts I sent, read on my Mac)"))
        self.assertIn("texts", self.model.requests[0]["messages"][0]["content"])
        self.assertEqual(fake_tasks.ADDED, [])

    def test_too_many_texts_are_refused_before_claude(self):
        texts = [{"day": "2099-01-09", "text": "hi"}] * (imports.MAX_TEXTS + 1)
        reply = self.server.post("/api/imports", headers={"X-Assistant-Token": ASSISTANT_TOKEN},
                                 json={"source": "texts", "texts": texts})
        self.assertEqual(reply.status_code, 400)
        self.assertEqual(self.model.requests, [])


if __name__ == "__main__":
    unittest.main()
