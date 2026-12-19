"""The LangGraph runtime, which the app uses: every test of my own loop runs again on the graph, so both behave the
same, plus tests of the graph's own shape."""
import datetime as dt
import sys
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from backend.core import agent, config, runtime
from backend.langgraph_agent import graph
from tests import test_agent, test_calendar_change, test_calendar_on_its_own, test_drafts
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FRIDAY = {"start_date": "2026-03-06", "end_date": "2026-03-06", "reason": "The user asked about Friday."}


def on_the_graph(case: type) -> type:
    class OnTheGraph(case):
        def setUp(self):
            swap = mock.patch.object(agent, "run_agent", graph.run_agent)
            swap.start()
            self.addCleanup(swap.stop)
            super().setUp()

    OnTheGraph.__name__ = OnTheGraph.__qualname__ = f"{case.__name__}OnTheGraph"
    return OnTheGraph


for module in (test_agent, test_calendar_change, test_calendar_on_its_own, test_drafts):
    for name, value in list(vars(module).items()):
        if isinstance(value, type) and issubclass(value, unittest.TestCase) and value.__module__ == module.__name__:
            copy = on_the_graph(value)
            setattr(sys.modules[__name__], copy.__name__, copy)


class TheGraphItself(unittest.TestCase):
    def test_it_has_a_model_node_and_a_tools_node(self):
        turn = agent.new_turn(FakeModel([]), "Hi", NEW_YORK, NOW, None, None, None, lambda step: None)
        nodes = set(graph.build(turn, []).get_graph().nodes)
        self.assertEqual(nodes - {"__start__", "__end__"}, {"model", "tools"})

    def test_a_read_then_an_answer_goes_model_tools_model(self):
        model = FakeModel([tool_call("calendar_list_events", FRIDAY), answer("Dinner with Alex at 7 pm.")])
        result = graph.run_agent("What's on Friday?", NEW_YORK, client=model, now=NOW, actions=agent.ActionLog(),
                                 queue=agent.ApprovalQueue())
        self.assertEqual((result["answer"], result["rounds"], result["waiting"]), ("Dinner with Alex at 7 pm.", 2, []))

    def test_the_app_uses_the_graph_by_default(self):
        self.assertEqual(config.AGENT_RUNTIME, "langgraph")
        with mock.patch.object(graph, "run_agent", return_value={"answer": "from the graph"}) as ran:
            self.assertEqual(runtime.run_agent("Hi", NEW_YORK)["answer"], "from the graph")
        ran.assert_called_once()

    def test_my_own_loop_is_one_switch_away(self):
        with mock.patch.object(config, "AGENT_RUNTIME", "loop"), \
                mock.patch.object(agent, "run_agent", return_value={"answer": "from my loop"}):
            self.assertEqual(runtime.run_agent("Hi", NEW_YORK)["answer"], "from my loop")


if __name__ == "__main__":
    unittest.main()
