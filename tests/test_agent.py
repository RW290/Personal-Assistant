"""The agent loop, tested against a scripted fake model. No key, no network."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.errors import ToolError
from backend.tools import (
    calendar_change_tool, calendar_tool, calendar_write_tool, commitments_tool, gmail_draft_tool, gmail_tool,
    memory_tool, messages_draft_tool, people_tool, records_tool, tasks_tool, values_tool, weather_tool,
)
from tests import fake_calendar
from tests.fake_model import FakeModel, answer, cut_off_tool_call, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FRIDAY = "2026-03-06"
FRIDAY_CALL = {"start_date": FRIDAY, "end_date": FRIDAY, "reason": "The user asked about Friday."}


DINNER_CALL = {
    "title": "Dinner with Alex Moreau",
    "date": FRIDAY,
    "start_time": "19:00:00",
    "duration_minutes": 120,
    "time_zone": None,
    # The made-up calendar already has this dinner, so the clash check would stop it; these tests are about the
    # queue, so the clash counts as confirmed (tests/test_calendar_checks.py covers the check itself).
    "user_confirmed": True,
    "reason": "The user asked to add dinner with Alex on Friday at 7.",
}
DINNER_SUMMARY = "Add “Dinner with Alex Moreau” to your calendar on Fri, Mar 6, 7:00 PM to 9:00 PM (America/New_York), overlapping “Dinner with Alex Moreau”"


def run(
    request: str, model: FakeModel, actions: ActionLog | None = None, queue: ApprovalQueue | None = None
) -> dict:
    return agent.run_agent(
        request, NEW_YORK, client=model, now=NOW, actions=actions or ActionLog(), queue=queue or ApprovalQueue()
    )


def tool_results(model: FakeModel, request_number: int) -> list:
    return model.requests[request_number]["messages"][-1]["content"]


class AnswersDirectly(unittest.TestCase):
    def test_the_models_answer_comes_straight_back(self):
        model = FakeModel([answer("I can read your calendar.")])

        result = run("What can you do?", model)

        self.assertEqual(
            result, {"answer": "I can read your calendar.", "tool_calls": [], "rounds": 1, "waiting": [], "cards": []}
        )
        self.assertEqual(len(model.requests), 1)

    def test_the_request_carries_the_model_the_tool_and_the_date_from_code(self):
        model = FakeModel([answer("Hello.")])

        run("Hi", model)

        sent = model.requests[0]
        self.assertEqual(sent["model"], "claude-haiku-5-5")
        self.assertEqual(sent["max_tokens"], agent.MAX_TOKENS)
        self.assertEqual(
            sent["tools"],
            [
                calendar_tool.CALENDAR_LIST_EVENTS["definition"],
                calendar_write_tool.CALENDAR_ADD_EVENT["definition"],
                calendar_change_tool.CALENDAR_CHANGE_EVENT["definition"],
                gmail_tool.GMAIL_SEARCH["definition"],
                commitments_tool.COMMITMENTS_FIND["definition"],
                gmail_draft_tool.GMAIL_DRAFT["definition"],
                messages_draft_tool.MESSAGES_DRAFT["definition"],
                memory_tool.MEMORY_UPDATE["definition"],
                people_tool.PEOPLE_UPDATE["definition"],
                weather_tool.WEATHER_FORECAST["definition"],
                tasks_tool.TASKS_LIST["definition"],
                tasks_tool.TASKS_UPDATE["definition"],
                records_tool.RECORDS_LIST["definition"],
                records_tool.RECORDS_UPDATE["definition"],
                values_tool.VALUES_CONSULT["definition"],
                values_tool.VALUES_SUGGEST["definition"],
                values_tool.DECISIONS_LOG["definition"],
            ],
        )
        self.assertEqual(sent["messages"], [{"role": "user", "content": "Hi"}])
        fixed, dates, remembered = sent["system"]
        self.assertEqual(fixed["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("2026", fixed["text"])
        self.assertIn("America/New_York", dates["text"])
        self.assertIn("Wednesday 2026-03-04, 14:30", dates["text"])
        self.assertIn(f"- Friday: {FRIDAY}", dates["text"])
        self.assertEqual(remembered["text"], "They have not asked you to remember anything yet.")


class AFollowUp(unittest.TestCase):
    EARLIER = [
        {"asked": "Put lunch on my calendar", "answer": "What day and time?"},
        {"asked": "Friday", "answer": "What time on Friday?"},
    ]

    def follow_up(self, request: str, model: FakeModel, earlier: list, queue: ApprovalQueue | None = None) -> dict:
        return agent.run_agent(
            request, NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=queue or ApprovalQueue(), earlier=earlier
        )

    def test_earlier_turns_come_before_the_new_request_oldest_first(self):
        model = FakeModel([answer("Done thinking.")])

        self.follow_up("At noon", model, self.EARLIER)

        self.assertEqual(
            model.requests[0]["messages"],
            [
                {"role": "user", "content": "Put lunch on my calendar"},
                {"role": "assistant", "content": "What day and time?"},
                {"role": "user", "content": "Friday"},
                {"role": "assistant", "content": "What time on Friday?"},
                {"role": "user", "content": "At noon"},
            ],
        )

    def test_only_the_last_forty_turns_are_sent(self):
        model = FakeModel([answer("Hello.")])
        many = [{"asked": f"Question {number}", "answer": f"Answer {number}"} for number in range(1, agent.MAX_EARLIER_TURNS + 4)]

        self.follow_up("And now?", model, many)

        sent = model.requests[0]["messages"]
        self.assertEqual(len(sent), 2 * agent.MAX_EARLIER_TURNS + 1)
        self.assertEqual(sent[0], {"role": "user", "content": "Question 4"})
        self.assertEqual(sent[-1], {"role": "user", "content": "And now?"})

    def test_the_fixed_part_of_the_prompt_is_the_same_with_or_without_earlier_turns(self):
        first, second = FakeModel([answer("Hello.")]), FakeModel([answer("Hello.")])

        run("Hi", first)
        self.follow_up("At noon", second, self.EARLIER)

        self.assertEqual(first.requests[0]["system"], second.requests[0]["system"])
        self.assertEqual(first.requests[0]["tools"], second.requests[0]["tools"])

    def test_a_write_in_a_follow_up_still_waits_for_a_tap(self):
        queue = ApprovalQueue()
        model = FakeModel([tool_call("calendar_add_event", DINNER_CALL)])

        result = self.follow_up(
            "At 7", model, [{"asked": "Add dinner with Alex on Friday", "answer": "What time?"}], queue
        )

        self.assertEqual(len(result["waiting"]), 1)
        self.assertEqual([item.status for item in queue.list()], ["pending"])
        self.assertEqual(queue.list()[0].request, "At 7")

    def ask_to_add_dinner(self, queue: ApprovalQueue) -> dict:
        self.addCleanup(fake_calendar.ADDED.clear)
        model = FakeModel([tool_call("calendar_add_event", DINNER_CALL)])
        result = self.follow_up("Add dinner with Alex on Friday at 7", model, [], queue)
        return {"asked": "Add dinner with Alex on Friday at 7", "answer": result["answer"], "waiting": result["waiting"]}

    def answer_sent_for(self, turn: dict, queue: ApprovalQueue) -> str:
        model = FakeModel([answer("Sure.")])
        self.follow_up("Make it 8", model, [turn], queue)
        return model.requests[0]["messages"][1]["content"]

    def test_after_i_approve_an_event_a_follow_up_knows_it_was_added(self):
        queue = ApprovalQueue()
        turn = self.ask_to_add_dinner(queue)
        item = queue.decide(turn["waiting"][0], approve=True)
        queue.finish(item.id, *agent.run_approved(item, ActionLog()))

        sent = self.answer_sent_for(turn, queue)

        self.assertTrue(sent.startswith(turn["answer"]))
        self.assertIn(f"What happened since: {DINNER_SUMMARY}: approved and done.", sent)
        self.assertNotIn("waiting for their tap", sent.removeprefix(turn["answer"]))

    def test_after_i_reject_an_event_a_follow_up_knows_nothing_changed(self):
        queue = ApprovalQueue()
        turn = self.ask_to_add_dinner(queue)
        queue.decide(turn["waiting"][0], approve=False)

        self.assertIn(f"{DINNER_SUMMARY}: rejected, so nothing was changed.", self.answer_sent_for(turn, queue))

    def test_an_event_not_yet_approved_is_still_shown_as_waiting(self):
        queue = ApprovalQueue()
        turn = self.ask_to_add_dinner(queue)

        self.assertIn(f"{DINNER_SUMMARY}: still waiting for their tap.", self.answer_sent_for(turn, queue))

    def test_a_turn_whose_approval_is_gone_is_sent_as_it_was(self):
        turn = {"asked": "Add dinner", "answer": "Waiting for your tap in the app.", "waiting": ["gone"]}

        self.assertEqual(self.answer_sent_for(turn, ApprovalQueue()), "Waiting for your tap in the app.")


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

    def test_each_entry_also_says_what_happened_in_plain_words(self):
        actions = ActionLog()
        week = {"start_date": "2026-03-09", "end_date": "2026-03-15", "reason": "The user asked about next week."}
        model = FakeModel(
            [
                tool_call("calendar_delete_event", {"reason": "The user asked to clear Friday."}),
                tool_call("calendar_list_events", {**FRIDAY_CALL, "end_date": "2026-03-01"}),
                tool_call("calendar_list_events", FRIDAY_CALL),
                tool_call("calendar_list_events", week),
                answer("You have dinner at 7 pm."),
            ]
        )

        run("What's on Friday?", model, actions)

        whole_week, one_day, bad_arguments, unknown = actions.list()
        self.assertEqual(one_day["what"], "Looked at your calendar for Fri, Mar 6")
        self.assertEqual(whole_week["what"], "Looked at your calendar from Mon, Mar 9 to Sun, Mar 15")
        self.assertEqual(one_day["service"], "Google Calendar")
        self.assertEqual(one_day["problem"], "")
        self.assertEqual(bad_arguments["what"], "Look at your calendar")
        self.assertEqual(bad_arguments["problem"], "It filled in the details wrongly, and was told how to fix them.")
        self.assertEqual(unknown["what"], "Tried something it can't do")
        self.assertEqual(unknown["service"], "")
        for entry in actions.list():
            for shown in (entry["what"], entry["service"], entry["problem"]):
                self.assertNotIn("calendar_", shown)

    def test_a_tool_error_is_shown_in_the_tools_own_words(self):
        actions = ActionLog()
        yesterday = {**DINNER_CALL, "date": "2026-03-03"}

        run("Add dinner yesterday", FakeModel([tool_call("calendar_add_event", yesterday), answer("Which day?")]), actions)

        (entry,) = actions.list()
        self.assertEqual(entry["what"], "Add a calendar event")
        self.assertIn("already passed", entry["problem"])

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



class AWriteWaitsForApproval(unittest.TestCase):
    def setUp(self):
        self.addCleanup(fake_calendar.ADDED.clear)
        self.queue, self.actions = ApprovalQueue(), ActionLog()

    def ask(self, replies: list, request: str = "Add dinner with Alex on Friday at 7") -> tuple[dict, FakeModel]:
        model = FakeModel(replies)
        return run(request, model, self.actions, self.queue), model

    def test_a_write_goes_to_the_queue_and_nothing_is_added(self):
        result, model = self.ask([tool_call("calendar_add_event", DINNER_CALL)])

        (item,) = self.queue.list()
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.summary, DINNER_SUMMARY)
        self.assertEqual(item.service, "Google Calendar")
        self.assertEqual(item.reason, DINNER_CALL["reason"])
        self.assertEqual(item.tool, "calendar_add_event")
        self.assertEqual(
            item.arguments,
            {
                "title": "Dinner with Alex Moreau",
                "start": "2026-03-06T19:00:00-05:00",
                "end": "2026-03-06T21:00:00-05:00",
                "time_zone": "America/New_York",
                "overlaps": ["Dinner with Alex Moreau"],
            },
        )
        self.assertEqual(item.request, "Add dinner with Alex on Friday at 7")
        self.assertEqual(fake_calendar.ADDED, [])
        self.assertEqual(result["waiting"], [item.id])

    def test_the_request_ends_there_with_an_answer_written_by_code(self):
        result, model = self.ask([tool_call("calendar_add_event", DINNER_CALL)])

        self.assertEqual(result["answer"], f"Waiting for your tap in the app: {DINNER_SUMMARY}.")
        self.assertEqual(result["rounds"], 1)
        self.assertEqual(len(model.requests), 1)

    def test_the_item_names_the_read_tools_used_on_the_way(self):
        self.ask([tool_call("calendar_list_events", FRIDAY_CALL), tool_call("calendar_add_event", DINNER_CALL)])

        (item,) = self.queue.list()
        self.assertEqual(item.tools_used, ["calendar_list_events"])

    def test_two_writes_in_one_reply_do_not_count_each_other_as_tools_used(self):
        coffee = {**DINNER_CALL, "title": "Coffee with Priya Raman", "start_time": "10:00:00"}
        both = tool_call("calendar_add_event", DINNER_CALL)
        both.content.append(tool_call("calendar_add_event", coffee, "toolu_test_2").content[1])

        result, _ = self.ask([both])

        self.assertEqual(len(result["waiting"]), 2)
        self.assertEqual([item.tools_used for item in self.queue.list()], [[], []])

    def test_the_action_log_says_it_is_waiting(self):
        self.ask([tool_call("calendar_add_event", DINNER_CALL)])

        (entry,) = self.actions.list()
        self.assertEqual(entry["tool"], "calendar_add_event")
        self.assertEqual(entry["ok"], True)
        self.assertEqual(entry["note"], "waiting for my approval")
        self.assertEqual(entry["what"], DINNER_SUMMARY)
        self.assertEqual(entry["service"], "Google Calendar")

    def test_a_start_time_that_has_passed_goes_back_to_claude_and_nothing_is_queued(self):
        yesterday = {**DINNER_CALL, "date": "2026-03-03"}

        result, model = self.ask([tool_call("calendar_add_event", yesterday), answer("Which day did you mean?")])

        (sent_back,) = tool_results(model, 1)
        self.assertEqual(sent_back["is_error"], True)
        self.assertIn("already passed", sent_back["content"])
        self.assertEqual(self.queue.list(), [])
        self.assertEqual(result["answer"], "Which day did you mean?")

    def test_a_made_up_time_zone_goes_back_to_claude(self):
        result, model = self.ask(
            [tool_call("calendar_add_event", {**DINNER_CALL, "time_zone": "Mars/Olympus"}), answer("Sorry.")]
        )

        self.assertIn("not a time zone name", tool_results(model, 1)[0]["content"])
        self.assertEqual(self.queue.list(), [])

    def test_a_zone_the_user_named_wins_over_the_phones(self):
        self.ask([tool_call("calendar_add_event", {**DINNER_CALL, "time_zone": "America/Los_Angeles"})])

        (item,) = self.queue.list()
        self.assertEqual(item.arguments["start"], "2026-03-06T19:00:00-08:00")
        self.assertIn("(America/Los_Angeles)", item.summary)

    def test_an_event_keeps_its_length_across_a_daylight_saving_change(self):
        late = {**DINNER_CALL, "date": "2026-03-07", "start_time": "23:00:00", "duration_minutes": 240}

        self.ask([tool_call("calendar_add_event", late)])

        (item,) = self.queue.list()
        self.assertEqual(item.arguments["end"], "2026-03-08T04:00:00-04:00")
        self.assertIn("11:00 PM to Sun, Mar 8, 4:00 AM", item.summary)


class RunningAnApprovedWrite(unittest.TestCase):
    def setUp(self):
        self.addCleanup(fake_calendar.ADDED.clear)
        self.queue, self.actions = ApprovalQueue(), ActionLog()
        run("Add dinner", FakeModel([tool_call("calendar_add_event", DINNER_CALL)]), self.actions, self.queue)
        (self.item,) = self.queue.list()

    def test_it_adds_the_event_exactly_as_it_was_queued(self):
        ok, result = agent.run_approved(self.item, self.actions)

        self.assertEqual((ok, result), (True, "Added to your calendar."))
        (event,) = fake_calendar.list_events(dt.date(2026, 3, 6), dt.date(2026, 3, 6), NEW_YORK, NOW.date())[-1:]
        self.assertEqual(event["title"], "Dinner with Alex Moreau")
        self.assertEqual(event["start"], "2026-03-06T19:00:00-05:00")

    def test_the_action_log_records_the_run_under_the_same_request(self):
        agent.run_approved(self.item, self.actions)

        ran, queued = self.actions.list()
        self.assertEqual(ran["note"], "ran after I approved it")
        self.assertEqual(ran["what"], DINNER_SUMMARY)
        self.assertEqual(ran["service"], "Google Calendar")
        self.assertEqual(ran["problem"], "")
        self.assertEqual(ran["request_id"], queued["request_id"])
        self.assertEqual(ran["arguments"], self.item.arguments)

    def test_a_failure_comes_back_as_words_and_is_recorded(self):
        def refuse(*args):
            raise ToolError("Couldn't reach Google Calendar, so the event may not have been added.")

        swap = mock.patch.object(fake_calendar, "add_event", refuse)
        swap.start()
        self.addCleanup(swap.stop)

        ok, result = agent.run_approved(self.item, self.actions)

        self.assertEqual(ok, False)
        self.assertIn("Couldn't reach Google Calendar", result)
        self.assertEqual(self.actions.list()[0]["ok"], False)
        self.assertEqual(fake_calendar.ADDED, [])


if __name__ == "__main__":
    unittest.main()
