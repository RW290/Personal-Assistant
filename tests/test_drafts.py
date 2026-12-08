"""The email draft tool, on the made-up inbox. Nothing is ever sent: a draft waits for my tap, which opens my mail app."""
import datetime as dt
import json
import unittest
from zoneinfo import ZoneInfo

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")


def draft(to="priya@brightworks.example", subject="Re: Notes from the project check-in", body=None, reply_to_id="b2e7d1",
          account="work") -> dict:
    body = body if body is not None else "Hi Priya,\n\nMonday at 9:30 works.\n\nThanks,\nSam"
    return {"account": account, "to": to, "subject": subject, "body": body, "reply_to_id": reply_to_id,
            "reason": "The user asked me to reply to Priya."}


def run(request: str, model: FakeModel, queue: ApprovalQueue) -> dict:
    return agent.run_agent(request, NEW_YORK, client=model, now=dt.datetime.now(NEW_YORK), actions=ActionLog(), queue=queue)


class Drafts(unittest.TestCase):
    def test_a_reply_waits_for_my_tap_and_is_never_sent(self):
        queue = ApprovalQueue()
        model = FakeModel([tool_call("gmail_draft", draft())])

        result = run("Reply to Priya that Monday works", model, queue)

        (item,) = queue.list(status="pending")
        self.assertEqual(result["waiting"], [item.id])
        self.assertEqual(item.summary, "Email draft to priya@brightworks.example: “Re: Notes from the project check-in”")
        self.assertEqual(item.arguments["to"], ["priya@brightworks.example"])
        self.assertEqual(item.arguments["replying_to"], "Notes from the project check-in")
        self.assertIn("Monday at 9:30 works.", item.arguments["body"])
        ok, said = agent.run_approved(queue.decide(item.id, approve=True), ActionLog())
        self.assertTrue(ok)
        self.assertIn("ready for you to send", said)

    def test_a_reply_to_someone_other_than_the_sender_goes_back_as_an_error(self):
        queue = ApprovalQueue()
        model = FakeModel([tool_call("gmail_draft", draft(to="someone@elsewhere.example")), answer("Fixed.")])

        run("Reply to Priya", model, queue)

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertTrue(tool_result["is_error"])
        self.assertIn("priya@brightworks.example", tool_result["content"])
        self.assertEqual(queue.list(), [])

    def test_em_dashes_and_bad_addresses_are_sent_back(self):
        for arguments, words in [
            (draft(body="Hi Priya — Monday works."), "em dashes"),
            (draft(to="Priya", reply_to_id=""), "email addresses"),
            (draft(to=",".join(f"p{n}@x.example" for n in range(6)), reply_to_id=""), "at most 5"),
            (draft(account="shopping", reply_to_id="b2e7d1"), "no email with that id"),
        ]:
            queue = ApprovalQueue()
            model = FakeModel([tool_call("gmail_draft", arguments), answer("Sorry.")])
            run("Write to Priya", model, queue)
            (tool_result,) = model.requests[1]["messages"][-1]["content"]
            self.assertTrue(tool_result["is_error"], words)
            self.assertIn(words, tool_result["content"])
            self.assertEqual(queue.list(), [])

    def test_an_empty_body_is_bad_arguments(self):
        model = FakeModel([tool_call("gmail_draft", draft(body="  ")), answer("Sorry.")])
        run("Write to Priya", model, ApprovalQueue())
        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertIn("body is empty", tool_result["content"])

    def test_a_new_email_needs_no_reply_id(self):
        queue = ApprovalQueue()
        arguments = draft(to="Theo <theo@brightworks.example>", subject="Slides", body="Hey Theo,\n\nSlides by Wednesday.\n\nSam",
                          reply_to_id="")
        run("Tell Theo the slides come Wednesday", FakeModel([tool_call("gmail_draft", arguments)]), queue)
        (item,) = queue.list(status="pending")
        self.assertEqual((item.arguments["to"], item.arguments["replying_to"]), (["theo@brightworks.example"], ""))
        self.assertEqual(item.service, "Gmail")

    def test_sent_mail_search_finds_only_what_I_sent(self):
        search = {"action": "search", "query": "in:sent", "message_id": None, "account": "work", "within": None,
                  "reason": "To see how the user writes."}
        model = FakeModel([tool_call("gmail_search", search), answer("Got it.")])
        run("Draft a reply to Priya", model, ApprovalQueue())
        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        senders = {email["from"] for email in json.loads(tool_result["content"])["emails"]}
        self.assertEqual(senders, {"Me <me@work.example>"})


if __name__ == "__main__":
    unittest.main()
