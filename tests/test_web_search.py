"""Web search: Anthropic's server tool, a paused turn sent back, and every search in the action log."""
import datetime as dt
import importlib
import os
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from anthropic.types import (
    Container, DirectCaller, Message, ServerToolUseBlock, TextBlock, Usage, WebSearchResultBlock,
    WebSearchToolResultBlock, WebSearchToolResultError,
)

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.langgraph_agent import graph
from backend.tools import web_search_tool
from tests.fake_model import FakeModel, answer

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)


def reply(content: list, stop_reason: str, container: str | None = None) -> Message:
    return Message(
        id="msg_test", type="message", role="assistant", model="fake-model", content=content,
        stop_reason=stop_reason, stop_sequence=None, usage=Usage(input_tokens=100, output_tokens=20),
        container=Container(id=container, expires_at=NOW) if container else None,
    )


def search(query: str, call_id: str = "srvtoolu_1") -> ServerToolUseBlock:
    return ServerToolUseBlock(type="server_tool_use", id=call_id, name="web_search", input={"query": query},
                              caller=DirectCaller(type="direct"))


def found(call_id: str = "srvtoolu_1") -> WebSearchToolResultBlock:
    page = WebSearchResultBlock(type="web_search_result", url="https://example.com/hours", title="Hours",
                                encrypted_content="made-up", page_age=None)
    return WebSearchToolResultBlock(type="web_search_tool_result", tool_use_id=call_id, content=[page],
                                    caller=DirectCaller(type="direct"))


def failed(call_id: str = "srvtoolu_1") -> WebSearchToolResultBlock:
    return WebSearchToolResultBlock(
        type="web_search_tool_result", tool_use_id=call_id, caller=DirectCaller(type="direct"),
        content=WebSearchToolResultError(type="web_search_tool_result_error", error_code="max_uses_exceeded"),
    )


def run(model: FakeModel, actions: ActionLog) -> dict:
    return agent.run_agent("When does the library open?", NEW_YORK, client=model, now=NOW, actions=actions,
                           queue=ApprovalQueue())


class WebSearch(unittest.TestCase):
    def test_it_is_off_unless_turned_on(self):
        self.assertNotIn(web_search_tool.WEB_SEARCH, agent.TOOL_DEFINITIONS)
        self.assertNotIn("web_search", agent.SYSTEM_PROMPT)

    def test_turned_on_it_adds_the_server_tool_and_says_so_in_the_prompt(self):
        with mock.patch.dict(os.environ, {"WEB_SEARCH": "on"}):
            from backend.core import config
            before = dict(vars(agent))
            importlib.reload(config)
            on = importlib.reload(agent)
            self.assertEqual(on.TOOL_DEFINITIONS[-1], {"type": "web_search_20260318", "name": "web_search", "max_uses": 3})
            self.assertTrue(on.SYSTEM_PROMPT.endswith(web_search_tool.PROMPT))
        importlib.reload(config)
        vars(agent).clear()
        vars(agent).update(before)

    def test_a_search_and_its_cited_answer_come_back_as_one_answer(self):
        model = FakeModel([reply([
            search("library opening hours"), found(),
            TextBlock(type="text", text="It opens at 9 am"), TextBlock(type="text", text=" on weekdays."),
        ], "end_turn")])
        actions = ActionLog()

        result = run(model, actions)

        self.assertEqual(result["answer"], "It opens at 9 am on weekdays.")
        self.assertEqual(result["tool_calls"], [{"tool": "web_search", "arguments": {"query": "library opening hours"}, "ok": True}])
        [logged] = actions.list()
        self.assertEqual((logged["tool"], logged["ok"], logged["note"]), ("web_search", True, "run by Anthropic"))
        self.assertEqual(logged["what"], "Searched the web for “library opening hours”")

    def test_a_failed_search_is_logged_as_failed(self):
        model = FakeModel([reply([search("library hours"), failed(), TextBlock(type="text", text="I couldn't look that up.")], "end_turn")])
        actions = ActionLog()

        run(model, actions)

        [logged] = actions.list()
        self.assertEqual((logged["ok"], logged["error"]), (False, "max_uses_exceeded"))

    def test_a_paused_turn_goes_back_unchanged_with_its_container_and_no_extra_message(self):
        paused = reply([search("library hours")], "pause_turn", container="container_1")
        model = FakeModel([paused, reply([found(), TextBlock(type="text", text="9 am.")], "end_turn")])

        result = run(model, ActionLog())

        self.assertEqual((result["answer"], result["rounds"]), ("9 am.", 2))
        second = model.requests[1]
        self.assertEqual(second["messages"][-1], {"role": "assistant", "content": paused.content})
        self.assertEqual(second["container"], "container_1")
        self.assertNotIn("container", model.requests[0])

    def test_paused_turns_still_count_toward_the_round_cap(self):
        model = FakeModel([reply([search(f"q{i}", f"srvtoolu_{i}")], "pause_turn") for i in range(agent.MAX_ROUNDS)])

        with self.assertRaises(agent.AgentError) as stopped:
            run(model, ActionLog())
        self.assertEqual(stopped.exception.kind, "too_many_rounds")

    def test_the_langgraph_version_resumes_a_paused_turn_too(self):
        model = FakeModel([reply([search("library hours")], "pause_turn"), reply([found(), TextBlock(type="text", text="9 am.")], "end_turn")])

        result = graph.run_agent("When does the library open?", NEW_YORK, client=model, now=NOW)

        self.assertEqual((result["answer"], result["rounds"]), ("9 am.", 2))
        self.assertEqual([c["tool"] for c in result["tool_calls"]], ["web_search"])
        self.assertEqual(model.requests[1]["messages"][-1]["role"], "assistant")


if __name__ == "__main__":
    unittest.main()
