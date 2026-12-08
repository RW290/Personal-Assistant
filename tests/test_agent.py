"""The agent loop, tested against a scripted fake model. No key, no network."""
import datetime as dt
import json
import unittest
from zoneinfo import ZoneInfo

import agent
import calendar_tool
from action_log import ActionLog
from errors import ToolError
from tests.fake_model import FakeModel, answer, cut_off_tool_call, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FRIDAY = "2026-03-06"
FRIDAY_CALL = {"start_date": FRIDAY, "end_date": FRIDAY, "reason": "The user asked about Friday."}


def run(request: str, model: FakeModel, actions: ActionLog | None = None) -> dict:
    return agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=actions or ActionLog())


def tool_results(model: FakeModel, request_number: int) -> list:
    return model.requests[request_number]["messages"][-1]["content"]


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
        self.assertEqual(
            result["tool_calls"], [{"tool": "calendar_list_events", "arguments": FRIDAY_CALL, "ok": True}]
        )

        question, reply, results = model.requests[1]["messages"]
        self.assertEqual(question, {"role": "user", "content": "What's on Friday?"})
        self.assertEqual(reply["role"], "assistant")
        self.assertEqual([block.type for block in reply["content"]], ["thinking", "tool_use"])
        self.assertEqual(results["role"], "user")
        (tool_result,) = results["content"]
        self.assertEqual(tool_result["type"], "tool_result")
        self.assertEqual(tool_result["tool_use_id"], "toolu_test_1")
        self.assertIs(tool_result["is_error"], False)
        events = json.loads(tool_result["content"])["events"]
        self.assertEqual([event["title"] for event in events], ["Dinner with Alex Moreau"])
        self.assertEqual(events[0]["start"], "2026-03-06T19:00:00-05:00")

    def test_nothing_about_the_request_changes_between_rounds(self):
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Done.")])

        run("What's on Friday?", model)

        first, second = model.requests
        self.assertEqual(first["system"], second["system"])
        self.assertEqual(first["tools"], second["tools"])


class HitsTheRoundCap(unittest.TestCase):
    def test_it_stops_after_five_rounds(self):
        model = FakeModel(
            [tool_call("calendar_list_events", FRIDAY_CALL, call_id=f"toolu_test_{i}") for i in range(agent.MAX_ROUNDS)]
        )

        with self.assertRaises(agent.AgentError) as caught:
            run("What's on Friday?", model)

        self.assertEqual(caught.exception.kind, "too_many_rounds")
        self.assertEqual(agent.MAX_ROUNDS, 5)
        self.assertEqual(len(model.requests), 5)


class FailedToolCallsGoBackToTheModel(unittest.TestCase):
    def assert_sent_back(self, arguments: dict, mentions: str) -> str:
        model = FakeModel(
            [
                tool_call("calendar_list_events", arguments, call_id="toolu_test_bad"),
                tool_call("calendar_list_events", FRIDAY_CALL, call_id="toolu_test_good"),
                answer("You have dinner at 7 pm."),
            ]
        )

        result = run("What's on Friday?", model)

        self.assertEqual(result["answer"], "You have dinner at 7 pm.")
        self.assertEqual(result["rounds"], 3)
        self.assertEqual([call["ok"] for call in result["tool_calls"]], [False, True])
        (failed,) = tool_results(model, 1)
        self.assertEqual(failed["tool_use_id"], "toolu_test_bad")
        self.assertIs(failed["is_error"], True)
        self.assertIn(mentions, failed["content"])
        self.assertIn("call the tool again", failed["content"])
        (worked,) = tool_results(model, 2)
        self.assertIs(worked["is_error"], False)
        return failed["content"]

    def test_a_date_that_is_not_a_date(self):
        message = self.assert_sent_back({**FRIDAY_CALL, "start_date": "this Friday"}, mentions="start_date")
        self.assertNotIn("Traceback", message)

    def test_a_missing_reason(self):
        self.assert_sent_back({"start_date": FRIDAY, "end_date": FRIDAY}, mentions="reason")

    def test_an_argument_the_tool_does_not_have(self):
        self.assert_sent_back({**FRIDAY_CALL, "calendar": "work"}, mentions="calendar")

    def test_an_end_date_before_the_start_date(self):
        self.assert_sent_back({**FRIDAY_CALL, "end_date": "2026-03-01"}, mentions="end_date is before start_date")

    def test_a_tool_that_does_not_exist(self):
        model = FakeModel([tool_call("calendar_delete_event", {"reason": "x"}), answer("I can't delete events yet.")])

        result = run("Clear my Friday", model)

        self.assertEqual(result["answer"], "I can't delete events yet.")
        self.assertEqual(result["tool_calls"], [{"tool": "calendar_delete_event", "arguments": {"reason": "x"}, "ok": False}])
        (failed,) = tool_results(model, 1)
        self.assertIs(failed["is_error"], True)
        self.assertIn("There is no tool named calendar_delete_event", failed["content"])
        self.assertIn("calendar_list_events", failed["content"])

    def break_the_tool(self, error: Exception):
        def broken(arguments, local_tz, now):
            raise error

        tool = agent.TOOLS_BY_NAME["calendar_list_events"]
        original = tool["run"]
        tool["run"] = broken
        self.addCleanup(tool.__setitem__, "run", original)

    def test_a_tool_error_the_model_recovers_from(self):
        self.break_the_tool(ToolError("Couldn't reach Google Calendar. Try once more, then tell the user."))
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("I couldn't reach your calendar.")])

        result = run("What's on Friday?", model)

        self.assertEqual(result["answer"], "I couldn't reach your calendar.")
        (failed,) = tool_results(model, 1)
        self.assertIs(failed["is_error"], True)
        self.assertEqual(failed["content"], "Couldn't reach Google Calendar. Try once more, then tell the user.")

    def test_a_crash_inside_a_tool_never_shows_the_model_or_the_log_what_broke(self):
        self.break_the_tool(ConnectionError("a private detail about what broke"))
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("That didn't work this time.")])

        with self.assertLogs("assistant", level="INFO") as logs:
            result = run("What's on Friday?", model)

        self.assertEqual(result["answer"], "That didn't work this time.")
        (failed,) = tool_results(model, 1)
        self.assertIs(failed["is_error"], True)
        self.assertNotIn("private detail", failed["content"])
        self.assertNotIn("Traceback", failed["content"])
        written = "\n".join(logs.output)
        self.assertIn("ConnectionError", written)
        self.assertNotIn("private detail", written)

    def test_failing_every_round_still_stops_at_the_cap(self):
        bad = {**FRIDAY_CALL, "end_date": "2026-03-01"}
        model = FakeModel(
            [tool_call("calendar_list_events", bad, call_id=f"toolu_test_{i}") for i in range(agent.MAX_ROUNDS)]
        )

        with self.assertRaises(agent.AgentError) as caught:
            run("What's on Friday?", model)

        self.assertEqual(caught.exception.kind, "too_many_rounds")
        self.assertEqual(len(model.requests), agent.MAX_ROUNDS)

    def test_two_calls_in_one_reply_each_get_their_own_result(self):
        reply = tool_call("calendar_list_events", {**FRIDAY_CALL, "end_date": "2026-03-01"}, call_id="toolu_test_bad")
        reply.content.append(tool_call("calendar_list_events", FRIDAY_CALL, call_id="toolu_test_good").content[-1])
        model = FakeModel([reply, answer("You have dinner at 7 pm.")])

        run("What's on Friday?", model)

        failed, worked = tool_results(model, 1)
        self.assertEqual((failed["tool_use_id"], failed["is_error"]), ("toolu_test_bad", True))
        self.assertEqual((worked["tool_use_id"], worked["is_error"]), ("toolu_test_good", False))


class TheActionLog(unittest.TestCase):
    def test_every_tool_call_is_recorded_with_its_reason_whether_it_worked_or_not(self):
        actions = ActionLog()
        model = FakeModel(
            [
                tool_call("calendar_delete_event", {"reason": "The user asked to clear Friday."}),
                tool_call("calendar_list_events", {**FRIDAY_CALL, "end_date": "2026-03-01"}),
                tool_call("calendar_list_events", FRIDAY_CALL),
                answer("You have dinner at 7 pm."),
            ]
        )

        run("What's on Friday?", model, actions)

        worked, bad_arguments, unknown = actions.list()
        self.assertEqual(
            [entry["tool"] for entry in (unknown, bad_arguments, worked)],
            ["calendar_delete_event", "calendar_list_events", "calendar_list_events"],
        )
        self.assertEqual([entry["ok"] for entry in (unknown, bad_arguments, worked)], [False, False, True])
        self.assertIn("There is no tool named", unknown["error"])
        self.assertIn("end_date is before start_date", bad_arguments["error"])
        self.assertIsNone(worked["error"])
        self.assertEqual(worked["arguments"], FRIDAY_CALL)
        self.assertEqual(worked["reason"], "The user asked about Friday.")
        self.assertEqual(unknown["reason"], "The user asked to clear Friday.")
        self.assertEqual({entry["request"] for entry in actions.list()}, {"What's on Friday?"})
        self.assertEqual(len({entry["request_id"] for entry in actions.list()}), 1)
        for entry in actions.list():
            self.assertGreaterEqual(entry["duration_ms"], 0)
            self.assertIsNotNone(dt.datetime.fromisoformat(entry["time"]).utcoffset())

    def test_two_requests_get_different_ids(self):
        actions = ActionLog()
        for _ in range(2):
            run("What's on Friday?", FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Dinner.")]), actions)
        first, second = actions.list()
        self.assertNotEqual(first["request_id"], second["request_id"])

    def test_a_request_with_no_tool_call_adds_nothing(self):
        actions = ActionLog()
        run("Hi", FakeModel([answer("Hello.")]), actions)
        self.assertEqual(actions.list(), [])

    def test_the_server_log_never_gets_what_the_action_log_holds(self):
        model = FakeModel(
            [
                tool_call("calendar_list_events", {**FRIDAY_CALL, "end_date": "2026-03-01"}),
                tool_call("calendar_list_events", FRIDAY_CALL),
                answer("A private answer."),
            ]
        )

        with self.assertLogs(level="INFO") as logs:
            run("A private question about Friday", model)

        written = "\n".join(logs.output)
        self.assertIn("a tool call failed: bad_arguments", written)
        for content in ("private question", "private answer", "asked about Friday", "2026-03-06", "end_date", "Alex"):
            self.assertNotIn(content, written)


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
        self.assertEqual(result["rounds"], 2)
        self.assertEqual(len(result["tool_calls"]), 1)
        limits = [request["max_tokens"] for request in model.requests]
        self.assertEqual(limits, [agent.MAX_TOKENS, agent.RETRY_MAX_TOKENS, agent.MAX_TOKENS])
        self.assertEqual(model.requests[0]["messages"], model.requests[1]["messages"])

    def test_cut_off_twice_in_a_row_is_an_error(self):
        model = FakeModel([cut_off_tool_call("calendar_list_events"), cut_off_tool_call("calendar_list_events")])

        with self.assertRaises(agent.AgentError) as caught:
            run("What's on Friday?", model)

        self.assertEqual(caught.exception.kind, "cut_off")

    def test_a_write_tool_is_refused_because_there_is_no_approval_queue_yet(self):
        tool = agent.TOOLS_BY_NAME["calendar_list_events"]
        ran = []
        original = tool["run"]
        tool["run"] = lambda *args: ran.append(args) or "{}"
        tool["is_write"] = True
        self.addCleanup(tool.__setitem__, "is_write", False)
        self.addCleanup(tool.__setitem__, "run", original)
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL)])

        with self.assertRaises(agent.AgentError) as caught:
            run("Add dinner on Friday", model)

        self.assertEqual(caught.exception.kind, "write_tool")
        self.assertEqual(ran, [])


if __name__ == "__main__":
    unittest.main()
