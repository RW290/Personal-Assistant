"""Turns text into embeddings: lists of numbers that sit close together when two texts mean alike. It calls OpenAI's embeddings API, at OpenAI or at a server that passes the call on, like my university's gateway."""
import httpx

from backend.core.config import EMBEDDING_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL

URL = f"{OPENAI_BASE_URL}/embeddings"
MODEL = EMBEDDING_MODEL

http = httpx.Client(timeout=10)


class EmbeddingError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def available() -> bool:
    return bool(OPENAI_API_KEY)


def embed(texts: list[str]) -> list[list[float]]:
    try:
        response = http.post(
            URL, headers={"Authorization": f"Bearer {OPENAI_API_KEY}"}, json={"model": MODEL, "input": texts}
        )
    except httpx.HTTPError as error:
        raise EmbeddingError("unreachable") from error
    if response.status_code != 200:
        raise EmbeddingError(f"status_{response.status_code}")
    rows = sorted(response.json()["data"], key=lambda row: row["index"])
    if len(rows) != len(texts):
        raise EmbeddingError("wrong_count")
    return [row["embedding"] for row in rows]
