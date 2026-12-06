"""The one-time sign-in script, with a fake browser and a fake Google. Only this machine's own loopback is used."""
import contextlib
import importlib.util
import io
import os
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

import httpx

import google_auth
from tests.fake_google import FakeGoogle

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "google_signin.py"
CLIENT = {"GOOGLE_CLIENT_ID": "made-up-client-id", "GOOGLE_CLIENT_SECRET": "made-up-client-secret"}


def load_script():
    spec = importlib.util.spec_from_file_location("google_signin", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TheSignInLink(unittest.TestCase):
    def test_it_asks_for_read_only_calendar_events_and_nothing_else(self):
        link = urlparse(google_auth.signin_url("made-up-client-id", "http://127.0.0.1:8123", "a-state", "a-verifier"))
        asked = {name: values[0] for name, values in parse_qs(link.query).items()}

        self.assertEqual(link.netloc, "accounts.google.com")
        self.assertEqual(asked["scope"], "https://www.googleapis.com/auth/calendar.events.readonly")
        self.assertEqual(asked["access_type"], "offline")
        self.assertEqual(asked["response_type"], "code")
        self.assertEqual(asked["redirect_uri"], "http://127.0.0.1:8123")
        self.assertEqual(asked["state"], "a-state")
        self.assertEqual(asked["code_challenge_method"], "S256")
        self.assertNotIn("a-verifier", link.query)


class TheScript(unittest.TestCase):
    def run_script(self, google: FakeGoogle, browser) -> str:
        script = load_script()
        script.CatchTheReply.reply = {}
        printed = io.StringIO()
        with (
            mock.patch.dict(os.environ, CLIENT),
            mock.patch.object(script, "load_dotenv"),
            mock.patch.object(google_auth, "http", google.client),
            mock.patch.object(script.webbrowser, "open", browser),
            contextlib.redirect_stdout(printed),
        ):
            script.main()
        return printed.getvalue()

    def browser_that_signs_in(self, **extra):
        def open_link(link: str) -> bool:
            asked = {name: values[0] for name, values in parse_qs(urlparse(link).query).items()}
            reply = {"code": "made-up-code", "state": asked["state"], **extra}

            def come_back():
                with httpx.Client(trust_env=False) as loopback:
                    loopback.get(asked["redirect_uri"], params=reply)

            threading.Thread(target=come_back, daemon=True).start()
            return True

        return open_link

    def test_it_prints_the_refresh_token_once_and_writes_no_file(self):
        google = FakeGoogle(
            token_reply=httpx.Response(200, json={"access_token": "made-up-access", "refresh_token": "made-up-refresh"})
        )
        files_before = sorted(path.name for path in SCRIPT.parent.parent.iterdir())

        printed = self.run_script(google, self.browser_that_signs_in())

        self.assertEqual(printed.count("made-up-refresh"), 1)
        self.assertIn("GOOGLE_REFRESH_TOKEN=made-up-refresh", printed)
        self.assertNotIn("made-up-access", printed)
        self.assertNotIn("made-up-client-secret", printed)
        self.assertNotIn("made-up-code", printed)
        self.assertEqual(sorted(path.name for path in SCRIPT.parent.parent.iterdir()), files_before)

        (exchange,) = google.requests
        sent = {name: values[0] for name, values in parse_qs(exchange.content.decode()).items()}
        self.assertEqual(sent["grant_type"], "authorization_code")
        self.assertEqual(sent["code"], "made-up-code")
        self.assertEqual(sent["client_secret"], "made-up-client-secret")
        self.assertTrue(sent["redirect_uri"].startswith("http://127.0.0.1:"))
        self.assertGreaterEqual(len(sent["code_verifier"]), 43)

    def test_a_reply_from_another_sign_in_is_refused(self):
        google = FakeGoogle()
        with self.assertRaises(SystemExit) as stopped:
            self.run_script(google, self.browser_that_signs_in(state="someone-elses-state"))
        self.assertIn("didn't belong", str(stopped.exception))
        self.assertEqual(google.requests, [])

    def test_no_refresh_token_from_google_is_an_error_not_a_blank_line(self):
        google = FakeGoogle(token_reply=httpx.Response(400, json={"error": "invalid_grant"}))
        with self.assertRaises(SystemExit) as stopped:
            self.run_script(google, self.browser_that_signs_in())
        self.assertIn("invalid_grant", str(stopped.exception))

    def test_it_stops_without_the_client_id_and_secret(self):
        script = load_script()
        with mock.patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""}):
            with mock.patch.object(script, "load_dotenv"), self.assertRaises(SystemExit):
                script.main()


if __name__ == "__main__":
    unittest.main()
