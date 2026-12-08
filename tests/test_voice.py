"""POST /voice in both modes, with a made-up transcript in Scribe's place and the fake model in Claude's."""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.core import agent, config
from backend.core.config import ASSISTANT_TOKEN
from tests.fake_model import FakeModel, answer, tool_call

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
RECORDING = {"file": ("recording.m4a", b"made-up audio bytes")}


class Voice(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()

    def swap(self, target, name, value):
        patch = mock.patch.object(target, name, value)
        patch.start()
        self.addCleanup(patch.stop)

    def hear(self, transcript: str, replies: list) -> FakeModel:
        model = FakeModel(replies)
        self.swap(agent, "claude", model)
        self.swap(main, "transcribe", lambda audio, filename: transcript)
        return model

    def test_the_default_mode_is_task(self):
        self.assertEqual(config.VOICE_MODE, "task")
        self.assertEqual(main.VOICE_MODE, "task")

    def test_task_mode_never_reaches_the_agent_loop(self):
        model = self.hear("What's on Friday?", [])
        parsed = []

        def stop_here(transcript, local_tz):
            parsed.append(transcript)
            raise main.TaskParseError("stopped by the test")

        self.swap(main, "parse_task", stop_here)

        response = self.server.post("/voice", files=RECORDING, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 502)
        self.assertEqual(parsed, ["What's on Friday?"])
        self.assertEqual(model.requests, [])

    def test_agent_mode_sends_the_transcript_through_the_loop(self):
        self.swap(main, "VOICE_MODE", "agent")
        call = {"start_date": "2026-03-06", "end_date": "2026-03-06", "reason": "The user asked about Friday."}
        model = self.hear("What's on Friday?", [tool_call("calendar_list_events", call), answer("Nothing on Friday.")])

        response = self.server.post(
            "/voice", files=RECORDING, data={"timezone": "America/Los_Angeles"}, headers=SIGNED_IN
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ok"], True)
        self.assertEqual(body["title"], "✓ Answer")
        self.assertEqual(body["message"], "Nothing on Friday.")
        self.assertEqual(body["transcript"], "What's on Friday?")
        self.assertEqual(body["rounds"], 2)
        self.assertEqual(model.requests[0]["messages"][0], {"role": "user", "content": "What's on Friday?"})
        self.assertIn("America/Los_Angeles", model.requests[0]["system"][1]["text"])

    def test_agent_mode_errors_use_the_shape_the_shortcut_reads(self):
        self.swap(main, "VOICE_MODE", "agent")
        self.hear("What's on Friday?", [answer("")])

        response = self.server.post("/voice", files=RECORDING, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 502)
        body = response.json()
        self.assertEqual(body["title"], "✗ Error 502")
        self.assertIn("message", body)

    def test_agent_mode_keeps_content_out_of_the_server_log(self):
        self.swap(main, "VOICE_MODE", "agent")
        self.hear("A private question", [answer("A private answer.")])

        with self.assertLogs("assistant", level="INFO") as logs:
            self.server.post("/voice", files=RECORDING, headers=SIGNED_IN)

        written = "\n".join(logs.output)
        self.assertIn("voice:", written)
        self.assertNotIn("private", written)

    def test_voice_still_needs_the_token(self):
        self.swap(main, "VOICE_MODE", "agent")
        model = self.hear("What's on Friday?", [])
        self.assertEqual(self.server.post("/voice", files=RECORDING).status_code, 401)
        self.assertEqual(model.requests, [])


if __name__ == "__main__":
    unittest.main()
