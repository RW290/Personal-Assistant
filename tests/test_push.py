"""Notifications to the web app: the encryption, the signature, the saved phones, and an Action button answer pushed to them."""
import json
import unittest
from unittest import mock

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent, push
from backend.core.config import ASSISTANT_TOKEN
from backend.services import web_push
from backend.services.web_push import b64, raw_public, unb64
from tests.fake_model import FakeModel, answer

SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
APPLE = "https://web.push.apple.com/made-up-subscription"


def hkdf(secret, salt, info, length):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def phone_reads(body: bytes, phone: ec.EllipticCurvePrivateKey, auth: bytes) -> bytes:
    salt, sender_public = body[:16], body[21:86]
    shared = phone.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender_public))
    secret = hkdf(shared, auth, b"WebPush: info\x00" + raw_public(phone) + sender_public, 32)
    key = hkdf(secret, salt, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = hkdf(secret, salt, b"Content-Encoding: nonce\x00", 12)
    return AESGCM(key).decrypt(nonce, body[86:], None)


def a_phone() -> tuple[ec.EllipticCurvePrivateKey, bytes, dict]:
    phone, auth = ec.generate_private_key(ec.SECP256R1()), b"made-up-auth-16b"
    return phone, auth, {"endpoint": APPLE, "p256dh": b64(raw_public(phone)), "auth": b64(auth)}


class Encryption(unittest.TestCase):
    def test_only_the_phone_can_read_it(self):
        phone, auth, subscription = a_phone()
        body = web_push.encrypt(b'{"title": "Hi"}', subscription["p256dh"], subscription["auth"])

        self.assertEqual(int.from_bytes(body[16:20], "big"), web_push.RECORD_SIZE)
        self.assertEqual(body[20], 65)
        self.assertEqual(phone_reads(body, phone, auth), b'{"title": "Hi"}\x02')
        with self.assertRaises(Exception):
            phone_reads(body, ec.generate_private_key(ec.SECP256R1()), auth)

    def test_the_signature_names_the_push_service_and_checks_out_with_the_public_key(self):
        public, private = web_push.new_keys()
        header = web_push.vapid_header(APPLE, private, public, "mailto:made-up@example.com", now=1_000_000)

        token, key = header.removeprefix("vapid t=").split(", k=")
        self.assertEqual(key, public)
        head, claims, signature = token.split(".")
        self.assertEqual(json.loads(unb64(claims)),
                         {"aud": "https://web.push.apple.com", "exp": 1_000_000 + 12 * 3600, "sub": "mailto:made-up@example.com"})
        raw = unb64(signature)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(public)).verify(
            encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
            f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()),
        )


class Sending(unittest.TestCase):
    def setUp(self):
        self.public, self.private = web_push.new_keys()
        self.phone, self.auth, self.subscription = a_phone()

    def send_with(self, response):
        sent = {}

        def post(url, **request):
            sent.update(url=url, **request)
            if isinstance(response, Exception):
                raise response
            return response

        with mock.patch.object(web_push.httpx, "post", post):
            web_push.send(self.subscription, {"title": "Hi"}, self.private, self.public, "mailto:made-up@example.com")
        return sent

    def test_it_posts_the_encrypted_message_with_the_headers_push_services_need(self):
        sent = self.send_with(httpx.Response(201))

        self.assertEqual(sent["url"], APPLE)
        self.assertEqual(sent["headers"]["Content-Encoding"], "aes128gcm")
        self.assertTrue(sent["headers"]["Authorization"].startswith("vapid t="))
        self.assertEqual(sent["headers"]["TTL"], str(web_push.KEEP_SECONDS))
        self.assertEqual(phone_reads(sent["content"], self.phone, self.auth), b'{"title": "Hi"}\x02')

    def test_a_dropped_subscription_and_other_failures_are_told_apart(self):
        with self.assertRaises(web_push.PushGone):
            self.send_with(httpx.Response(410))
        with self.assertRaises(web_push.PushError) as caught:
            self.send_with(httpx.Response(500))
        self.assertNotIsInstance(caught.exception, web_push.PushGone)
        with self.assertRaises(web_push.PushError):
            self.send_with(httpx.ConnectError("made-up"))


class Notify(unittest.TestCase):
    def setUp(self):
        self.sent = []
        public, private = web_push.new_keys()
        for name, value in (("subscriptions", push.Subscriptions()), ("VAPID_PUBLIC_KEY", public),
                            ("VAPID_PRIVATE_KEY", private)):
            patch = mock.patch.object(push, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def sender(self, subscription, message, *keys):
        if subscription["endpoint"].endswith("gone"):
            raise web_push.PushGone("gone")
        self.sent.append((subscription["endpoint"], message))

    def test_it_sends_to_every_phone_and_forgets_the_ones_that_are_gone(self):
        push.subscriptions.add(APPLE, "p", "a")
        push.subscriptions.add(APPLE + "-gone", "p", "a")

        self.assertTrue(push.notify("✓ Answer", "word " * 100, "/app/?screen=ask", sender=self.sender))

        [(endpoint, message)] = self.sent
        self.assertEqual(endpoint, APPLE)
        self.assertEqual(message["url"], "/app/?screen=ask")
        self.assertLessEqual(len(message["body"]), push.MAX_BODY_CHARACTERS)
        self.assertEqual([item["endpoint"] for item in push.subscriptions.list()], [APPLE])

    def test_nothing_is_sent_without_keys_or_phones(self):
        self.assertFalse(push.notify("t", "b", "/app/", sender=self.sender))
        push.subscriptions.add(APPLE, "p", "a")
        with mock.patch.object(push, "VAPID_PRIVATE_KEY", ""):
            self.assertFalse(push.notify("t", "b", "/app/", sender=self.sender))
        self.assertEqual(self.sent, [])

    def test_only_browsers_push_services_are_accepted(self):
        self.assertTrue(push.is_push_service(APPLE))
        self.assertTrue(push.is_push_service("https://fcm.googleapis.com/fcm/send/x"))
        self.assertFalse(push.is_push_service("http://web.push.apple.com/x"))
        self.assertFalse(push.is_push_service("https://web.push.apple.com.example.com/x"))
        self.assertFalse(push.is_push_service("https://localhost/x"))


class Routes(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()
        self.notified = []
        public, private = web_push.new_keys()
        for name, value in (("subscriptions", push.Subscriptions()), ("VAPID_PUBLIC_KEY", public),
                            ("VAPID_PRIVATE_KEY", private)):
            patch = mock.patch.object(push, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def catch_notifications(self):
        patch = mock.patch.object(push, "notify", lambda *sent: self.notified.append(sent) or True)
        patch.start()
        self.addCleanup(patch.stop)

    def use_model(self, replies):
        patch = mock.patch.object(agent, "claude", FakeModel(replies))
        patch.start()
        self.addCleanup(patch.stop)

    def test_turning_on_saves_the_phone_and_needs_a_sign_in(self):
        self.catch_notifications()
        subscription = {"endpoint": APPLE, "expirationTime": None, "keys": {"p256dh": "p", "auth": "a"}}

        self.assertEqual(self.server.post("/api/push/subscribe", json=subscription).status_code, 401)
        self.assertEqual(self.server.get("/api/push/key", headers=SIGNED_IN).json()["key"], push.VAPID_PUBLIC_KEY)
        response = self.server.post("/api/push/subscribe", json=subscription, headers=SIGNED_IN)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["endpoint"] for item in push.subscriptions.list()], [APPLE])
        self.assertEqual(self.server.post("/api/push/unsubscribe", json={"endpoint": APPLE}, headers=SIGNED_IN).json(),
                         {"on": False})
        self.assertEqual(push.subscriptions.list(), [])

    def test_an_address_that_isnt_a_push_service_is_refused(self):
        response = self.server.post("/api/push/subscribe", headers=SIGNED_IN,
                                    json={"endpoint": "https://example.com/hook", "keys": {"p256dh": "p", "auth": "a"}})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(push.subscriptions.list(), [])

    def test_without_keys_the_app_is_told_notifications_arent_set_up(self):
        with mock.patch.object(push, "VAPID_PUBLIC_KEY", ""):
            self.assertIsNone(self.server.get("/api/push/key", headers=SIGNED_IN).json()["key"])
            response = self.server.post("/api/push/subscribe", headers=SIGNED_IN,
                                        json={"endpoint": APPLE, "keys": {"p256dh": "p", "auth": "a"}})
        self.assertEqual(response.status_code, 503)

    def test_an_action_button_answer_is_pushed_and_opens_the_chat(self):
        self.catch_notifications()
        self.use_model([answer("You're free on Friday.")])

        body = self.server.post("/ask", json={"text": "Am I free Friday?"}, headers=SIGNED_IN).json()

        self.assertTrue(body["pushed"])
        self.assertEqual(self.notified, [("✓ Answer", "You're free on Friday.", "/app/?screen=ask")])

    def test_an_answer_waiting_for_a_tap_opens_the_approvals(self):
        self.catch_notifications()
        request = mock.Mock(headers={"x-assistant-token": ASSISTANT_TOKEN})
        body = main.pushed(request, {"title": "\u2713 Waiting for your tap", "message": "Add lunch?", "waiting": ["a1"]})
        self.assertTrue(body["pushed"])
        self.assertEqual(self.notified[0][2], "/app/?screen=approvals")

    def test_whats_new_is_pushed_too(self):
        self.catch_notifications()
        body = self.server.post("/ask", json={"text": "What's new?"}, headers=SIGNED_IN).json()
        self.assertTrue(body["pushed"])
        self.assertEqual(self.notified[0][2], "/app/?screen=ask")

    def test_the_web_app_gets_no_push_for_what_it_already_shows(self):
        self.catch_notifications()
        self.use_model([answer("You're free on Friday.")])
        self.server.cookies.set(webapp.SESSION_COOKIE, webapp.new_session())

        body = self.server.post("/ask", json={"text": "Am I free Friday?"}).json()

        self.assertNotIn("pushed", body)
        self.assertEqual(self.notified, [])

    def test_with_no_phone_signed_up_the_shortcut_is_told_to_show_its_own_alert(self):
        self.use_model([answer("You're free on Friday.")])
        body = self.server.post("/ask", json={"text": "Am I free Friday?"}, headers=SIGNED_IN).json()
        self.assertFalse(body["pushed"])


if __name__ == "__main__":
    unittest.main()
