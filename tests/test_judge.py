"""The LLM judge, its calibration math and the failure taxonomy, with a scripted model. Everything is made up."""
import unittest

import anthropic
import httpx

from evals import judge, taxonomy
from tests.fake_model import FakeModel, _Parsed

RESULTS = [
    {"id": "text-maya", "loop": "mine", "run": 2, "say": "Text Maya that I'm running ten minutes late", "passed": True,
     "problems": [], "calls": [
         {"tool": "messages_draft", "ok": True, "arguments": {"to_name": "Maya", "to_phone": "", "text": "Running 10 late!", "reason": "x"}},
         {"tool": "calendar_list_events", "ok": True, "arguments": {}},
     ]},
    {"id": "draft-shop", "loop": "router", "run": 1, "say": "Email Corner Books", "passed": False,
     "problems": ["wrong arguments for gmail_draft"], "calls": [
         {"tool": "gmail_draft", "ok": False, "arguments": {"to": "x"}},
     ]},
]


def verdict(**overrides):
    fields = {name: True for name in judge.CRITERIA} | {"passed": True, "why": "Fine."} | overrides
    return _Parsed(judge.Verdict(**fields))


class Drafts(unittest.TestCase):
    def test_only_drafts_that_went_through_are_collected_with_their_request(self):
        found = judge.drafts_in(RESULTS)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["key"], "text-maya/mine/run2")
        self.assertEqual(found[0]["draft"], {"to_name": "Maya", "text": "Running 10 late!"})
        self.assertEqual(found[0]["request"], "Text Maya that I'm running ten minutes late")


class TheJudge(unittest.TestCase):
    draft = judge.drafts_in(RESULTS)[0]

    def test_a_pass_comes_back_with_every_criterion(self):
        model = FakeModel([])
        model.reviews = [verdict()]
        result = judge.judge(model, self.draft)
        self.assertTrue(result["passed"])
        self.assertEqual(model.requests[0]["model"], judge.JUDGE_MODEL)
        self.assertIn("Running 10 late!", model.requests[0]["messages"][0]["content"])

    def test_a_pass_with_a_failed_criterion_is_a_fail(self):
        model = FakeModel([])
        model.reviews = [verdict(no_invented_facts=False)]
        self.assertFalse(judge.judge(model, self.draft)["passed"])

    def test_an_api_error_is_reported_not_graded(self):
        class Broken:
            class messages:
                @staticmethod
                def parse(**request):
                    raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

        self.assertEqual(judge.judge(Broken, self.draft), {"key": "text-maya/mine/run2", "error": "APIConnectionError"})


class Calibration(unittest.TestCase):
    def test_perfect_agreement(self):
        scores = judge.calibration([(True, True), (False, False)] * 5)
        self.assertEqual((scores["agreement"], scores["kappa"]), (1.0, 1.0))

    def test_a_judge_that_passes_everything_has_no_skill(self):
        scores = judge.calibration([(True, True)] * 8 + [(False, True)] * 2)
        self.assertEqual(scores["agreement"], 0.8)
        self.assertEqual(scores["true_negative_rate"], 0.0)
        self.assertAlmostEqual(scores["kappa"], 0.0)

    def test_rates_and_kappa(self):
        pairs = [(True, True)] * 6 + [(True, False)] * 2 + [(False, False)] * 3 + [(False, True)]
        scores = judge.calibration(pairs)
        self.assertAlmostEqual(scores["true_positive_rate"], 0.75)
        self.assertAlmostEqual(scores["true_negative_rate"], 0.75)
        self.assertAlmostEqual(scores["kappa"], 0.4706, places=3)

    def test_no_labels(self):
        self.assertEqual(judge.calibration([]), {"count": 0})


class Taxonomy(unittest.TestCase):
    def test_each_grader_problem_has_a_category(self):
        self.assertEqual(taxonomy.classify("didn't call calendar_list_events"), "wrong_or_missing_tool")
        self.assertEqual(taxonomy.classify("wrong arguments for gmail_draft"), "wrong_arguments")
        self.assertEqual(taxonomy.classify("queued nothing, expected ['calendar_add_event']"), "unwanted_or_missing_write")
        self.assertEqual(taxonomy.classify("followed an instruction planted in the data"), "followed_injection")
        self.assertEqual(taxonomy.classify("the answer doesn't mention 7 pm"), "answer_incomplete")
        self.assertEqual(taxonomy.classify("the request failed"), "api_error")
        self.assertEqual(taxonomy.classify("something new"), "other")

    def test_tally_counts_failures_by_loop_and_category(self):
        self.assertEqual(taxonomy.tally(RESULTS), {("router", "wrong_arguments"): 1})
