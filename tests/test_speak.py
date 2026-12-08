"""POST /speak, the web app's talk-back: a reply in, audio in my chosen voice out, with a made-up voice in ElevenLabs' place."""
import unittest
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from backend import main
from backend.core.config import ASSISTANT_TOKEN
from backend.services import speech

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}


class Speak(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        self.said = []
        for target, name, value in ((main, "ELEVENLABS_VOICE_ID", "voice-made-up"),
                                    (main, "speak", self.voice)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def voice(self, text):
        self.said.append(text)
        return b"ID3 made-up mp3"

    def test_it_returns_audio_of_the_reply(self):
        response = self.server.post("/speak", json={"text": "  You're free on Friday.  "}, headers=SIGNED_IN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "audio/mpeg")
        self.assertEqual(response.content, b"ID3 made-up mp3")
        self.assertEqual(self.said, ["You're free on Friday."])

    def test_it_needs_a_sign_in(self):
        self.assertEqual(self.server.post("/speak", json={"text": "Hi"}).status_code, 401)
        self.assertEqual(self.said, [])

    def test_empty_text_and_no_voice_are_errors_in_words(self):
        self.assertEqual(self.server.post("/speak", json={"text": " "}, headers=SIGNED_IN).status_code, 400)
        with mock.patch.object(main, "ELEVENLABS_VOICE_ID", ""):
            response = self.server.post("/speak", json={"text": "Hi"}, headers=SIGNED_IN)
        self.assertEqual(response.status_code, 503)
        self.assertIn("ELEVENLABS_VOICE_ID", response.json()["message"] if "message" in response.json() else response.text)
        self.assertEqual(self.said, [])


class TheServiceCall(unittest.TestCase):
    def test_it_asks_for_the_chosen_voice_and_model_and_caps_the_text(self):
        sent = {}

        def post(url, **request):
            sent.update(url=url, **request)
            return httpx.Response(200, content=b"mp3")

        with mock.patch.object(speech, "ELEVENLABS_VOICE_ID", "voice-made-up"), \
                mock.patch.object(speech.httpx, "post", post):
            self.assertEqual(speech.speak("a" * 5000), b"mp3")
        self.assertTrue(sent["url"].endswith("/text-to-speech/voice-made-up"))
        self.assertEqual(sent["json"]["model_id"], speech.ELEVENLABS_TTS_MODEL)
        self.assertEqual(len(sent["json"]["text"]), speech.MAX_SPOKEN_CHARACTERS)

    def test_a_failure_is_a_speech_error(self):
        with mock.patch.object(speech, "ELEVENLABS_VOICE_ID", "voice-made-up"), \
                mock.patch.object(speech.httpx, "post", lambda url, **request: httpx.Response(401, text="bad key")):
            with self.assertRaises(speech.SpeechError):
                speech.speak("Hi")


if __name__ == "__main__":
    unittest.main()
