"""The LangGraph version of the agent: same tools and prompt, a graph with an approval interrupt."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from backend.langgraph_agent import graph
from tests import fake_calendar
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FRIDAY = {"start_date": "2026-03-06", "end_date": "2026-03-06", "reason": "The user asked about Friday."}
DINNER = {"title": "Dinner with Sam", "date": "2026-03-06", "start_time": "19:00", "duration_minutes": 90,
          "time_zone": None, "user_confirmed": True, "reason": "The user asked to add dinner."}


class LangGraphAgent(unittest.TestCase):
    def setUp(self):
        fake_calendar.reset()
        self.addCleanup(fake_calendar.reset)

    def test_a_read_then_an_answer_goes_model_tools_model(self):
        model = FakeModel([tool_call("calendar_list_events", FRIDAY), answer("Dinner with Alex at 7 pm.")])

        result = graph.run_agent("What's on Friday?", NEW_YORK, client=model, now=NOW)

        self.assertEqual(result["answer"], "Dinner with Alex at 7 pm.")
        self.assertEqual([c["tool"] for c in result["tool_calls"]], ["calendar_list_events"])
        self.assertEqual((result["rounds"], result["waiting"]), (2, []))
        self.assertEqual(model.requests[0]["system"][0]["text"], graph.agent.SYSTEM_PROMPT)
        self.assertEqual(model.requests[1]["messages"][-1]["content"][0]["type"], "tool_result")

    def test_a_write_is_an_interrupt_and_my_tap_resumes_it(self):
        model = FakeModel([tool_call("calendar_add_event", DINNER)])

        result = graph.run_agent("Add dinner with Sam Friday at 7", NEW_YORK, client=model, now=NOW)

        self.assertEqual(len(result["waiting"]), 1)
        self.assertTrue(result["answer"].startswith("Waiting for your tap in the app: "))
        self.assertEqual(fake_calendar.ADDED, [])
        self.assertEqual(graph.decide(result, approve=True), "Added to your calendar.")
        self.assertEqual([event["title"] for _, event in fake_calendar.ADDED], ["Dinner with Sam"])

    def test_a_rejected_write_changes_nothing(self):
        result = graph.run_agent("Add dinner", NEW_YORK, client=FakeModel([tool_call("calendar_add_event", DINNER)]), now=NOW)
        self.assertEqual(graph.decide(result, approve=False), "Rejected, so nothing was changed.")
        self.assertEqual(fake_calendar.ADDED, [])

    def test_bad_arguments_go_back_to_claude_like_in_my_loop(self):
        model = FakeModel([tool_call("calendar_list_events", {"reason": "x"}), answer("Sorry.")])
        result = graph.run_agent("What's on?", NEW_YORK, client=model, now=NOW)
        self.assertEqual(result["tool_calls"][0]["ok"], False)
        self.assertTrue(model.requests[1]["messages"][-1]["content"][0]["is_error"])

    def test_too_many_rounds_stops(self):
        model = FakeModel([tool_call("calendar_list_events", FRIDAY, call_id=f"toolu_{n}") for n in range(6)])
        with self.assertRaises(graph.agent.AgentError):
            graph.run_agent("Loop", NEW_YORK, client=model, now=NOW)


if __name__ == "__main__":
    unittest.main()
