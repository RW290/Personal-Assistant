"""Notifications to the web app: the phones that said yes, and sending them an answer. In Postgres when DATABASE_URL is set, else in memory."""
import datetime as dt
import logging
import threading
from urllib.parse import urlsplit

from backend.core import db
from backend.core.config import DATABASE_URL, VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY, VAPID_SUBJECT
from backend.services import web_push

MAX_BODY_CHARACTERS = 240
MAX_SUBSCRIPTIONS = 10
PUSH_SERVICES = ("web.push.apple.com", "fcm.googleapis.com", "updates.push.services.mozilla.com")

log = logging.getLogger("assistant")


def is_push_service(endpoint: str) -> bool:
    """Only the browsers' own push services, so the server never posts to an address someone else picked."""
    parts = urlsplit(endpoint)
    host = parts.hostname or ""
    return parts.scheme == "https" and (host in PUSH_SERVICES or host.endswith(".notify.windows.com"))


def short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_BODY_CHARACTERS else text[: MAX_BODY_CHARACTERS - 1].rstrip() + "…"


class Subscriptions:
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def add(self, endpoint: str, p256dh: str, auth: str) -> None:
        with self.lock:
            self.items[endpoint] = {"endpoint": endpoint, "p256dh": p256dh, "auth": auth,
                                    "time": dt.datetime.now(dt.timezone.utc)}
            newest = sorted(self.items.values(), key=lambda item: item["time"])[-MAX_SUBSCRIPTIONS:]
            self.items = {item["endpoint"]: item for item in newest}

    def remove(self, endpoint: str) -> None:
        with self.lock:
            self.items.pop(endpoint, None)

    def list(self) -> list[dict]:
        with self.lock:
            return [dict(item) for item in self.items.values()]


class PostgresSubscriptions:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def add(self, endpoint: str, p256dh: str, auth: str) -> None:
        with db.connect(self.url) as connection:
            connection.execute(
                "INSERT INTO push_subscriptions (endpoint, p256dh, auth, time) VALUES (%s, %s, %s, now()) "
                "ON CONFLICT (endpoint) DO UPDATE SET p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth, time = now()",
                [endpoint, p256dh, auth],
            )
            connection.execute(
                "DELETE FROM push_subscriptions WHERE endpoint NOT IN "
                "(SELECT endpoint FROM push_subscriptions ORDER BY time DESC LIMIT %s)",
                [MAX_SUBSCRIPTIONS],
            )

    def remove(self, endpoint: str) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM push_subscriptions WHERE endpoint = %s", [endpoint])

    def list(self) -> list[dict]:
        with db.connect(self.url) as connection:
            return connection.execute("SELECT * FROM push_subscriptions").fetchall()


subscriptions = PostgresSubscriptions(DATABASE_URL) if DATABASE_URL else Subscriptions()


def is_set_up() -> bool:
    return bool(VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY)


def notify(title: str, body: str, url: str, sender=web_push.send) -> bool:
    """Sends to every phone that said yes. True when at least one took it."""
    if not is_set_up():
        return False
    message = {"title": title, "body": short(body), "url": url}
    delivered = 0
    for subscription in subscriptions.list():
        try:
            sender(subscription, message, VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY, VAPID_SUBJECT)
            delivered += 1
        except web_push.PushGone:
            subscriptions.remove(subscription["endpoint"])
        except web_push.PushError as e:
            log.warning("push: %s", e)
    log.info("push: sent to %d phones", delivered)  # the count only
    return delivered > 0
