"""Commitments: what I said I'd do in email I sent this week, found by a short Claude call on the made-up inbox."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.tools import commitments_tool
from backend.tools.commitments_tool import Promise, Promises
from tests.fake_model import FakeModel, _Parsed, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")


class Commitments(unittest.TestCase):
    def finder(self, *promises):
        model = FakeModel([])
        model.reviews = [_Parsed(Promises(promises=list(promises)))]
        swap = mock.patch.object(commitments_tool, "client", model)
        swap.start()
        self.addCleanup(swap.stop)
        return model

    def run_agent(self, model):
        return agent.run_agent("What did I say I'd do?", NEW_YORK, client=model, now=dt.datetime.now(NEW_YORK),
                               actions=ActionLog(), queue=ApprovalQueue())

    def test_promises_in_sent_mail_come_back_with_their_email(self):
        finder = self.finder(
            Promise(email_id="s9a001", to_whom="Priya Raman", what="send the budget numbers", due="2026-03-05"),
            Promise(email_id="made-up", to_whom="nobody", what="an invented promise", due=None),
        )
        model = FakeModel([tool_call("commitments_find", {"reason": "The user asked what they promised."}),
                           answer("You said you'd send Priya the numbers.")])

        self.run_agent(model)

        result = json.loads(model.requests[1]["messages"][-1]["content"][0]["content"])
        self.assertEqual(result["promises"], [{"email_id": "s9a001", "to_whom": "Priya Raman",
                                               "what": "send the budget numbers", "due": "2026-03-05", "account": "work"}])
        self.assertEqual(result["emails_read"], 2)
        sent = json.loads(finder.requests[0]["messages"][0]["content"])["sent_emails"]
        self.assertEqual({email["id"] for email in sent}, {"s9a001", "s9a002"})
        self.assertTrue(all("Me <" not in email["to"] for email in sent))

    def test_the_briefing_asks_for_promises_and_it_is_a_read(self):
        self.assertIn("commitments_find", agent.SYSTEM_PROMPT)
        self.assertFalse(agent.TOOLS_BY_NAME["commitments_find"]["is_write"])

    def test_a_finder_that_fails_goes_back_as_an_instructive_error(self):
        import anthropic
        import httpx

        model = FakeModel([])

        def broken(**request):
            raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

        model.parse = broken
        swap = mock.patch.object(commitments_tool, "client", model)
        swap.start()
        self.addCleanup(swap.stop)
        agent_model = FakeModel([tool_call("commitments_find", {"reason": "x"}), answer("Sorry.")])
        self.run_agent(agent_model)
        tool_result = agent_model.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(tool_result["is_error"])
        self.assertIn("didn't work this time", tool_result["content"])


if __name__ == "__main__":
    unittest.main()
