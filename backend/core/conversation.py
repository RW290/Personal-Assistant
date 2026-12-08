"""The current conversation: my last few requests and its answers. In Postgres when DATABASE_URL is set, else in memory."""
import datetime as dt
import threading
import uuid

from psycopg.types.json import Jsonb

from backend.core import db
from backend.core.config import DATABASE_URL

KEEP_MINUTES = 10
MAX_TURNS = 6


def new_turn(asked: str, answer: str, title: str, waiting: list[str], now: dt.datetime | None) -> dict:
    return {
        "id": uuid.uuid4().hex,
        "time": now or dt.datetime.now(dt.timezone.utc),
        "asked": asked,
        "answer": answer,
        "title": title,
        "waiting": waiting,
    }


def has_gone_quiet(turns: list[dict], now: dt.datetime | None) -> bool:
    now = now or dt.datetime.now(dt.timezone.utc)
    return bool(turns) and now - turns[-1]["time"] > dt.timedelta(minutes=KEEP_MINUTES)


class Conversation:
    def __init__(self):
        self.turns = []
        self.lock = threading.Lock()

    def add(self, asked: str, answer: str, title: str, waiting: list[str], now: dt.datetime | None = None) -> dict:
        turn = new_turn(asked, answer, title, waiting, now)
        with self.lock:
            self.turns = (self.turns + [turn])[-MAX_TURNS:]
        return turn

    def list(self, now: dt.datetime | None = None) -> list[dict]:
        with self.lock:
            if has_gone_quiet(self.turns, now):
                self.turns = []
            return list(self.turns)

    def clear(self) -> None:
        with self.lock:
            self.turns = []


class PostgresConversation:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def add(self, asked: str, answer: str, title: str, waiting: list[str], now: dt.datetime | None = None) -> dict:
        turn = new_turn(asked, answer, title, waiting, now)
        with db.connect(self.url) as connection:
            connection.execute(
                """
                INSERT INTO conversation (id, time, asked, answer, title, waiting)
                VALUES (%(id)s, %(time)s, %(asked)s, %(answer)s, %(title)s, %(waiting)s)
                """,
                {**turn, "waiting": Jsonb(waiting)},
            )
            connection.execute(
                "DELETE FROM conversation WHERE id NOT IN (SELECT id FROM conversation ORDER BY time DESC LIMIT %s)",
                [MAX_TURNS],
            )
        return turn

    def list(self, now: dt.datetime | None = None) -> list[dict]:
        with db.connect(self.url) as connection:
            turns = connection.execute("SELECT * FROM conversation ORDER BY time").fetchall()
            if has_gone_quiet(turns, now):
                connection.execute("DELETE FROM conversation")
                return []
        return turns

    def clear(self) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM conversation")


conversation = PostgresConversation(DATABASE_URL) if DATABASE_URL else Conversation()
