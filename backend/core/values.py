"""My values model: core values, principles and situational notes, in my own words, kept only encrypted.
Only I write an entry (on the Memory screen, or by tapping a suggested wording). A change keeps the old version."""
from __future__ import annotations

import datetime as dt
import secrets
import threading

from backend.core import db
from backend.core.config import DATABASE_URL

LAYERS = ("core", "principle", "situational")
MAX_VALUES = 60
MAX_TEXT = 500


def new_id() -> str:
    return secrets.token_hex(4)


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def entry(layer: str, text: str, example: str, replaces: str | None) -> dict:
    return {"id": new_id(), "layer": layer, "text": text, "example": example, "time": now_utc(), "retired": None,
            "replaces": replaces}


def chain(entries: list[dict], value_id: str) -> list[str]:
    """The ids of an entry and every older version of it."""
    by_id = {item["id"]: item for item in entries}
    ids, current = [], by_id.get(value_id)
    while current is not None and current["id"] not in ids:
        ids.append(current["id"])
        current = by_id.get(current["replaces"]) if current["replaces"] else None
    return ids


class Values:
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def add(self, layer: str, text: str, example: str) -> dict:
        item = entry(layer, text, example, None)
        with self.lock:
            self.items[item["id"]] = item
        return item

    def change(self, value_id: str, text: str, example: str) -> dict | None:
        with self.lock:
            old = self.items.get(value_id)
            if old is None or old["retired"] is not None:
                return None
            item = entry(old["layer"], text, example, value_id)
            old["retired"] = item["time"]
            self.items[item["id"]] = item
            return item

    def list(self) -> list[dict]:
        with self.lock:
            return sorted(self.items.values(), key=lambda item: item["time"])

    def current(self) -> list[dict]:
        return [item for item in self.list() if item["retired"] is None]

    def get(self, value_id: str) -> dict | None:
        with self.lock:
            return self.items.get(value_id)

    def forget(self, value_id: str) -> bool:
        ids = chain(self.list(), value_id)
        with self.lock:
            for each in ids:
                self.items.pop(each, None)
        return bool(ids)

    def clear(self) -> None:
        with self.lock:
            self.items = {}


class PostgresValues:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def run(self, sql: str, values=None):
        with db.connect(self.url) as connection:
            return connection.execute(sql, values)

    def insert(self, connection, item: dict) -> None:
        connection.execute(
            "INSERT INTO value_entries (id, layer, text, example, time, retired, replaces) VALUES "
            "(%(id)s, %(layer)s, %(text)s, %(example)s, %(time)s, %(retired)s, %(replaces)s)", item
        )

    def add(self, layer: str, text: str, example: str) -> dict:
        item = entry(layer, text, example, None)
        with db.connect(self.url) as connection:
            self.insert(connection, item)
        return item

    def change(self, value_id: str, text: str, example: str) -> dict | None:
        with db.connect(self.url) as connection:
            old = connection.execute(
                "SELECT * FROM value_entries WHERE id = %s AND retired IS NULL FOR UPDATE", [value_id]
            ).fetchone()
            if old is None:
                return None
            item = entry(old["layer"], text, example, value_id)
            connection.execute("UPDATE value_entries SET retired = %s WHERE id = %s", [item["time"], value_id])
            self.insert(connection, item)
            return item

    def list(self) -> list[dict]:
        return self.run("SELECT * FROM value_entries ORDER BY time").fetchall()

    def current(self) -> list[dict]:
        return self.run("SELECT * FROM value_entries WHERE retired IS NULL ORDER BY time").fetchall()

    def get(self, value_id: str) -> dict | None:
        return self.run("SELECT * FROM value_entries WHERE id = %s", [value_id]).fetchone()

    def forget(self, value_id: str) -> bool:
        ids = chain(self.list(), value_id)
        if ids:
            self.run("DELETE FROM value_entries WHERE id = ANY(%s)", [ids])
        return bool(ids)

    def clear(self) -> None:
        self.run("DELETE FROM value_entries")


values = PostgresValues(DATABASE_URL) if DATABASE_URL else Values()
