"""My decision log: what I faced, what I chose and why, kept only encrypted. It is how the assistant learns how I
actually act, not just what I wrote down as my values: values_consult reads the latest decisions with my values, so
its advice and its proposals lean on what I really did before.

Only I add an entry: on the Memory screen, or by tapping one the assistant proposed after I told it what I decided.
In Postgres when DATABASE_URL is set, else in memory."""
from __future__ import annotations

import datetime as dt
import secrets
import threading

from psycopg.types.json import Jsonb

from backend.core import db
from backend.core.config import DATABASE_URL

MAX_DECISIONS = 500
MAX_TEXT = 600
SHOWN = 15  # the most recent decisions values_consult reads


def entry(situation: str, chose: str, why: str, value_ids: list[str], source: str) -> dict:
    return {"id": secrets.token_hex(4), "time": dt.datetime.now(dt.timezone.utc), "situation": situation,
            "chose": chose, "why": why, "value_ids": list(value_ids), "source": source}


class Decisions:
    def __init__(self):
        self.items = []
        self.lock = threading.Lock()

    def add(self, situation: str, chose: str, why: str, value_ids: list[str], source: str = "app") -> dict:
        item = entry(situation, chose, why, value_ids, source)
        with self.lock:
            self.items.append(item)
        return item

    def list(self) -> list[dict]:
        with self.lock:
            return sorted(self.items, key=lambda item: item["time"])

    def recent(self, count: int = SHOWN) -> list[dict]:
        return self.list()[-count:]

    def forget(self, decision_id: str) -> bool:
        with self.lock:
            kept = [item for item in self.items if item["id"] != decision_id]
            gone = len(kept) < len(self.items)
            self.items = kept
        return gone

    def clear(self) -> None:
        with self.lock:
            self.items = []


class PostgresDecisions:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def run(self, sql: str, values=None):
        with db.connect(self.url) as connection:
            return connection.execute(sql, values)

    def add(self, situation: str, chose: str, why: str, value_ids: list[str], source: str = "app") -> dict:
        item = entry(situation, chose, why, value_ids, source)
        self.run(
            "INSERT INTO decisions (id, time, situation, chose, why, value_ids, source) VALUES "
            "(%(id)s, %(time)s, %(situation)s, %(chose)s, %(why)s, %(value_ids)s, %(source)s)",
            {**item, "value_ids": Jsonb(item["value_ids"])},
        )
        return item

    def list(self) -> list[dict]:
        return self.run("SELECT * FROM decisions ORDER BY time").fetchall()

    def recent(self, count: int = SHOWN) -> list[dict]:
        rows = self.run("SELECT * FROM decisions ORDER BY time DESC LIMIT %s", [count]).fetchall()
        return list(reversed(rows))

    def forget(self, decision_id: str) -> bool:
        return self.run("DELETE FROM decisions WHERE id = %s", [decision_id]).rowcount == 1

    def clear(self) -> None:
        self.run("DELETE FROM decisions")


decisions = PostgresDecisions(DATABASE_URL) if DATABASE_URL else Decisions()
