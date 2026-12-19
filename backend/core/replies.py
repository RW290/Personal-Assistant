"""The replies queue: what the assistant has to tell me that I haven't heard yet. In Postgres when DATABASE_URL is set, else in memory."""
import datetime as dt
import re
import threading
import uuid

from backend.core import db
from backend.core.config import DATABASE_URL

KEEP_DAYS = 7
MAX_READ_OUT = 5
WHATS_NEW = re.compile(r"(what'?s|what is|anything) new( for me)?|any (news|updates)|catch me up", re.IGNORECASE)


def is_whats_new(text: str) -> bool:
    """A fixed command that skips the model and reads the queue."""
    return bool(WHATS_NEW.fullmatch(re.sub(r"[^\w' ]", "", text).strip()))


def new_reply(title: str, message: str, now: dt.datetime | None) -> dict:
    return {"id": uuid.uuid4().hex, "time": now or dt.datetime.now(dt.timezone.utc), "title": title,
            "message": message, "heard": False}


def read_out(unheard: list[dict]) -> str:
    if not unheard:
        return "Nothing new."
    shown = unheard[:MAX_READ_OUT]
    lines = " ".join(f"{reply['title']}: {reply['message']}" for reply in shown)
    more = len(unheard) - len(shown)
    return lines + (f" And {more} more in the app." if more else "")


class Replies:
    def __init__(self):
        self.items = []
        self.lock = threading.Lock()

    def add(self, title: str, message: str, now: dt.datetime | None = None) -> dict:
        reply = new_reply(title, message, now)
        with self.lock:
            self.items = self.still_kept(reply["time"]) + [reply]
        return reply

    def still_kept(self, now: dt.datetime) -> list[dict]:
        return [item for item in self.items if item["time"] > now - dt.timedelta(days=KEEP_DAYS)]

    def list(self, now: dt.datetime | None = None) -> list[dict]:
        with self.lock:
            self.items = self.still_kept(now or dt.datetime.now(dt.timezone.utc))
            return sorted(self.items, key=lambda item: item["time"], reverse=True)

    def take_unheard(self, now: dt.datetime | None = None) -> "list[dict]":
        """Returns what I haven't heard, oldest first, and marks it heard."""
        with self.lock:
            self.items = self.still_kept(now or dt.datetime.now(dt.timezone.utc))
            unheard = [item for item in self.items if not item["heard"]]
            for item in unheard:
                item["heard"] = True
        return sorted([dict(item) for item in unheard], key=lambda item: item["time"])


class PostgresReplies:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def add(self, title: str, message: str, now: dt.datetime | None = None) -> dict:
        reply = new_reply(title, message, now)
        with db.connect(self.url) as connection:
            connection.execute(
                "INSERT INTO replies (id, time, title, message, heard) "
                "VALUES (%(id)s, %(time)s, %(title)s, %(message)s, %(heard)s)",
                reply,
            )
        return reply

    def forget_old(self, connection, now: dt.datetime | None) -> None:
        cutoff = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=KEEP_DAYS)
        connection.execute("DELETE FROM replies WHERE time <= %s", [cutoff])

    def list(self, now: dt.datetime | None = None) -> list[dict]:
        with db.connect(self.url) as connection:
            self.forget_old(connection, now)
            return connection.execute("SELECT * FROM replies ORDER BY time DESC").fetchall()

    def take_unheard(self, now: dt.datetime | None = None) -> "list[dict]":
        with db.connect(self.url) as connection:
            self.forget_old(connection, now)
            # One statement, so two requests at once can't both read the same reply out.
            rows = connection.execute("UPDATE replies SET heard = true WHERE NOT heard RETURNING *").fetchall()
        return sorted(rows, key=lambda row: row["time"])


replies = PostgresReplies(DATABASE_URL) if DATABASE_URL else Replies()
