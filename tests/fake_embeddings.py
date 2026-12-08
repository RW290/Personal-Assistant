"""Made-up embeddings that stand in for OpenAI in tests: texts that share words sit close together. It remembers what it was sent."""
import re
import zlib

from backend.services.embeddings import EmbeddingError

SIZE = 256
AVAILABLE = False
FAIL = False
ASKED = []


def reset(available: bool = False) -> None:
    global AVAILABLE, FAIL
    AVAILABLE, FAIL = available, False
    ASKED.clear()


def available() -> bool:
    return AVAILABLE


def embed(texts: list[str]) -> list[list[float]]:
    ASKED.append(list(texts))
    if FAIL:
        raise EmbeddingError("unreachable")
    vectors = []
    for text in texts:
        vector = [0.0] * SIZE
        for word in re.findall(r"[a-z']+", text.lower()):
            vector[zlib.crc32(word.encode()) % SIZE] += 1.0
        vectors.append(vector)
    return vectors
