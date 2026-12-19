"""Web Push: sends a notification to the web app on my iPhone, encrypted so only the phone can read it (RFC 8291, 8292)."""
import base64
import json
import os
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

RECORD_SIZE = 4096
MAX_PAYLOAD_BYTES = 3000
KEEP_SECONDS = 24 * 60 * 60
TIMEOUT_SECONDS = 10


class PushError(Exception):
    pass


class PushGone(PushError):
    """The phone dropped this subscription (the app was removed or notifications turned off)."""


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def raw_public(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def new_keys() -> tuple[str, str]:
    """A new VAPID key pair as (public, private), both base64url."""
    key = ec.generate_private_key(ec.SECP256R1())
    return b64(raw_public(key)), b64(key.private_numbers().private_value.to_bytes(32, "big"))


def private_key(text: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(unb64(text), "big"), ec.SECP256R1())


def vapid_header(endpoint: str, private: str, public: str, subject: str, now: float | None = None) -> str:
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(now or time.time()) + 12 * 60 * 60, "sub": subject}
    signed = f"{b64(json.dumps({'typ': 'JWT', 'alg': 'ES256'}).encode())}.{b64(json.dumps(claims).encode())}"
    r, s = decode_dss_signature(private_key(private).sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={signed}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={public}"


def _hkdf(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt(payload: bytes, p256dh: str, auth: str,
            sender: ec.EllipticCurvePrivateKey | None = None, salt: bytes | None = None) -> bytes:
    phone_public = unb64(p256dh)
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    sender_public = raw_public(sender)
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), phone_public))
    secret = _hkdf(shared, unb64(auth), b"WebPush: info\x00" + phone_public + sender_public, 32)
    key = _hkdf(secret, salt, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(secret, salt, b"Content-Encoding: nonce\x00", 12)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sender_public)]) + sender_public
    return header + AESGCM(key).encrypt(nonce, payload + b"\x02", None)


def send(subscription: dict, message: dict, private: str, public: str, subject: str) -> None:
    payload = json.dumps(message).encode()
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise PushError("The notification is too long to send.")
    try:
        response = httpx.post(
            subscription["endpoint"],
            content=encrypt(payload, subscription["p256dh"], subscription["auth"]),
            headers={
                "Authorization": vapid_header(subscription["endpoint"], private, public, subject),
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "TTL": str(KEEP_SECONDS),
                "Urgency": "high",
            },
            timeout=TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as e:
        raise PushError(f"Couldn't reach the push service ({type(e).__name__}).")
    if response.status_code in (404, 410):
        raise PushGone("This phone no longer takes notifications.")
    if response.status_code >= 300:
        raise PushError(f"The push service said {response.status_code}.")
