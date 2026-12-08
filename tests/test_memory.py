"""Remember and forget: the store, the tool, and the loop and the queue. Every person and fact is made up."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.errors import ToolError
from backend.core.memory import MAX_CHARACTERS, MAX_MEMORIES, Memory, memory
from backend.tools import memory_tool
from backend.tools.memory_tool import MemoryInput
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
MONDAY = dt.datetime(2026, 3, 2, 9, 0, tzinfo=NEW_YORK)
SHELLFISH = "I don't eat shellfish"


def remember(text: str = SHELLFISH) -> dict:
    return {"action": "remember", "text": text, "memory_id": None, "reason": "The user asked to remember it."}


def forget(memory_id: str) -> dict:
    return {"action": "forget", "text": None, "memory_id": memory_id, "reason": "The user asked to forget it."}


def prepared(call: dict) -> dict:
    return memory_tool.prepare(MemoryInput.model_validate(call), NEW_YORK, NOW)


class TheStore(unittest.TestCase):
    def setUp(self):
        self.memory = self.new_store()

    def new_store(self):
        return Memory()

    def test_memories_come_back_oldest_first_with_an_id_and_a_time(self):
        self.memory.add("My sister Maya lives in Chicago", now=MONDAY + dt.timedelta(days=1))
        self.memory.add(SHELLFISH, now=MONDAY)

        first, second = self.memory.list()

        self.assertEqual((first["text"], second["text"]), (SHELLFISH, "My sister Maya lives in Chicago"))
        self.assertEqual(first["time"], MONDAY)
        self.assertRegex(first["id"], r"^[0-9a-f]{8}$")
        self.assertNotEqual(first["id"], second["id"])

    def test_one_memory_is_found_by_its_id(self):
        saved = self.memory.add(SHELLFISH, now=MONDAY)

        self.assertEqual(self.memory.get(saved["id"])["text"], SHELLFISH)
        self.assertIsNone(self.memory.get("00000000"))

    def test_deleting_removes_only_that_one_and_says_whether_it_was_there(self):
        gone = self.memory.add(SHELLFISH, now=MONDAY)
        self.memory.add("My sister Maya lives in Chicago", now=MONDAY)

        self.assertTrue(self.memory.delete(gone["id"]))
        self.assertFalse(self.memory.delete(gone["id"]))
        self.assertEqual([item["text"] for item in self.memory.list()], ["My sister Maya lives in Chicago"])


class TheTool(unittest.TestCase):
    def setUp(self):
        memory.clear()
        self.addCleanup(memory.clear)

    def test_a_fact_is_tidied_and_described_in_its_own_words(self):
        write = prepared(remember("  I don't eat\n shellfish "))

        self.assertEqual(write, {"action": "remember", "text": SHELLFISH})
        self.assertEqual(memory_tool.summarize(write), "Remember: “I don't eat shellfish”")
        self.assertEqual(memory.list(), [])

    def test_forgetting_names_the_memory_that_would_go(self):
        saved = memory.add(SHELLFISH)

        write = prepared(forget(saved["id"]))

        self.assertEqual(write, {"action": "forget", "memory_id": saved["id"], "text": SHELLFISH})
        self.assertEqual(memory_tool.summarize(write), "Forget: “I don't eat shellfish”")
        self.assertEqual(len(memory.list()), 1)

    def test_a_password_or_login_detail_is_never_queued(self):
        for text in ("My bank password is hunter2", "The garage PIN is 4321", "My login for the gym is theo"):
            with self.subTest(text), self.assertRaises(ToolError) as caught:
                prepared(remember(text))
            self.assertIn("never stored", str(caught.exception))

    def test_the_same_fact_twice_is_turned_down(self):
        memory.add(SHELLFISH)

        with self.assertRaises(ToolError) as caught:
            prepared(remember("i don't eat shellfish"))
        self.assertIn("already remembered", str(caught.exception))

    def test_a_full_memory_says_to_forget_something_first(self):
        for number in range(MAX_MEMORIES):
            memory.add(f"Made-up fact {number}")

        with self.assertRaises(ToolError) as caught:
            prepared(remember())
        self.assertIn("Memory is full", str(caught.exception))

    def test_an_id_that_is_not_in_memory_is_an_error_the_model_can_act_on(self):
        with self.assertRaises(ToolError) as caught:
            prepared(forget("0123abcd"))
        self.assertIn("No memory has that id", str(caught.exception))

    def test_arguments_that_do_not_fit_are_turned_down(self):
        for call in (remember(""), remember("x" * (MAX_CHARACTERS + 1)), forget("not-an-id"), {**forget("0123abcd"), "memory_id": None}):
            with self.subTest(call["action"]), self.assertRaises(ValidationError):
                MemoryInput.model_validate(call)

    def test_running_a_forget_for_a_memory_already_gone_fails_in_words(self):
        saved = memory.add(SHELLFISH)
        write = prepared(forget(saved["id"]))
        memory.delete(saved["id"])

        with self.assertRaises(ToolError) as caught:
            memory_tool.update_memory(write)
        self.assertEqual(str(caught.exception), "That memory was already gone, so nothing was deleted.")


class ThroughTheLoopAndTheQueue(unittest.TestCase):
    def setUp(self):
        memory.clear()
        self.addCleanup(memory.clear)
        self.queue, self.actions = ApprovalQueue(), ActionLog()

    def ask(self, request: str, replies: list) -> tuple[dict, FakeModel]:
        model = FakeModel(replies)
        result = agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=self.actions, queue=self.queue)
        return result, model

    def test_remembering_waits_for_a_tap_and_nothing_is_saved(self):
        result, _ = self.ask("Remember that I don't eat shellfish", [tool_call("memory_update", remember())])

        (item,) = self.queue.list()
        self.assertEqual((item.status, item.tool, item.service), ("pending", "memory_update", "Memory"))
        self.assertEqual(item.summary, "Remember: “I don't eat shellfish”")
        self.assertEqual(result["answer"], "Waiting for your tap in the app: Remember: “I don't eat shellfish”.")
        self.assertEqual(memory.list(), [])

    def test_an_approved_memory_is_saved_and_says_exactly_what_was_saved(self):
        self.ask("Remember that I don't eat shellfish", [tool_call("memory_update", remember())])
        (item,) = self.queue.list()

        ok, result = agent.run_approved(item, self.actions)

        self.assertEqual((ok, result), (True, "Saved: “I don't eat shellfish”"))
        self.assertEqual([saved["text"] for saved in memory.list()], [SHELLFISH])

    def test_what_is_remembered_is_sent_with_the_next_request_after_the_cached_part(self):
        saved = memory.add(SHELLFISH, now=MONDAY)

        _, model = self.ask("Where should we eat?", [answer("Somewhere without shellfish.")])

        fixed, dates, remembered = model.requests[0]["system"]
        self.assertEqual(remembered["text"].splitlines()[1], f"- [{saved['id']}] 2026-03-02: I don't eat shellfish")
        self.assertNotIn("cache_control", remembered)
        self.assertNotIn(SHELLFISH, fixed["text"])

    def test_an_approved_forget_deletes_it_and_it_is_no_longer_sent(self):
        saved = memory.add(SHELLFISH, now=MONDAY)
        self.ask("Forget that I don't eat shellfish", [tool_call("memory_update", forget(saved["id"]))])
        (item,) = self.queue.list()
        self.assertEqual(len(memory.list()), 1)

        ok, result = agent.run_approved(item, self.actions)

        self.assertEqual((ok, result), (True, "Forgotten: “I don't eat shellfish”"))
        _, model = self.ask("Where should we eat?", [answer("Anywhere.")])
        self.assertEqual(model.requests[0]["system"][2]["text"], "They have not asked you to remember anything yet.")

    def test_a_password_goes_back_to_the_model_as_an_error_and_nothing_waits(self):
        result, model = self.ask(
            "Remember my bank password is hunter2",
            [tool_call("memory_update", remember("My bank password is hunter2")), answer("I don't store passwords.")],
        )

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertTrue(tool_result["is_error"])
        self.assertEqual(self.queue.list(), [])
        self.assertEqual(result["answer"], "I don't store passwords.")


if __name__ == "__main__":
    unittest.main()
