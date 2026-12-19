"""Scores memory search on the labeled set: for each question, where the right memory lands in the ranking.

Four ways are compared on the same embeddings: meaning only, keywords only, hybrid (the two fused with reciprocal
rank fusion) and hybrid reranked by Claude. The scores:
- recall@1: the right memory came first
- recall@3: it was in the top 3
- MRR (mean reciprocal rank): the average of 1 / its rank, 0 when it isn't in the list; 1.0 is perfect"""
from backend.core import retrieval
from evals import recall_cases

MODES = ("meaning", "keywords", "hybrid", "hybrid+rerank")
DEPTH = 10


def rank(mode: str, question: str, vector, items: list[dict], client=None) -> list[dict]:
    if mode == "meaning":
        return retrieval.by_meaning(vector, items)[:DEPTH]
    if mode == "keywords":
        return retrieval.by_keywords(question, items)[:DEPTH]
    fused = retrieval.hybrid(question, vector, items, retrieval.CANDIDATES)
    if mode == "hybrid+rerank":
        return retrieval.rerank(client, question, fused[:DEPTH], DEPTH)
    return fused[:DEPTH]


def reciprocal_rank(ranking: list[dict], wanted: str) -> float:
    texts = [item["text"] for item in ranking]
    return 1.0 / (texts.index(wanted) + 1) if wanted in texts else 0.0


def score(mode: str, items: list[dict], question_vectors: list, client=None) -> dict:
    """Runs every labeled question through one way of searching."""
    found_first, in_top_three, reciprocal, misses = 0, 0, 0.0, []
    for (question, expected), vector in zip(recall_cases.QUESTIONS, question_vectors):
        wanted = recall_cases.MEMORIES[expected]
        ranking = rank(mode, question, vector, items, client)
        texts = [item["text"] for item in ranking]
        found_first += bool(texts) and texts[0] == wanted
        in_top_three += wanted in texts[:3]
        reciprocal += reciprocal_rank(ranking, wanted)
        if wanted not in texts[:3]:
            misses.append({"question": question, "wanted": wanted, "got": texts[:3]})
    count = len(recall_cases.QUESTIONS)
    return {
        "mode": mode,
        "recall@1": found_first / count,
        "recall@3": in_top_three / count,
        "mrr": reciprocal / count,
        "misses": misses,
    }


def items_from(vectors: list) -> list[dict]:
    return [
        {"id": str(number), "text": text, "embedding": vector, "pinned": False}
        for number, (text, vector) in enumerate(zip(recall_cases.MEMORIES, vectors))
    ]
