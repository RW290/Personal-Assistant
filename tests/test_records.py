"""Lists and the money ledger: kept behind a tap, with totals added up by code to the exact cent."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from backend.core import agent
from backend.core import records as records_module
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.people import People
from backend.core.records import Records
from backend.tools import people_tool, records_tool
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)


def change(action, **fields) -> dict:
    blank = {"kind": "", "text": "", "url": "", "person_id": "", "item_id": "", "debt_id": "", "direction": "", "amount": "",
             "what": "", "day": ""}
    return {"action": action, **blank, **fields, "reason": "The user asked."}


class TheStore:
    def new_store(self):
        return Records()

    def setUp(self):
        self.store = self.new_store()

    def test_items(self):
        quote = self.store.add_item("quote", "Ship it on Friday", "p1")
        self.store.add_item("travel", "Lisbon", "")
        self.assertEqual([i["kind"] for i in self.store.list_items()], ["quote", "travel"])
        self.assertIsNone(self.store.list_items()[1]["person_id"])
        self.assertEqual(self.store.get_item(quote["id"])["text"], "Ship it on Friday")
        self.assertTrue(self.store.forget_item(quote["id"]))
        self.assertFalse(self.store.forget_item(quote["id"]))

    def test_totals_match_a_hand_count(self):
        day = dt.date(2026, 3, 1)
        self.store.add_debt("mom", 4250, "i_owe", "Concert", day)
        self.store.add_debt("mom", 1999, "i_owe", "Groceries", day)
        self.store.add_debt("mom", 1000, "they_owe", "Pizza", day)
        paid = self.store.add_debt("mom", 50000, "i_owe", "Rent", day)
        self.store.add_debt("theo", 333, "they_owe", "Coffee", day)
        self.assertTrue(self.store.settle(paid["id"]))
        self.assertFalse(self.store.settle(paid["id"]))
        self.assertEqual(self.store.totals(), {"mom": -(4250 + 1999 - 1000), "theo": 333})


class InMemory(TheStore, unittest.TestCase):
    pass


class Amounts(unittest.TestCase):
    def test_parsing_dollars_into_cents(self):
        self.assertEqual(records_tool.cents("40"), 4000)
        self.assertEqual(records_tool.cents("$1,234.56"), 123456)
        self.assertEqual(records_tool.cents("0.1"), 10)
        for bad in ("0", "-5", "12.345", "ten", "nan", "inf"):
            with self.assertRaises(ValueError):
                records_tool.cents(bad)
        self.assertEqual(records_tool.dollars(123456), "$1,234.56")
        self.assertEqual(records_tool.dollars(5), "$0.05")


class ThroughTheLoop(unittest.TestCase):
    def setUp(self):
        self.people, self.records = People(), Records()
        for target, name, value in (
            (people_tool, "people", self.people), (records_tool, "people", self.people),
            (records_module, "records", self.records), (records_tool, "records", self.records),
            (people_tool, "records", self.records),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.mom = self.people.add("Ana Ferreira", "my mom")

    def run_agent(self, model, queue, request="Note it"):
        return agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=queue)

    def approve(self, queue):
        (item,) = queue.list(status="pending")
        return agent.run_approved(queue.decide(item.id, approve=True), ActionLog())

    def test_a_debt_waits_for_my_tap_and_the_total_is_exact(self):
        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("records_update", change(
            "add_debt", person_id=self.mom["id"], direction="i_owe", amount="42.50", what="Concert tickets",
            day="2026-03-02"))]), queue)
        self.assertEqual(queue.list()[0].summary, "Note: You owe Ana Ferreira $42.50 for Concert tickets")
        self.assertEqual(self.records.list_debts(), [])
        self.assertEqual(self.approve(queue), (True, "Noted it in the ledger."))
        self.records.add_debt(self.mom["id"], 1999, "i_owe", "Groceries", dt.date(2026, 3, 3))

        model = FakeModel([tool_call("records_list", {"kind": "all", "person_id": "", "reason": "Money question."}),
                           answer("You owe Ana $62.49.")])
        self.run_agent(model, ApprovalQueue(), "How much do I owe my mom?")
        result = json.loads(model.requests[1]["messages"][-1]["content"][0]["content"])
        self.assertEqual(result["totals"], [{"person": "Ana Ferreira", "direction": "i_owe", "amount": "$62.49"}])
        self.assertEqual(len(result["open_debts"]), 2)

    def test_settling_and_items(self):
        debt = self.records.add_debt(self.mom["id"], 1000, "they_owe", "Pizza", dt.date(2026, 3, 1))
        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("records_update", change("settle_debt", debt_id=debt["id"]))]), queue)
        self.assertEqual(queue.list()[0].summary, "Mark settled: Ana Ferreira owes you $10.00 for Pizza")
        self.approve(queue)
        self.assertEqual(self.records.totals(), {})

        queue = ApprovalQueue()
        self.run_agent(FakeModel([tool_call("records_update", change(
            "add_item", kind="gift_idea", text="A  film camera", person_id=self.mom["id"]))]), queue)
        self.assertEqual(queue.list()[0].summary, "Keep a gift idea: A film camera (Ana Ferreira)")
        self.approve(queue)
        (item,) = self.records.list_items()
        listed = json.loads(records_tool.list_records(
            records_tool.ListRecordsInput(kind="gift_idea", person_id=self.mom["id"], reason="x"), NEW_YORK, NOW))
        self.assertEqual(listed["items"][0]["person"], "Ana Ferreira")
        self.assertEqual(json.loads(records_tool.list_records(
            records_tool.ListRecordsInput(kind="quote", person_id="", reason="x"), NEW_YORK, NOW))["items"], [])

    def test_mistakes_go_back_as_errors(self):
        for wrong in (
            change("add_debt", person_id="nobody", direction="i_owe", amount="5", day="2026-03-01"),
            change("add_debt", person_id=self.mom["id"], direction="i_owe", amount="5", day="2026-03-09"),
            change("add_debt", person_id=self.mom["id"], direction="i_owe", amount="5.555", day="2026-03-01"),
            change("settle_debt", debt_id="nope"),
            change("forget_item", item_id="nope"),
            change("add_item", kind="", text="x"),
        ):
            queue = ApprovalQueue()
            model = FakeModel([tool_call("records_update", wrong), answer("Sorry.")])
            self.run_agent(model, queue)
            self.assertEqual(queue.list(), [], wrong)
            self.assertTrue(model.requests[1]["messages"][-1]["content"][0].get("is_error"), wrong)

    def test_someone_with_open_debts_cant_be_forgotten(self):
        self.records.add_debt(self.mom["id"], 500, "i_owe", "Lunch", dt.date(2026, 3, 1))
        queue = ApprovalQueue()
        model = FakeModel([tool_call("people_update", {"action": "forget", "name": "", "relation": "", "person_id": self.mom["id"],
                                                        "other_person_id": "", "note": "", "reason": "Asked."}),
                           answer("Settle first.")])
        self.run_agent(model, queue)
        self.assertEqual(queue.list(), [])
        self.assertIn("open debts", model.requests[1]["messages"][-1]["content"][0]["content"])
