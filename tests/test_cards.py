"""The cards the Ask screen shows under an answer: what the read tools returned, and nothing more."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend import main
from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.tools import calendar_tool, gmail_tool
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
FRIDAY_CALL = {"start_date": "2026-03-06", "end_date": "2026-03-06", "reason": "The user asked about Friday."}
ORDER_SEARCH = {
    "action": "search", "query": "order", "message_id": None, "account": None, "within": "week",
    "reason": "The user asked about an order.",
}
READ_ONE = {
    "action": "read", "query": None, "message_id": "a1f0c3", "account": "shopping", "within": None,
    "reason": "The user asked what the email says.",
}


def run(model: FakeModel, now: dt.datetime = NOW) -> dict:
    return agent.run_agent(
        "A made-up request", NEW_YORK, client=model, now=now, actions=ActionLog(), queue=ApprovalQueue()
    )


class EventCards(unittest.TestCase):
    def test_an_event_card_has_the_title_and_times_and_nothing_else(self):
        result = run(FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Dinner at 7.")]))

        self.assertEqual(
            result["cards"],
            [
                {
                    "kind": "event",
                    "id": result["cards"][0]["id"],
                    "title": "Dinner with Alex Moreau",
                    "start": "2026-03-06T19:00:00-05:00",
                    "end": "2026-03-06T21:00:00-05:00",
                }
            ],
        )

    def test_the_same_event_found_twice_is_shown_once(self):
        result = run(
            FakeModel(
                [
                    tool_call("calendar_list_events", FRIDAY_CALL, "toolu_test_1"),
                    tool_call("calendar_list_events", FRIDAY_CALL, "toolu_test_2"),
                    answer("Dinner at 7."),
                ]
            )
        )

        self.assertEqual(len(result["cards"]), 1)

    def test_a_failed_call_adds_no_cards(self):
        backwards = {**FRIDAY_CALL, "end_date": "2026-03-01"}

        result = run(FakeModel([tool_call("calendar_list_events", backwards), answer("That didn't work.")]))

        self.assertEqual(result["cards"], [])

    def test_no_more_than_twenty_cards(self):
        many = json.dumps(
            {"events": [{"id": str(n), "title": "Made-up", "start": "x", "end": "y"} for n in range(30)]}
        )
        with mock.patch.dict(calendar_tool.CALENDAR_LIST_EVENTS, {"run": lambda *_: many}):
            result = run(FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("A lot.")]))

        self.assertEqual(len(result["cards"]), agent.MAX_CARDS)


class EmailCards(unittest.TestCase):
    def real_now(self) -> dt.datetime:
        return dt.datetime.now(NEW_YORK)

    def test_a_search_gives_one_card_per_email_without_the_body(self):
        result = run(FakeModel([tool_call("gmail_search", ORDER_SEARCH), answer("It shipped.")]), self.real_now())

        self.assertEqual([card["id"] for card in result["cards"]], ["a1f0c3", "a1f0c4"])
        self.assertEqual(
            set(result["cards"][0]), {"kind", "id", "account", "from", "subject", "date", "snippet"}
        )
        self.assertEqual(result["cards"][0]["subject"], "Your order has shipped")

    def test_reading_an_email_already_found_does_not_add_a_second_card(self):
        result = run(
            FakeModel(
                [
                    tool_call("gmail_search", ORDER_SEARCH, "toolu_test_1"),
                    tool_call("gmail_search", READ_ONE, "toolu_test_2"),
                    answer("It shipped."),
                ]
            ),
            self.real_now(),
        )

        self.assertEqual([card["id"] for card in result["cards"]], ["a1f0c3", "a1f0c4"])

    def test_reading_one_email_gives_its_card_and_never_its_body(self):
        result = run(FakeModel([tool_call("gmail_search", READ_ONE), answer("It shipped.")]), self.real_now())

        self.assertEqual(len(result["cards"]), 1)
        self.assertNotIn("body", result["cards"][0])
        self.assertNotIn("to", result["cards"][0])


class OnTheAskRoute(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()
        self.addCleanup(main.conversation.clear)

    def test_the_answer_comes_with_its_cards_and_the_kept_conversation_has_none(self):
        today = dt.date.today()
        call = {
            "start_date": today.isoformat(),
            "end_date": (today + dt.timedelta(days=14)).isoformat(),
            "reason": "The user asked what is coming up.",
        }
        model = FakeModel([tool_call("calendar_list_events", call), answer("A few things.")])

        with mock.patch.object(agent, "claude", model):
            body = self.server.post("/ask", json={"text": "What's coming up?"}, headers=SIGNED_IN).json()

        self.assertTrue(body["cards"])
        self.assertEqual({card["kind"] for card in body["cards"]}, {"event"})
        kept = self.server.get("/api/conversation", headers=SIGNED_IN).json()
        self.assertEqual(set(kept[0]), {"id", "asked", "title", "message", "waiting"})


if __name__ == "__main__":
    unittest.main()
