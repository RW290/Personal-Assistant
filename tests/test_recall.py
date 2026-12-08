"""Searching memory by meaning: the OpenAI call against a scripted reply, which memories are picked, and the loop. Every person and fact is made up."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import httpx

from backend.core import agent, recall
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.memory import memory
from backend.services import embeddings
from backend.services.embeddings import EmbeddingError
from tests import fake_embeddings
from tests.fake_model import FakeModel, answer

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
MONDAY = dt.datetime(2026, 3, 2, 9, 0, tzinfo=NEW_YORK)
FACTS = [
    "I don't eat shellfish",
    "My sister Maya lives in Chicago",
    "My dentist is Dr. Okafor on Elm Street",
    "I run on Tuesday and Thursday mornings",
    "My car is a blue hatchback",
    "My favorite coffee order is a flat white",
    "I'm learning to play the cello",
    "My landlord is Priya Raman",
]


def save_all() -> list[dict]:
    return [memory.add(text, now=MONDAY + dt.timedelta(minutes=minute)) for minute, text in enumerate(FACTS)]


class TheEmbeddingsService(unittest.TestCase):
    def use_reply(self, reply) -> list:
        requests = []

        def handle(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if isinstance(reply, Exception):
                raise reply
            return reply

        for name, value in (("http", httpx.Client(transport=httpx.MockTransport(handle))), ("OPENAI_API_KEY", "made-up")):
            swap = mock.patch.object(embeddings, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        return requests

    def test_every_text_goes_in_one_request_and_the_vectors_come_back_in_the_order_asked(self):
        requests = self.use_reply(
            httpx.Response(
                200,
                json={"data": [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]}]},
            )
        )

        vectors = embeddings.embed(["first", "second"])

        self.assertEqual(vectors, [[1.0, 0.0], [0.0, 1.0]])
        (request,) = requests
        self.assertEqual(str(request.url), "https://api.openai.com/v1/embeddings")
        self.assertEqual(request.headers["Authorization"], "Bearer made-up")
        self.assertEqual(json.loads(request.content), {"model": "text-embedding-3-small", "input": ["first", "second"]})

    def test_with_a_gateway_set_the_same_request_goes_to_its_address_with_its_model_name(self):
        requests = self.use_reply(httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]}))
        for name, value in (("URL", "https://gateway.example.edu/v1/embeddings"), ("MODEL", "made-up-model")):
            swap = mock.patch.object(embeddings, name, value)
            swap.start()
            self.addCleanup(swap.stop)

        embeddings.embed(["first"])

        (request,) = requests
        self.assertEqual(str(request.url), "https://gateway.example.edu/v1/embeddings")
        self.assertEqual(json.loads(request.content), {"model": "made-up-model", "input": ["first"]})

    def test_an_error_from_openai_becomes_a_short_code_with_no_content(self):
        self.use_reply(httpx.Response(429, json={"error": {"message": "slow down"}}))

        with self.assertRaises(EmbeddingError) as caught:
            embeddings.embed(["first"])
        self.assertEqual(caught.exception.kind, "status_429")

    def test_not_reaching_openai_becomes_a_short_code(self):
        self.use_reply(httpx.ConnectError("no network"))

        with self.assertRaises(EmbeddingError) as caught:
            embeddings.embed(["first"])
        self.assertEqual(caught.exception.kind, "unreachable")

    def test_it_is_off_without_a_key(self):
        self.assertFalse(embeddings.available())


class WhichMemoriesAreSent(unittest.TestCase):
    def setUp(self):
        memory.clear()
        fake_embeddings.reset(available=True)
        self.addCleanup(memory.clear)
        self.addCleanup(fake_embeddings.reset)

    def test_a_few_memories_are_all_sent_and_nothing_goes_to_openai(self):
        for text in FACTS[: recall.MATCHES]:
            memory.add(text)

        sent, total = recall.relevant("Where does my sister live?")

        self.assertEqual((len(sent), total), (recall.MATCHES, recall.MATCHES))
        self.assertEqual(fake_embeddings.ASKED, [])

    def test_without_a_key_every_memory_is_sent(self):
        fake_embeddings.reset(available=False)
        save_all()

        sent, total = recall.relevant("Where does my sister live?")

        self.assertEqual((len(sent), total), (len(FACTS), len(FACTS)))
        self.assertEqual(fake_embeddings.ASKED, [])

    def test_with_many_memories_only_the_closest_are_sent_oldest_first(self):
        save_all()

        sent, total = recall.relevant("Where does my sister live?")

        self.assertEqual((len(sent), total), (recall.MATCHES, len(FACTS)))
        self.assertIn("My sister Maya lives in Chicago", [item["text"] for item in sent])
        self.assertEqual(sent, sorted(sent, key=lambda item: item["time"]))

    def test_the_closest_one_comes_first_when_ranked(self):
        question, *vectors = fake_embeddings.embed(["What is my coffee order?"] + FACTS)
        items = [{"text": text, "embedding": vector} for text, vector in zip(FACTS, vectors)]

        (best,) = recall.closest(question, items, 1)

        self.assertEqual(best["text"], "My favorite coffee order is a flat white")

    def test_a_memory_is_embedded_once_and_then_only_the_request_is_sent(self):
        save_all()

        recall.relevant("Where does my sister live?")
        recall.relevant("What car do I drive?")

        first, second = fake_embeddings.ASKED
        self.assertEqual(first, ["Where does my sister live?"] + FACTS)
        self.assertEqual(second, ["What car do I drive?"])
        self.assertTrue(all(item["embedding"] for item in memory.list()))

    def test_a_memory_saved_later_is_embedded_on_the_next_request(self):
        save_all()
        recall.relevant("Where does my sister live?")
        memory.add("My brother Leo lives in Denver")

        recall.relevant("Where does my brother live?")

        self.assertEqual(fake_embeddings.ASKED[-1], ["Where does my brother live?", "My brother Leo lives in Denver"])

    def test_when_openai_fails_every_memory_is_sent_instead(self):
        save_all()
        fake_embeddings.FAIL = True

        with self.assertLogs("assistant", "WARNING") as logged:
            sent, total = recall.relevant("Where does my sister live?")

        self.assertEqual((len(sent), total), (len(FACTS), len(FACTS)))
        self.assertEqual(logged.output, ["WARNING:assistant:recall: embeddings failed (unreachable), so every memory is sent"])

    def test_two_vectors_with_nothing_in_common_score_zero_and_an_empty_one_does_not_crash(self):
        self.assertEqual(recall.similarity([1.0, 0.0], [0.0, 1.0]), 0.0)
        self.assertEqual(recall.similarity([0.0, 0.0], [0.0, 1.0]), 0.0)
        self.assertAlmostEqual(recall.similarity([2.0, 0.0], [5.0, 0.0]), 1.0)


class ThroughTheLoop(unittest.TestCase):
    def setUp(self):
        memory.clear()
        fake_embeddings.reset(available=True)
        self.addCleanup(memory.clear)
        self.addCleanup(fake_embeddings.reset)

    def ask(self, request: str, earlier: list | None = None) -> dict:
        model = FakeModel([answer("Chicago.")])
        agent.run_agent(
            request, NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=ApprovalQueue(), earlier=earlier
        )
        return model.requests[0]

    def test_claude_is_told_it_sees_only_the_closest_and_how_many_there_are(self):
        save_all()

        sent = self.ask("Where does my sister live?")

        fixed, dates, remembered = sent["system"]
        header, *lines = remembered["text"].splitlines()
        self.assertEqual(
            header,
            "They have asked you to remember 8 things. These are the 5 closest to this request, oldest first, "
            "as [id] day saved: fact.",
        )
        self.assertEqual(len(lines), recall.MATCHES)
        self.assertTrue(any(line.endswith("My sister Maya lives in Chicago") for line in lines))
        self.assertNotIn("cache_control", remembered)

    def test_a_follow_up_is_searched_together_with_the_two_requests_before_it(self):
        save_all()
        earlier = [
            {"asked": "What's on Friday?", "answer": "Nothing."},
            {"asked": "Tell me about my sister", "answer": "Maya lives in Chicago."},
            {"asked": "How long has she been there?", "answer": "I don't have that."},
        ]

        self.ask("And her landlord?", earlier)

        self.assertEqual(
            fake_embeddings.ASKED[0][0], "Tell me about my sister\nHow long has she been there?\nAnd her landlord?"
        )

    def test_nothing_a_tool_returned_and_no_answer_goes_to_openai(self):
        save_all()

        self.ask("And her landlord?", [{"asked": "Tell me about my sister", "answer": "Maya lives in Chicago."}])

        self.assertNotIn("Maya lives in Chicago.", "\n".join(fake_embeddings.ASKED[0][:1]))


if __name__ == "__main__":
    unittest.main()
