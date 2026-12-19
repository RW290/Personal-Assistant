"""Saved conversations: each one's requests and answers, the current one sent whole with every request. In Postgres when
DATABASE_URL is set, else in memory."""
from __future__ import annotations

import datetime as dt
import threading
import uuid

from psycopg.types.json import Jsonb

from backend.core import db
from backend.core.config import DATABASE_URL

QUIET_HOURS = 3
KEEP_DAYS = 30
MAX_TURNS = 200
TITLE_CHARACTERS = 60


def utc_now(now: dt.datetime | None) -> dt.datetime:
    return now or dt.datetime.now(dt.timezone.utc)


def new_turn(asked: str, answer: str, title: str, waiting: list[str], now: dt.datetime | None) -> dict:
    return {
        "id": uuid.uuid4().hex,
        "time": utc_now(now),
        "asked": asked,
        "answer": answer,
        "title": title,
        "waiting": waiting,
    }


def titled(asked: str) -> str:
    words = " ".join(asked.split())
    return words if len(words) <= TITLE_CHARACTERS else words[: TITLE_CHARACTERS - 1].rstrip() + "…"


def has_gone_quiet(chat: dict | None, has_turns: bool, now: dt.datetime) -> bool:
    return chat is not None and has_turns and now - chat["updated"] > dt.timedelta(hours=QUIET_HOURS)


def summary(chat: dict, turns: int) -> dict:
    return {"id": chat["id"], "title": chat["title"], "updated": chat["updated"], "turns": turns}


class Conversation:
    def __init__(self):
        self.chats = {}
        self.turns = {}
        self.lock = threading.Lock()

    def tidy(self, now: dt.datetime) -> None:
        for chat_id, chat in list(self.chats.items()):
            if now - chat["updated"] > dt.timedelta(days=KEEP_DAYS):
                del self.chats[chat_id], self.turns[chat_id]

    def latest(self) -> dict | None:
        return max(self.chats.values(), key=lambda chat: chat["updated"], default=None)

    def start(self, now: dt.datetime) -> dict:
        chat = {"id": uuid.uuid4().hex, "title": "", "updated": now}
        self.chats[chat["id"]] = chat
        self.turns[chat["id"]] = []
        return chat

    def add(self, asked: str, answer: str, title: str, waiting: list[str], now: dt.datetime | None = None) -> dict:
        now = utc_now(now)
        turn = new_turn(asked, answer, title, waiting, now)
        with self.lock:
            self.tidy(now)
            chat = self.latest()
            if chat is None or has_gone_quiet(chat, bool(self.turns[chat["id"]]), now):
                chat = self.start(now)
            chat["title"] = chat["title"] or titled(asked)
            chat["updated"] = now
            self.turns[chat["id"]] = (self.turns[chat["id"]] + [turn])[-MAX_TURNS:]
        return turn

    def current(self, now: dt.datetime | None = None) -> dict:
        now = utc_now(now)
        with self.lock:
            self.tidy(now)
            chat = self.latest()
            if chat is None or has_gone_quiet(chat, bool(self.turns[chat["id"]]), now):
                return {"id": None, "turns": []}
            return {"id": chat["id"], "turns": list(self.turns[chat["id"]])}

    def list(self, now: dt.datetime | None = None) -> list[dict]:
        return self.current(now)["turns"]

    def clear(self, now: dt.datetime | None = None) -> None:
        now = utc_now(now)
        with self.lock:
            for chat_id in [chat_id for chat_id, turns in self.turns.items() if not turns]:
                del self.chats[chat_id], self.turns[chat_id]
            self.start(now)

    def saved(self, now: dt.datetime | None = None) -> list[dict]:
        with self.lock:
            self.tidy(utc_now(now))
            chats = sorted(self.chats.values(), key=lambda chat: chat["updated"], reverse=True)
            return [summary(chat, len(self.turns[chat["id"]])) for chat in chats if self.turns[chat["id"]]]

    def open(self, chat_id: str, now: dt.datetime | None = None) -> list[dict]:
        with self.lock:
            if chat_id not in self.chats:
                raise LookupError("That conversation isn't saved any more.")
            self.chats[chat_id]["updated"] = utc_now(now)
            return list(self.turns[chat_id])

    def delete(self, chat_id: str) -> None:
        with self.lock:
            if chat_id not in self.chats:
                raise LookupError("That conversation isn't saved any more.")
            del self.chats[chat_id], self.turns[chat_id]

    def forget_all(self) -> None:
        with self.lock:
            self.chats, self.turns = {}, {}


class PostgresConversation:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def tidy(self, connection, now: dt.datetime) -> None:
        old = now - dt.timedelta(days=KEEP_DAYS)
        connection.execute(
            "DELETE FROM conversation WHERE conversation_id IN (SELECT id FROM conversations WHERE updated < %s)", [old]
        )
        connection.execute("DELETE FROM conversations WHERE updated < %s", [old])

    def latest(self, connection) -> tuple[dict | None, int]:
        chat = connection.execute("SELECT * FROM conversations ORDER BY updated DESC LIMIT 1").fetchone()
        if chat is None:
            return None, 0
        count = connection.execute(
            "SELECT count(*) AS n FROM conversation WHERE conversation_id = %s", [chat["id"]]
        ).fetchone()["n"]
        return chat, count

    def start(self, connection, now: dt.datetime) -> dict:
        chat = {"id": uuid.uuid4().hex, "title": "", "updated": now}
        connection.execute(
            "INSERT INTO conversations (id, title, started, updated) VALUES (%(id)s, %(title)s, %(updated)s, %(updated)s)",
            chat,
        )
        return chat

    def add(self, asked: str, answer: str, title: str, waiting: list[str], now: dt.datetime | None = None) -> dict:
        now = utc_now(now)
        turn = new_turn(asked, answer, title, waiting, now)
        with db.connect(self.url) as connection:
            self.tidy(connection, now)
            chat, count = self.latest(connection)
            if chat is None or has_gone_quiet(chat, count > 0, now):
                chat = self.start(connection, now)
            connection.execute(
                """
                UPDATE conversations SET updated = %(now)s, title = CASE WHEN title = '' THEN %(title)s ELSE title END
                WHERE id = %(id)s
                """,
                {"now": now, "title": titled(asked), "id": chat["id"]},
            )
            connection.execute(
                """
                INSERT INTO conversation (id, conversation_id, time, asked, answer, title, waiting)
                VALUES (%(id)s, %(chat)s, %(time)s, %(asked)s, %(answer)s, %(title)s, %(waiting)s)
                """,
                {**turn, "chat": chat["id"], "waiting": Jsonb(waiting)},
            )
            connection.execute(
                """
                DELETE FROM conversation WHERE conversation_id = %(chat)s AND id NOT IN
                (SELECT id FROM conversation WHERE conversation_id = %(chat)s ORDER BY time DESC LIMIT %(keep)s)
                """,
                {"chat": chat["id"], "keep": MAX_TURNS},
            )
        return turn

    def turns_of(self, connection, chat_id: str) -> list[dict]:
        return connection.execute(
            "SELECT id, time, asked, answer, title, waiting FROM conversation WHERE conversation_id = %s ORDER BY time",
            [chat_id],
        ).fetchall()

    def current(self, now: dt.datetime | None = None) -> dict:
        now = utc_now(now)
        with db.connect(self.url) as connection:
            self.tidy(connection, now)
            chat, count = self.latest(connection)
            if chat is None or has_gone_quiet(chat, count > 0, now):
                return {"id": None, "turns": []}
            return {"id": chat["id"], "turns": self.turns_of(connection, chat["id"])}

    def list(self, now: dt.datetime | None = None) -> list[dict]:
        return self.current(now)["turns"]

    def clear(self, now: dt.datetime | None = None) -> None:
        with db.connect(self.url) as connection:
            connection.execute(
                "DELETE FROM conversations WHERE NOT EXISTS (SELECT 1 FROM conversation WHERE conversation_id = conversations.id)"
            )
            self.start(connection, utc_now(now))

    def saved(self, now: dt.datetime | None = None) -> list[dict]:
        with db.connect(self.url) as connection:
            self.tidy(connection, utc_now(now))
            rows = connection.execute(
                """
                SELECT c.id, c.title, c.updated, count(t.id) AS turns FROM conversations c
                JOIN conversation t ON t.conversation_id = c.id GROUP BY c.id ORDER BY c.updated DESC
                """
            ).fetchall()
        return [summary(row, row["turns"]) for row in rows]

    def open(self, chat_id: str, now: dt.datetime | None = None) -> list[dict]:
        with db.connect(self.url) as connection:
            changed = connection.execute(
                "UPDATE conversations SET updated = %s WHERE id = %s", [utc_now(now), chat_id]
            ).rowcount
            if not changed:
                raise LookupError("That conversation isn't saved any more.")
            return self.turns_of(connection, chat_id)

    def delete(self, chat_id: str) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM conversation WHERE conversation_id = %s", [chat_id])
            if not connection.execute("DELETE FROM conversations WHERE id = %s", [chat_id]).rowcount:
                raise LookupError("That conversation isn't saved any more.")

    def forget_all(self) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM conversation")
            connection.execute("DELETE FROM conversations")


conversation = PostgresConversation(DATABASE_URL) if DATABASE_URL else Conversation()
