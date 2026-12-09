"""Files I hand it: a PDF or a picture goes to Claude for that one request, checked by its bytes, and is never kept."""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.core import agent, files
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.conversation import Conversation
from tests.fake_model import FakeModel, answer

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
PDF = b"%PDF-1.7 a made-up receipt"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class Kinds(unittest.TestCase):
    def test_the_bytes_decide_the_kind(self):
        self.assertEqual(files.as_block(PDF)["type"], "document")
        self.assertEqual(files.as_block(PNG)["source"]["media_type"], "image/png")
        self.assertEqual(files.media_type(b"RIFF1234WEBPVP8 "), "image/webp")
        for data, says in ((b"", "empty"), (b"PK\x03\x04 a word file", "Only PDFs"),
                           (b"\x00\x00\x00\x18ftypheic", "HEIC"), (PNG + b"0" * files.MAX_IMAGE_BYTES, "too big")):
            with self.assertRaises(files.FileProblem) as refused:
                files.as_block(data)
            self.assertIn(says, str(refused.exception))


class AskingAboutAFile(unittest.TestCase):
    def setUp(self):
        self.model = FakeModel([answer("It's a receipt for $12.")])
        for target, name, value in ((agent, "claude", self.model), (agent, "action_log", ActionLog()),
                                    (agent, "approvals", ApprovalQueue()), (main, "conversation", Conversation())):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.server = TestClient(main.app)

    def send(self, data, name="receipt.pdf", text="What is this?"):
        return self.server.post("/api/ask-file", headers=SIGNED_IN, files={"file": (name, data, "application/octet-stream")},
                                data={"text": text, "timezone": "America/New_York"})

    def test_the_file_goes_with_the_question_and_only_its_name_is_remembered(self):
        reply = self.send(PDF)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["message"], "It's a receipt for $12.")
        sent = self.model.requests[0]["messages"][-1]["content"]
        self.assertEqual([block["type"] for block in sent], ["document", "text"])
        self.assertEqual(sent[1]["text"], "What is this?")
        turn = main.conversation.list()[-1]
        self.assertEqual(turn["asked"], "What is this? (with receipt.pdf)")

    def test_a_wrong_kind_never_reaches_claude(self):
        self.assertEqual(self.send(b"just text", name="fake.pdf").status_code, 400)
        self.assertEqual(self.model.requests, [])

    def test_it_needs_signing_in(self):
        reply = self.server.post("/api/ask-file", files={"file": ("a.pdf", PDF)}, data={"text": "hi"})
        self.assertEqual(reply.status_code, 401)


if __name__ == "__main__":
    unittest.main()
