"""What I asked it to remember about me: short sentences, each with the time it was saved and, once it has been searched, its embedding. In Postgres when DATABASE_URL is set, else in memory."""
from __future__ import annotations

import datetime as dt
import secrets
import threading

from backend.core import db, retrieval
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

    def search(self, question: str, question_vector: Vector | None, count: int) -> list[dict]:
        """Unpinned memories, best match first: meaning and keywords fused (retrieval.hybrid)."""
        rest = [item for item in self.list() if not item["pinned"]]
        return retrieval.hybrid(question, question_vector, rest, count)


COLUMNS = "id, time, text, embedding, pinned"

# Hybrid search in one query: the closest by pgvector cosine distance, and the best by full-text rank, each
# numbered by rank, then fused with reciprocal rank fusion (1 / (k + rank), summed over the two lists).
HYBRID = f"""
WITH meaning AS (
    SELECT id, row_number() OVER (ORDER BY embedding_v <=> %(vector)s::real[]::vector) AS rank
    FROM memories WHERE NOT pinned AND embedding_v IS NOT NULL
    ORDER BY embedding_v <=> %(vector)s::real[]::vector LIMIT %(count)s
), keywords AS (
    SELECT id, row_number() OVER (ORDER BY ts_rank_cd(search, query) DESC) AS rank
    FROM memories, to_tsquery('english', %(words)s) AS query
    WHERE NOT pinned AND search @@ query
    ORDER BY ts_rank_cd(search, query) DESC LIMIT %(count)s
)
SELECT {", ".join("m." + column for column in COLUMNS.split(", "))},
       coalesce(1.0 / (%(k)s + meaning.rank), 0) + coalesce(1.0 / (%(k)s + keywords.rank), 0) AS fused
FROM meaning FULL OUTER JOIN keywords ON meaning.id = keywords.id
JOIN memories m ON m.id = coalesce(meaning.id, keywords.id)
ORDER BY fused DESC, m.time LIMIT %(count)s
"""


class PostgresMemory:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)
        self.vectors = db.add_vectors(url)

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
            return connection.execute(f"SELECT {COLUMNS} FROM memories ORDER BY time").fetchall()

    def get(self, memory_id: str) -> dict | None:
        with db.connect(self.url) as connection:
            return connection.execute(f"SELECT {COLUMNS} FROM memories WHERE id = %s", [memory_id]).fetchone()

    def set_embedding(self, memory_id: str, embedding: Vector) -> None:
        with db.connect(self.url) as connection:
            if self.vectors:
                connection.execute(
                    "UPDATE memories SET embedding = %s, embedding_v = %s::real[]::vector WHERE id = %s",
                    [embedding, embedding, memory_id],
                )
            else:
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

    def search(self, question: str, question_vector: Vector | None, count: int) -> list[dict]:
        """Unpinned memories, best match first, from one SQL query; in Python when pgvector isn't there."""
        if not self.vectors or not question_vector:
            rest = [item for item in self.list() if not item["pinned"]]
            return retrieval.hybrid(question, question_vector, rest, count)
        # OR the words together: a memory needs only one of them to be a keyword match.
        # No words left (all common ones) gives an empty query, which matches nothing: meaning alone decides.
        asked = " | ".join(dict.fromkeys(retrieval.words(question)))
        with db.connect(self.url) as connection:
            rows = connection.execute(
                HYBRID, {"vector": question_vector, "words": asked, "count": count, "k": retrieval.RRF_K}
            ).fetchall()
        return [{key: row[key] for key in COLUMNS.split(", ")} for row in rows]


memory = PostgresMemory(DATABASE_URL) if DATABASE_URL else Memory()
