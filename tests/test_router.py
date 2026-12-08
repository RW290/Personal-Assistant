"""The router on the LangGraph version: a request with several parts goes to workers with only their own tools."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo

import anthropic
import httpx

from backend.langgraph_agent import router
from tests import fake_calendar
from tests.fake_model import FakeModel, _Parsed, answer, tool_call
from tests.test_langgraph_agent import DINNER, FRIDAY

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)


def planned(*steps) -> _Parsed:
    return _Parsed(router.Plan(steps=[router.Step(worker=w, task=t) for w, t in steps]))


def offered(request: dict) -> list[str]:
    return [tool["name"] for tool in request["tools"]]


class Router(unittest.TestCase):
    def setUp(self):
        fake_calendar.reset()
        self.addCleanup(fake_calendar.reset)

    def test_a_one_part_request_runs_as_the_plain_graph_with_every_tool(self):
        model = FakeModel([tool_call("calendar_list_events", FRIDAY), answer("Dinner with Alex at 7 pm.")])
        model.reviews = [planned(("general", "What's on Friday?"))]

        result = router.run_agent("What's on Friday?", NEW_YORK, client=model, now=NOW)

        self.assertEqual(result["answer"], "Dinner with Alex at 7 pm.")
        self.assertEqual(len(offered(model.requests[1])), len(router.agent.TOOL_DEFINITIONS))
        self.assertEqual(model.requests[1]["messages"][0]["content"], "What's on Friday?")

    def test_two_parts_go_to_two_workers_each_with_its_own_tools_and_the_write_waits(self):
        model = FakeModel([
            tool_call("calendar_list_events", FRIDAY), answer("Friday has dinner with Alex at 7 pm."),
            tool_call("tasks_list", {"reason": "The user asked about to-dos."}), answer("Two to-dos are open."),
        ])
        model.reviews = [planned(("calendar", "What's on Friday?"), ("todos", "What's left on my to-do list?"))]

        result = router.run_agent("What's on Friday and what's left on my list?", NEW_YORK, client=model, now=NOW)

        self.assertEqual(result["answer"], "Friday has dinner with Alex at 7 pm. Two to-dos are open.")
        self.assertEqual(offered(model.requests[1]), router.WORKERS["calendar"])
        self.assertEqual(offered(model.requests[3]), router.WORKERS["todos"])
        second = model.requests[3]["messages"][0]["content"]
        self.assertIn("What the earlier parts found:\n- What's on Friday?: Friday has dinner with Alex at 7 pm.", second)
        self.assertEqual([c["tool"] for c in result["tool_calls"]], ["calendar_list_events", "tasks_list"])
        self.assertEqual(result["waiting"], [])

    def test_writes_from_any_worker_wait_for_one_tap(self):
        model = FakeModel([
            tool_call("calendar_add_event", DINNER),
            tool_call("memory_update", {"action": "remember", "text": "I like sushi", "memory_id": None, "reason": "The user asked."}),
        ])
        model.reviews = [planned(("calendar", "Add dinner with Sam Friday at 7"), ("memory", "Remember I like sushi"))]

        result = router.run_agent("Add dinner with Sam Friday at 7 and remember I like sushi", NEW_YORK, client=model, now=NOW)

        self.assertEqual(len(result["waiting"]), 1)
        self.assertTrue(result["answer"].startswith("Waiting for your tap in the app: "))
        self.assertEqual(result["answer"].count("; "), 1)
        self.assertEqual(fake_calendar.ADDED, [])
        self.assertEqual(router.decide(result, approve=False), "Rejected, so nothing was changed.")
        self.assertEqual(fake_calendar.ADDED, [])

    def test_a_tool_outside_the_worker_is_refused(self):
        model = FakeModel([tool_call("gmail_search", {"x": 1}), answer("I can't do that here."), answer("Nothing else.")])
        model.reviews = [planned(("calendar", "Check Friday"), ("general", "Anything else"))]

        result = router.run_agent("Check Friday and anything else", NEW_YORK, client=model, now=NOW)

        self.assertEqual(result["tool_calls"][0], {"tool": "gmail_search", "arguments": {"x": 1}, "ok": False})
        self.assertIn("isn't offered", model.requests[2]["messages"][-1]["content"][0]["content"])

    def test_a_planner_that_cant_run_falls_back_to_one_step(self):
        class Broken(FakeModel):
            def parse(self, **request):
                raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

        model = Broken([answer("Hello.")])
        self.assertEqual(router.run_agent("Hi", NEW_YORK, client=model, now=NOW)["answer"], "Hello.")


if __name__ == "__main__":
    unittest.main()
