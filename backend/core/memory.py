"""What I asked it to remember about me: short sentences, each with the time it was saved and, once it has been searched, its embedding. In Postgres when DATABASE_URL is set, else in memory."""
import datetime as dt
import secrets
import threading

from backend.core import db
from backend.core.config import DATABASE_URL

MAX_MEMORIES = 100
MAX_CHARACTERS = 300
MAX_PINNED = 10
Vector = list[float]


def new_memory(text: str, now: dt.datetime | None) -> dict:
    return {
        "id": secrets.token_hex(4),
        "time": now or dt.datetime.now(dt.timezone.utc),
        "text": text,
        "embedding": None,
        "pinned": False,
    }


class Memory:
    def __init__(self):
        self.items = []
        self.lock = threading.Lock()

    def add(self, text: str, now: dt.datetime | None = None) -> dict:
        item = new_memory(text, now)
        with self.lock:
            self.items.append(item)
        return item

    def list(self) -> list[dict]:
        with self.lock:
            return sorted(self.items, key=lambda item: item["time"])

    def get(self, memory_id: str) -> dict | None:
        with self.lock:
            return next((item for item in self.items if item["id"] == memory_id), None)

    def set_embedding(self, memory_id: str, embedding: Vector) -> None:
        with self.lock:
            for item in self.items:
                if item["id"] == memory_id:
                    item["embedding"] = embedding

    def set_pinned(self, memory_id: str, pinned: bool) -> bool:
        with self.lock:
            for item in self.items:
                if item["id"] == memory_id:
                    item["pinned"] = pinned
                    return True
        return False

    def delete(self, memory_id: str) -> bool:
        with self.lock:
            kept = [item for item in self.items if item["id"] != memory_id]
            deleted = len(kept) < len(self.items)
            self.items = kept
        return deleted

    def clear(self) -> None:
        with self.lock:
            self.items = []


class PostgresMemory:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def add(self, text: str, now: dt.datetime | None = None) -> dict:
        item = new_memory(text, now)
        with db.connect(self.url) as connection:
            connection.execute(
                "INSERT INTO memories (id, time, text, embedding, pinned) "
                "VALUES (%(id)s, %(time)s, %(text)s, %(embedding)s, %(pinned)s)",
                item,
            )
        return item

    def list(self) -> list[dict]:
        with db.connect(self.url) as connection:
            return connection.execute("SELECT * FROM memories ORDER BY time").fetchall()

    def get(self, memory_id: str) -> dict | None:
        with db.connect(self.url) as connection:
            return connection.execute("SELECT * FROM memories WHERE id = %s", [memory_id]).fetchone()

    def set_embedding(self, memory_id: str, embedding: Vector) -> None:
        with db.connect(self.url) as connection:
            connection.execute("UPDATE memories SET embedding = %s WHERE id = %s", [embedding, memory_id])

    def set_pinned(self, memory_id: str, pinned: bool) -> bool:
        with db.connect(self.url) as connection:
            return connection.execute("UPDATE memories SET pinned = %s WHERE id = %s", [pinned, memory_id]).rowcount == 1

    def delete(self, memory_id: str) -> bool:
        with db.connect(self.url) as connection:
            return connection.execute("DELETE FROM memories WHERE id = %s", [memory_id]).rowcount == 1

    def clear(self) -> None:
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM memories")


memory = PostgresMemory(DATABASE_URL) if DATABASE_URL else Memory()
