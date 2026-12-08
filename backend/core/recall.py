"""Picks the memories that go to Claude with a request: all of them while there are few, else the pinned ones and the closest in meaning."""
import logging
import math

from backend.core.memory import memory
from backend.services import embeddings
from backend.services.embeddings import EmbeddingError

EMBEDDINGS = embeddings
MATCHES = 5

log = logging.getLogger("assistant")


def similarity(a: list[float], b: list[float]) -> float:
    lengths = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / lengths if lengths else 0.0


def closest(question: list[float], items: list[dict], count: int) -> list[dict]:
    return sorted(items, key=lambda item: similarity(question, item["embedding"]), reverse=True)[:count]


def relevant(asked: str) -> tuple[list[dict], int]:
    """Returns the memories to send, oldest first, and how many there are in all."""
    remembered = memory.list()
    if len(remembered) <= MATCHES or not EMBEDDINGS.available():
        return remembered, len(remembered)

    # Pinned memories are always sent; the search picks the closest of the rest.
    pinned = [item for item in remembered if item.get("pinned")]
    rest = [item for item in remembered if not item.get("pinned")]
    if len(rest) <= MATCHES:
        return remembered, len(remembered)
    missing = [item for item in rest if not item["embedding"]]
    try:
        vectors = EMBEDDINGS.embed([asked] + [item["text"] for item in missing])
    except EmbeddingError as error:
        log.warning("recall: embeddings failed (%s), so every memory is sent", error.kind)
        return remembered, len(remembered)
    for item, vector in zip(missing, vectors[1:]):
        item["embedding"] = vector
        memory.set_embedding(item["id"], vector)

    matches = pinned + closest(vectors[0], rest, MATCHES)
    log.info("recall: %d of %d memories sent, %d newly embedded", len(matches), len(remembered), len(missing))
    return sorted(matches, key=lambda item: item["time"]), len(remembered)
