"""Hybrid memory search: keywords (BM25), meaning, rank fusion, the Claude reranker, the pgvector query and the
labeled recall eval, all with made-up embeddings and a scripted model. Every person and fact is made up."""
import os
import unittest

import anthropic
import httpx

from backend.core import recall, retrieval
from backend.core.memory import Memory, PostgresMemory
from evals import recall_cases, retrieval_eval
from tests import fake_embeddings
from tests.fake_model import FakeModel, _Parsed

URL = os.environ.get("TEST_DATABASE_URL", "")
IS_A_TEST_DATABASE = URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test")


def item(key: str, text: str, vector=None) -> dict:
    return {"id": key, "text": text, "embedding": vector, "pinned": False}


def texts(items: list[dict]) -> list[str]:
    return [each["text"] for each in items]


class KeywordSearch(unittest.TestCase):
    def test_an_exact_name_finds_its_memory_and_nothing_unrelated(self):
        items = [item("a", "My landlord is Priya Raman"), item("b", "I'm learning to play the cello")]
        self.assertEqual(texts(retrieval.by_keywords("Who is Priya Raman?", items)), ["My landlord is Priya Raman"])

    def test_common_words_alone_match_nothing(self):
        items = [item("a", "My car is a blue hatchback")]
        self.assertEqual(retrieval.by_keywords("What is my", items), [])

    def test_a_rare_word_outweighs_a_common_one(self):
        items = [
            item("a", "My sister lives in Chicago"),
            item("b", "My sister likes tea"),
            item("c", "My sister has a cat"),
            item("d", "My locker number is 214"),
        ]
        ranked = retrieval.by_keywords("my sister and 214", items)
        self.assertEqual(ranked[0]["id"], "d")

    def test_plural_and_ing_forms_match(self):
        items = [item("a", "I run on Tuesday mornings")]
        self.assertEqual(len(retrieval.by_keywords("When are my runs?", items)), 1)


class Fusion(unittest.TestCase):
    def test_an_item_high_in_both_lists_beats_one_at_the_top_of_only_one(self):
        a, b, c = item("a", "a"), item("b", "b"), item("c", "c")
        fused = retrieval.fuse([a, b, c], [b, c, a])
        self.assertEqual(fused[0]["id"], "b")

    def test_items_found_by_only_one_search_are_kept(self):
        fused = retrieval.fuse([item("a", "a")], [item("b", "b")])
        self.assertEqual({each["id"] for each in fused}, {"a", "b"})

    def test_hybrid_finds_a_name_that_meaning_alone_ranks_low(self):
        # Meaning puts the right memory last; the keyword list puts it first, so fusion lifts it to the top 2.
        items = [item(str(n), f"memory {n}", [1.0, n / 10]) for n in range(6)]
        items.append(item("x", "Theo Lindqvist is my running partner", [0.0, 1.0]))
        ranked = retrieval.hybrid("Who is Theo Lindqvist?", [1.0, 0.0], items)
        self.assertIn("x", [each["id"] for each in ranked[:2]])

    def test_without_a_question_embedding_keywords_still_work(self):
        items = [item("a", "My dentist is Dr. Okafor"), item("b", "My car is blue")]
        self.assertEqual(retrieval.hybrid("Okafor", None, items)[0]["id"], "a")


def ranking(*numbers: int):
    return _Parsed(retrieval.Ranking(order=list(numbers)))


class Reranker(unittest.TestCase):
    candidates = [item("a", "My car is blue"), item("b", "My dentist is Dr. Okafor"), item("c", "I grew up in Tucson")]

    def test_claude_s_order_comes_first_and_the_rest_follows_in_fused_order(self):
        model = FakeModel([])
        model.reviews = [ranking(2)]
        ranked = retrieval.rerank(model, "Who fixes my teeth?", self.candidates, 3)
        self.assertEqual([each["id"] for each in ranked], ["b", "a", "c"])
        sent = model.requests[0]["messages"][0]["content"]
        self.assertIn("1. My car is blue", sent)
        self.assertIn("Request: Who fixes my teeth?", sent)

    def test_numbers_out_of_range_or_repeated_are_ignored(self):
        model = FakeModel([])
        model.reviews = [ranking(9, 3, 3, 0)]
        ranked = retrieval.rerank(model, "Where am I from?", self.candidates, 2)
        self.assertEqual([each["id"] for each in ranked], ["c", "a"])

    def test_an_api_failure_keeps_the_fused_order(self):
        class Broken:
            class messages:
                @staticmethod
                def parse(**request):
                    raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

        self.assertEqual(retrieval.rerank(Broken, "q", self.candidates, 2), self.candidates[:2])

    def test_one_candidate_needs_no_call(self):
        model = FakeModel([])
        model.reviews = []
        self.assertEqual(retrieval.rerank(model, "q", self.candidates[:1], 5), self.candidates[:1])


class TheInMemoryStore(unittest.TestCase):
    def test_search_leaves_out_pinned_memories(self):
        store = Memory()
        store.add("My dentist is Dr. Okafor")
        pinned = store.add("Dr. Okafor is great")
        store.set_pinned(pinned["id"], True)
        self.assertEqual(texts(store.search("Okafor", None, 5)), ["My dentist is Dr. Okafor"])


class RecallWithReranking(unittest.TestCase):
    def setUp(self):
        from backend.core.memory import memory

        self.memory = memory
        memory.clear()
        fake_embeddings.reset(available=True)
        self.saved = (recall.EMBEDDINGS, recall.RERANKING, recall.RERANK_CLIENT)
        recall.EMBEDDINGS = fake_embeddings
        for text in recall_cases.MEMORIES[:8]:
            memory.add(text)

    def tearDown(self):
        recall.EMBEDDINGS, recall.RERANKING, recall.RERANK_CLIENT = self.saved
        self.memory.clear()

    def test_with_rerank_on_claude_s_first_pick_is_sent(self):
        model = FakeModel([])
        model.reviews = [ranking(1)]
        recall.RERANKING, recall.RERANK_CLIENT = True, model
        sent, total = recall.relevant("Who do I pay rent to? My landlord")
        self.assertEqual(total, 8)
        self.assertEqual(len(sent), recall.MATCHES)
        self.assertEqual(len(model.requests), 1)

    def test_with_rerank_off_no_extra_call_is_made(self):
        model = FakeModel([])
        model.reviews = []
        recall.RERANKING, recall.RERANK_CLIENT = False, model
        sent, _ = recall.relevant("Who is my landlord?")
        self.assertIn("My landlord is Priya Raman", texts(sent))
        self.assertEqual(model.requests, [])


class TheRecallEval(unittest.TestCase):
    def test_every_question_points_at_a_real_memory(self):
        for question, expected in recall_cases.QUESTIONS:
            self.assertLess(expected, len(recall_cases.MEMORIES), question)

    def test_scores_run_end_to_end_on_made_up_embeddings(self):
        vectors = fake_embeddings.embed(recall_cases.MEMORIES + [q for q, _ in recall_cases.QUESTIONS])
        items = retrieval_eval.items_from(vectors[: len(recall_cases.MEMORIES)])
        questions = vectors[len(recall_cases.MEMORIES):]
        results = {mode: retrieval_eval.score(mode, items, questions) for mode in retrieval_eval.MODES[:3]}
        for result in results.values():
            self.assertTrue(0.0 <= result["recall@1"] <= result["recall@3"] <= 1.0)
            self.assertTrue(0.0 <= result["mrr"] <= 1.0)
        # Word-overlap embeddings can't do paraphrase, so this only checks hybrid is never worse than its parts here.
        self.assertGreaterEqual(results["hybrid"]["recall@3"], results["meaning"]["recall@3"])

    def test_reciprocal_rank(self):
        ranked = [item("a", "x"), item("b", "y")]
        self.assertEqual(retrieval_eval.reciprocal_rank(ranked, "y"), 0.5)
        self.assertEqual(retrieval_eval.reciprocal_rank(ranked, "z"), 0.0)


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class ThePgvectorQuery(unittest.TestCase):
    def setUp(self):
        self.store = PostgresMemory(URL)
        self.store.clear()

    def tearDown(self):
        self.store.clear()

    def save(self, text: str) -> dict:
        saved = self.store.add(text)
        self.store.set_embedding(saved["id"], fake_embeddings.embed([text])[0])
        return saved

    def test_pgvector_is_on_in_the_test_database(self):
        self.assertTrue(self.store.vectors)

    def test_sql_and_python_both_find_every_name_and_number_question_in_the_top_3(self):
        # The two keyword rankings differ in detail (Postgres's ts_rank_cd against BM25 here), so they're compared on
        # what matters: the right memory near the top for the questions asked by name, code or number.
        for text in recall_cases.MEMORIES:
            self.save(text)
        for question, expected in recall_cases.QUESTIONS[20:]:
            vector = fake_embeddings.embed([question])[0]
            wanted = recall_cases.MEMORIES[expected]
            self.assertIn(wanted, texts(self.store.search(question, vector, 3)), question)
            self.assertIn(wanted, texts(retrieval.hybrid(question, vector, self.store.list(), 3)), question)

    def test_a_name_is_found_by_its_keyword(self):
        for text in recall_cases.MEMORIES:
            self.save(text)
        vector = fake_embeddings.embed(["Who is Theo Lindqvist?"])[0]
        self.assertEqual(texts(self.store.search("Who is Theo Lindqvist?", vector, 1)),
                         ["Theo Lindqvist is my Saturday running partner"])

    def test_pinned_memories_are_left_out_and_rows_keep_their_usual_shape(self):
        kept = self.save("My dentist is Dr. Okafor")
        pinned = self.save("Dr. Okafor closes at noon")
        self.store.set_pinned(pinned["id"], True)
        found = self.store.search("Okafor", fake_embeddings.embed(["Okafor"])[0], 5)
        self.assertEqual([row["id"] for row in found], [kept["id"]])
        self.assertEqual(set(found[0]), {"id", "time", "text", "embedding", "pinned"})

    def test_a_question_of_only_common_words_still_returns_meaning_matches(self):
        self.save("My car is a blue hatchback")
        self.assertEqual(len(self.store.search("what is my", fake_embeddings.embed(["what is my"])[0], 3)), 1)
