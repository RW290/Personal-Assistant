"""The agent loop, tested against a scripted fake model. No key, no network."""
import datetime as dt
import json
import unittest
from zoneinfo import ZoneInfo

import agent
import calendar_tool
from tests.fake_model import FakeModel, answer, cut_off_tool_call, tool_call

NEW_YORK = ZoneInfo("America/New_York")
# A fixed "now" so every run sees the same dates: a Wednesday afternoon.
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FRIDAY = "2026-03-06"
FRIDAY_CALL = {"start_date": FRIDAY, "end_date": FRIDAY, "reason": "The user asked about Friday."}


def run(request: str, model: FakeModel) -> dict:
    return agent.run_agent(request, NEW_YORK, client=model, now=NOW)


class AnswersDirectly(unittest.TestCase):
    def test_the_models_answer_comes_straight_back(self):
        model = FakeModel([answer("I can read your calendar.")])

        result = run("What can you do?", model)

        self.assertEqual(result, {"answer": "I can read your calendar.", "tool_calls": [], "rounds": 1})
        self.assertEqual(len(model.requests), 1)

    def test_the_request_carries_the_model_the_tool_and_the_date_from_code(self):
        model = FakeModel([answer("Hello.")])

        run("Hi", model)

        sent = model.requests[0]
        self.assertEqual(sent["model"], "claude-haiku-5-5")
        self.assertEqual(sent["max_tokens"], agent.MAX_TOKENS)
        self.assertEqual(sent["tools"], [calendar_tool.CALENDAR_LIST_EVENTS["definition"]])
        self.assertEqual(sent["messages"], [{"role": "user", "content": "Hi"}])
        # The fixed prompt is the cached block; the date comes after it, from code.
        fixed, dates = sent["system"]
        self.assertEqual(fixed["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("2026", fixed["text"])
        self.assertIn("America/New_York", dates["text"])
        self.assertIn("Wednesday 2026-03-04, 14:30", dates["text"])
        self.assertIn(f"- Friday: {FRIDAY}", dates["text"])


class CallsTheToolOnce(unittest.TestCase):
    def test_the_tool_runs_and_its_result_goes_back_to_the_model(self):
        model = FakeModel(
            [tool_call("calendar_list_events", FRIDAY_CALL), answer("You have dinner with Alex Moreau at 7 pm.")]
        )

        result = run("What's on Friday?", model)

        self.assertEqual(result["answer"], "You have dinner with Alex Moreau at 7 pm.")
        self.assertEqual(result["rounds"], 2)
        self.assertEqual(result["tool_calls"], [{"tool": "calendar_list_events", "arguments": FRIDAY_CALL}])

        # The second request holds the whole conversation: the question, the model's
        # reply exactly as it came (thinking block included), then the tool's result.
        question, reply, results = model.requests[1]["messages"]
        self.assertEqual(question, {"role": "user", "content": "What's on Friday?"})
        self.assertEqual(reply["role"], "assistant")
        self.assertEqual([block.type for block in reply["content"]], ["thinking", "tool_use"])
        self.assertEqual(results["role"], "user")
        (tool_result,) = results["content"]
        self.assertEqual(tool_result["type"], "tool_result")
        self.assertEqual(tool_result["tool_use_id"], "toolu_test_1")
        events = json.loads(tool_result["content"])["events"]
        self.assertEqual([event["title"] for event in events], ["Dinner with Alex Moreau"])
        self.assertEqual(events[0]["start"], "2026-03-06T19:00:00-05:00")

    def test_nothing_about_the_request_changes_between_rounds(self):
        # The tools and system prompt must be identical on every round, or the prompt
        # cache misses and the model's thinking blocks stop being valid.
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Done.")])

        run("What's on Friday?", model)

        first, second = model.requests
        self.assertEqual(first["system"], second["system"])
        self.assertEqual(first["tools"], second["tools"])


class HitsTheRoundCap(unittest.TestCase):
    def test_it_stops_after_five_rounds(self):
        # A model that never stops asking for the tool.
        model = FakeModel(
            [tool_call("calendar_list_events", FRIDAY_CALL, call_id=f"toolu_test_{i}") for i in range(agent.MAX_ROUNDS)]
        )

        with self.assertRaises(agent.AgentError) as caught:
            run("What's on Friday?", model)

        self.assertEqual(caught.exception.kind, "too_many_rounds")
        self.assertEqual(agent.MAX_ROUNDS, 5)
        self.assertEqual(len(model.requests), 5)  # and not a sixth


class BadArguments(unittest.TestCase):
    def assert_bad_arguments(self, arguments: dict, mentions: str):
        model = FakeModel([tool_call("calendar_list_events", arguments)])

        with self.assertRaises(agent.AgentError) as caught:
            run("What's on Friday?", model)

        self.assertEqual(caught.exception.kind, "bad_arguments")
        self.assertIn(mentions, str(caught.exception))
        self.assertEqual(len(model.requests), 1)  # the loop stopped; nothing was sent back
        return str(caught.exception)

    def test_a_date_that_is_not_a_date(self):
        message = self.assert_bad_arguments({**FRIDAY_CALL, "start_date": "this Friday"}, mentions="start_date")
        self.assertNotIn("this Friday", message)  # the error names the argument, not its value

    def test_a_missing_reason(self):
        self.assert_bad_arguments({"start_date": FRIDAY, "end_date": FRIDAY}, mentions="reason")

    def test_an_argument_the_tool_does_not_have(self):
        self.assert_bad_arguments({**FRIDAY_CALL, "calendar": "work"}, mentions="calendar")

    def test_an_end_date_before_the_start_date(self):
        self.assert_bad_arguments({**FRIDAY_CALL, "end_date": "2026-03-01"}, mentions="end_date is before start_date")

    def test_a_tool_that_does_not_exist(self):
        model = FakeModel([tool_call("calendar_delete_event", {"reason": "x"})])

        with self.assertRaises(agent.AgentError) as caught:
            run("Clear my Friday", model)

        self.assertEqual(caught.exception.kind, "unknown_tool")


class OtherWaysARequestCanEnd(unittest.TestCase):
    def test_a_cut_off_tool_call_is_asked_again_with_more_room_and_never_run(self):
        model = FakeModel(
            [
                cut_off_tool_call("calendar_list_events"),
                tool_call("calendar_list_events", FRIDAY_CALL),
                answer("You have dinner at 7 pm."),
            ]
        )

        result = run("What's on Friday?", model)

        self.assertEqual(result["answer"], "You have dinner at 7 pm.")
        self.assertEqual(result["rounds"], 2)  # the repeat is the same round, asked again
        self.assertEqual(len(result["tool_calls"]), 1)  # only the complete call ran
        limits = [request["max_tokens"] for request in model.requests]
        self.assertEqual(limits, [agent.MAX_TOKENS, agent.RETRY_MAX_TOKENS, agent.MAX_TOKENS])
        # The cut-off reply was thrown away: the repeat sent the same messages again.
        self.assertEqual(model.requests[0]["messages"], model.requests[1]["messages"])

    def test_cut_off_twice_in_a_row_is_an_error(self):
        model = FakeModel([cut_off_tool_call("calendar_list_events"), cut_off_tool_call("calendar_list_events")])

        with self.assertRaises(agent.AgentError) as caught:
            run("What's on Friday?", model)

        self.assertEqual(caught.exception.kind, "cut_off")

    def test_a_tool_that_breaks_ends_the_request_with_a_short_error(self):
        def broken(arguments, local_tz, now):
            raise ConnectionError("the calendar is down")

        tool = agent.TOOLS_BY_NAME["calendar_list_events"]
        original = tool["run"]
        tool["run"] = broken
        self.addCleanup(tool.__setitem__, "run", original)
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL)])

        with self.assertRaises(agent.AgentError) as caught:
            run("What's on Friday?", model)

        self.assertEqual(caught.exception.kind, "tool_error")
        self.assertEqual(str(caught.exception), "calendar_list_events failed.")

    def test_a_write_tool_is_refused_because_there_is_no_approval_queue_yet(self):
        tool = agent.TOOLS_BY_NAME["calendar_list_events"]
        ran = []
        original = tool["run"]
        tool["run"] = lambda *args: ran.append(args) or "{}"
        tool["is_write"] = True  # pretend the calendar tool were a write tool
        self.addCleanup(tool.__setitem__, "is_write", False)
        self.addCleanup(tool.__setitem__, "run", original)
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL)])

        with self.assertRaises(agent.AgentError) as caught:
            run("Add dinner on Friday", model)

        self.assertEqual(caught.exception.kind, "write_tool")
        self.assertEqual(ran, [])  # it never ran


if __name__ == "__main__":
    unittest.main()
