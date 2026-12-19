"""Measures memory search on the labeled set (evals/recall_cases.py): 31 memories, 30 questions with a known answer.

Run it with: python scripts/recall_eval.py [--rerank]
It compares meaning only, keywords only and hybrid search on recall@1, recall@3 and MRR; --rerank adds hybrid
reranked by Claude (30 small Haiku calls, about a cent). It needs OPENAI_API_KEY in .env (and OPENAI_BASE_URL for a
gateway) for one embeddings request, a small fraction of a cent, and ANTHROPIC_API_KEY for --rerank.
Results are saved in evals/results/ (ignored by git). Every person and fact here is made up."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv()

from backend.services import embeddings
from evals import recall_cases, retrieval_eval


def main() -> None:
    if not embeddings.available():
        sys.exit("OPENAI_API_KEY is not set in .env, so there is nothing to measure.")
    rerank = "--rerank" in sys.argv[1:]
    client = None
    if rerank:
        key = os.environ.get("ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            sys.exit("--rerank needs ANTHROPIC_API_KEY in .env.")
        import anthropic

        client = anthropic.Anthropic(api_key=key)
    try:
        vectors = embeddings.embed(recall_cases.MEMORIES + [question for question, _ in recall_cases.QUESTIONS])
    except embeddings.EmbeddingError as error:
        sys.exit(
            f"The embeddings call to {embeddings.URL} failed ({error.kind}). status_401: the key isn't one for "
            f"that address. status_400 or status_404: it may not offer a model named {embeddings.MODEL}; "
            "set EMBEDDING_MODEL in .env to a name it lists."
        )
    items = retrieval_eval.items_from(vectors[: len(recall_cases.MEMORIES)])
    questions = vectors[len(recall_cases.MEMORIES):]
    modes = retrieval_eval.MODES if rerank else retrieval_eval.MODES[:3]
    results = [retrieval_eval.score(mode, items, questions, client) for mode in modes]

    print(f"{len(recall_cases.MEMORIES)} memories, {len(recall_cases.QUESTIONS)} questions, model {embeddings.MODEL}\n")
    print(f"{'search':<15}{'recall@1':>10}{'recall@3':>10}{'MRR':>8}")
    for result in results:
        print(f"{result['mode']:<15}{result['recall@1']:>10.0%}{result['recall@3']:>10.0%}{result['mrr']:>8.2f}")
    for result in results:
        for miss in result["misses"]:
            print(f"\n[{result['mode']}] missed: {miss['question']}\n  wanted: {miss['wanted']}\n  got:    {miss['got']}")
    folder = Path(__file__).resolve().parent.parent / "evals" / "results"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"recall-{dt.datetime.now():%Y-%m-%d-%H%M}.json"
    path.write_text(json.dumps({"model": embeddings.MODEL, "results": results}, indent=1))
    print(f"\nSaved in {path}")


if __name__ == "__main__":
    main()
