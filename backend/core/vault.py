"""Sensitive memory: notes about people, encrypted so that only my Face ID passkey (or my recovery key) can read them.

How it works: a key pair is made once. The public half (the lock-only key) is stored and seals every new note,
so saving never needs me. The private half is stored only wrapped twice: once by a secret my passkey produces
(WebAuthn PRF) and once by a recovery key shown to me one time. Unlocking unwraps it into this server's memory
for a set time, then it is dropped. A copy of the database plus every secret shows only scrambled notes."""
import base64
import datetime as dt
import os
import secrets
import threading

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from backend.core import db
from backend.core.config import DATABASE_URL

DEFAULT_MINUTES = 60
MINUTES_ALLOWED = (15, 60, 240, 1440)
RAW = serialization.Encoding.Raw


class VaultError(Exception):
    pass


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as error:
        raise VaultError("That isn't valid base64.") from error


def derive(secret: bytes, purpose: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"personal-assistant " + purpose).derive(secret)


def wrap(key: bytes, secret: bytes, purpose: bytes) -> str:
    nonce = os.urandom(12)
    return b64(nonce + AESGCM(derive(secret, purpose)).encrypt(nonce, key, purpose))


def unwrap(wrapped: str, secret: bytes, purpose: bytes) -> bytes:
    data = unb64(wrapped)
    try:
        return AESGCM(derive(secret, purpose)).decrypt(data[:12], data[12:], purpose)
    except InvalidTag as error:
        raise VaultError("That didn't unlock it.") from error


def seal(public_key: bytes, text: str) -> str:
    """Anyone with the public key can seal; only the private key opens it."""
    ephemeral = X25519PrivateKey.generate()
    shared = ephemeral.exchange(X25519PublicKey.from_public_bytes(public_key))
    nonce = os.urandom(12)
    sender = ephemeral.public_key().public_bytes(RAW, serialization.PublicFormat.Raw)
    return b64(sender + nonce + AESGCM(derive(shared, b"note")).encrypt(nonce, text.encode(), sender))


def open_sealed(private_key: bytes, sealed: str) -> str:
    data = unb64(sealed)
    sender, nonce, body = data[:32], data[32:44], data[44:]
    shared = X25519PrivateKey.from_private_bytes(private_key).exchange(X25519PublicKey.from_public_bytes(sender))
    try:
        return AESGCM(derive(shared, b"note")).decrypt(nonce, body, sender).decode()
    except InvalidTag as error:
        raise VaultError("That note can't be opened with this key.") from error


def recovery_text(key: bytes) -> str:
    text = base64.b32encode(key).decode().rstrip("=")
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def recovery_bytes(text: str) -> bytes:
    letters = "".join(ch for ch in text.upper() if ch.isalnum())
    try:
        key = base64.b32decode(letters + "=" * (-len(letters) % 8))
    except ValueError as error:
        raise VaultError("That isn't a recovery key.") from error
    if len(key) != 32:
        raise VaultError("That isn't a recovery key.")
    return key


def new_setup(prf_secret: bytes, credential_id: str, salt: str) -> tuple[dict, str]:
    if len(prf_secret) < 32:
        raise VaultError("The passkey didn't give a secret. Face ID unlock needs iOS 18.4 or later.")
    private = X25519PrivateKey.generate()
    private_bytes = private.private_bytes(RAW, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    recovery = os.urandom(32)
    setup = {
        "public_key": b64(private.public_key().public_bytes(RAW, serialization.PublicFormat.Raw)),
        "by_passkey": wrap(private_bytes, prf_secret, b"passkey"),
        "by_recovery": wrap(private_bytes, recovery, b"recovery"),
        "credential_id": credential_id,
        "salt": salt,
        "minutes": DEFAULT_MINUTES,
    }
    return setup, recovery_text(recovery)


class MemorySetupStore:
    def __init__(self):
        self.setup = None

    def get(self) -> dict | None:
        return self.setup

    def save(self, setup: dict) -> None:
        self.setup = dict(setup)

    def set_minutes(self, minutes: int) -> None:
        self.setup["minutes"] = minutes

    def clear(self) -> None:
        self.setup = None


class PostgresSetupStore:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def get(self) -> dict | None:
        with db.connect(self.url) as connection:
            return connection.execute("SELECT * FROM vault WHERE id = 1").fetchone()

    def save(self, setup: dict) -> None:
        with db.connect(self.url) as connection:
            connection.execute(
                "INSERT INTO vault (id, public_key, by_passkey, by_recovery, credential_id, salt, minutes) "
                "VALUES (1, %(public_key)s, %(by_passkey)s, %(by_recovery)s, %(credential_id)s, %(salt)s, %(minutes)s)",
                setup,
            )

    def set_minutes(self, minutes: int) -> None:
        with db.connect(self.url) as connection:
            connection.execute("UPDATE vault SET minutes = %s WHERE id = 1", [minutes])

    def clear(self) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM vault")


class Vault:
    def __init__(self, store):
        self.store = store
        self.key = None
        self.until = None
        self.lock_ = threading.Lock()

    def now(self) -> dt.datetime:
        return dt.datetime.now(dt.timezone.utc)

    def status(self) -> dict:
        setup = self.store.get()
        until = self.unlocked_until()
        return {
            "set_up": setup is not None,
            "unlocked": until is not None,
            "unlocked_until": until.isoformat() if until else None,
            "credential_id": setup["credential_id"] if setup else None,
            "salt": setup["salt"] if setup else None,
            "minutes": setup["minutes"] if setup else DEFAULT_MINUTES,
        }

    def set_up(self, prf_secret: bytes, credential_id: str, salt: str) -> str:
        if self.store.get() is not None:
            raise VaultError("The lock is already set up.")
        setup, recovery = new_setup(prf_secret, credential_id, salt)
        self.store.save(setup)
        self.open_with(unwrap(setup["by_passkey"], prf_secret, b"passkey"), setup["minutes"])
        return recovery

    def unlock(self, prf_secret: bytes | None = None, recovery: str | None = None) -> dt.datetime:
        setup = self.store.get()
        if setup is None:
            raise VaultError("The lock isn't set up yet.")
        if prf_secret is not None:
            key = unwrap(setup["by_passkey"], prf_secret, b"passkey")
        else:
            key = unwrap(setup["by_recovery"], recovery_bytes(recovery or ""), b"recovery")
        return self.open_with(key, setup["minutes"])

    def open_with(self, key: bytes, minutes: int) -> dt.datetime:
        with self.lock_:
            self.key, self.until = key, self.now() + dt.timedelta(minutes=minutes)
            return self.until

    def lock(self) -> None:
        with self.lock_:
            self.key, self.until = None, None

    def unlocked_until(self) -> dt.datetime | None:
        with self.lock_:
            if self.until is not None and self.now() >= self.until:
                self.key, self.until = None, None
            return self.until

    def set_minutes(self, minutes: int) -> None:
        if minutes not in MINUTES_ALLOWED:
            raise VaultError(f"Pick one of {', '.join(map(str, MINUTES_ALLOWED))} minutes.")
        if self.store.get() is None:
            raise VaultError("The lock isn't set up yet.")
        self.store.set_minutes(minutes)

    def can_seal(self) -> bool:
        return self.store.get() is not None

    def seal(self, text: str) -> str:
        setup = self.store.get()
        if setup is None:
            raise VaultError("The lock isn't set up yet.")
        return seal(unb64(setup["public_key"]), text)

    def read(self, sealed: str) -> str | None:
        if self.unlocked_until() is None:
            return None
        with self.lock_:
            key = self.key
        return open_sealed(key, sealed) if key else None


vault = Vault(PostgresSetupStore(DATABASE_URL) if DATABASE_URL else MemorySetupStore())


def new_salt() -> str:
    return b64(secrets.token_bytes(32))
