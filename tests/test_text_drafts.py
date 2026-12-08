"""The text draft tool. Nothing is ever sent: a draft waits for my tap, which opens Messages."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)


def text(to_name="Maya", to_phone="", body="Running 10 min late, save me a seat!") -> dict:
    return {"to_name": to_name, "to_phone": to_phone, "text": body, "reason": "The user asked me to text Maya."}


def run(model: FakeModel, queue: ApprovalQueue) -> dict:
    return agent.run_agent("Text Maya I'm late", NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=queue)


class TextDrafts(unittest.TestCase):
    def test_a_text_waits_for_my_tap_and_is_never_sent(self):
        queue = ApprovalQueue()
        result = run(FakeModel([tool_call("messages_draft", text(to_phone="+1 (919) 555-0142"))]), queue)
        (item,) = queue.list(status="pending")
        self.assertEqual(result["waiting"], [item.id])
        self.assertEqual(item.summary, "Text to Maya: “Running 10 min late, save me a seat!”")
        self.assertEqual(item.arguments["to_phone"], "+19195550142")
        self.assertEqual(item.service, "Messages")
        ok, said = agent.run_approved(queue.decide(item.id, approve=True), ActionLog())
        self.assertTrue(ok)
        self.assertIn("Messages", said)

    def test_a_long_text_is_cut_in_the_summary_only(self):
        queue = ApprovalQueue()
        run(FakeModel([tool_call("messages_draft", text(body="word " * 40))]), queue)
        (item,) = queue.list(status="pending")
        self.assertTrue(item.summary.endswith("…”"))
        self.assertEqual(len(item.arguments["text"]), len(("word " * 40).strip()))

    def test_bad_drafts_go_back_as_errors(self):
        for arguments, words in [
            (text(body="Late — sorry"), "em dashes"),
            (text(to_phone="Maya's cell"), "phone number"),
            (text(body=" "), "text is empty"),
        ]:
            queue = ApprovalQueue()
            model = FakeModel([tool_call("messages_draft", arguments), answer("Sorry.")])
            run(model, queue)
            (tool_result,) = model.requests[1]["messages"][-1]["content"]
            self.assertTrue(tool_result["is_error"], words)
            self.assertIn(words, tool_result["content"])
            self.assertEqual(queue.list(), [])


if __name__ == "__main__":
    unittest.main()
