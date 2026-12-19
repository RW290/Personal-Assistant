"""POST /transcribe, the web app's Speak button: a recording in, its words out, with a made-up transcript in Scribe's place."""
import unittest
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from backend import main
from backend.core import agent
from backend.services import speech
from backend.core.config import ASSISTANT_TOKEN
from tests.fake_model import FakeModel

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
RECORDING = {"file": ("recording.webm", b"made-up audio bytes")}


class Transcribe(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()
        self.sent = []

    def swap(self, target, name, value):
        patch = mock.patch.object(target, name, value)
        patch.start()
        self.addCleanup(patch.stop)

    def hear(self, transcript):
        def scribe(audio, filename):
            self.sent.append((audio, filename))
            if isinstance(transcript, Exception):
                raise transcript
            return transcript

        self.swap(main, "transcribe", scribe)

    def test_it_returns_the_words_and_nothing_else_happens(self):
        self.hear("What's on Friday?")
        model = FakeModel([])
        self.swap(agent, "claude", model)

        response = self.server.post("/transcribe", files=RECORDING, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, "text": "What's on Friday?"})
        self.assertEqual(self.sent, [(b"made-up audio bytes", "recording.webm")])
        self.assertEqual(model.requests, [])
        self.assertEqual(main.conversation.list(), [])

    def test_it_needs_a_sign_in(self):
        self.hear("What's on Friday?")

        response = self.server.post("/transcribe", files=RECORDING)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.sent, [])

    def test_silence_is_an_error_in_words(self):
        self.hear("")

        response = self.server.post("/transcribe", files=RECORDING, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "I didn't hear anything.")

    def test_a_recording_that_is_too_long_is_turned_down_before_scribe(self):
        self.hear("What's on Friday?")
        self.swap(main, "MAX_AUDIO_BYTES", 10)

        response = self.server.post("/transcribe", files=RECORDING, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.sent, [])

    def test_when_scribe_fails_the_answer_says_so_without_its_reply(self):
        self.hear(main.TranscriptionError("Scribe returned 500: made-up details"))

        response = self.server.post("/transcribe", files=RECORDING, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["detail"], "Couldn't transcribe the recording.")

    def test_a_dropped_connection_to_scribe_is_a_502_not_a_crash(self):
        def drop(*args, **kwargs):
            raise httpx.ConnectError("made-up drop")

        with mock.patch.object(speech.httpx, "post", drop), self.assertRaises(speech.TranscriptionError) as error:
            speech.transcribe(b"made-up audio", "recording.m4a")
        self.assertEqual(str(error.exception), "Couldn't reach Scribe: ConnectError")

    def test_a_dropped_connection_to_text_to_speech_is_a_speech_error(self):
        def drop(*args, **kwargs):
            raise httpx.ReadTimeout("made-up timeout")

        with mock.patch.object(speech, "ELEVENLABS_VOICE_ID", "made-up-voice"), \
                mock.patch.object(speech.httpx, "post", drop), self.assertRaises(speech.SpeechError):
            speech.speak("Hello.")

    def test_the_server_log_gets_sizes_only(self):
        self.hear("What's on Friday?")

        with self.assertLogs("assistant", "INFO") as logged:
            self.server.post("/transcribe", files=RECORDING, headers=SIGNED_IN)

        self.assertEqual(logged.output, ["INFO:assistant:transcribe: 19 bytes of audio, 17 characters"])


if __name__ == "__main__":
    unittest.main()
