"""The Postgres queue and log, against a real database. Skipped unless TEST_DATABASE_URL names one ending in _test."""
import datetime as dt
import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main, webapp
from backend.core import agent, approvals, db, safety
from backend.core.action_log import ActionLog, PostgresActionLog
from backend.core.approvals import AlreadyDecided, NotFound, PostgresApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.conversation import PostgresConversation
from backend.core.memory import PostgresMemory
from backend.core.people import PostgresPeople
from backend.core.records import PostgresRecords
from backend.core.replies import PostgresReplies
from backend.core.values import PostgresValues
from tests import fake_calendar, test_conversation, test_memory, test_people, test_records, test_values
from tests.fake_model import FakeModel, tool_call

URL = os.environ.get("TEST_DATABASE_URL", "")
IS_A_TEST_DATABASE = URL.split("?")[0].endswith("_test")
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
NOON = dt.datetime(2026, 3, 4, 12, 0, tzinfo=dt.timezone.utc)


def add(queue, summary: str = "Add “Lunch with Theo Lindqvist” to your calendar"):
    return queue.add(
        summary=summary,
        service="Google Calendar",
        reason="A made-up reason.",
        tool="calendar_add_event",
        arguments={"title": "Lunch with Theo Lindqvist", "duration_minutes": 60},
        tools_used=["calendar_list_events"],
        request="Add lunch with Theo",
        request_id="made-up-request",
    )


def log_a_call(log, tool: str, now: dt.datetime) -> None:
    log.add(
        request_id="made-up-request",
        request="What's on Friday?",
        tool=tool,
        arguments={"start_date": "2026-03-06", "reason": "A made-up reason."},
        reason="A made-up reason.",
        ok=False,
        error="tool_error",
        duration_ms=12,
        what="Looked at your calendar for Fri, Mar 6",
        service="Google Calendar",
        problem="A made-up problem.",
        now=now,
    )


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class OnPostgres(unittest.TestCase):
    def setUp(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS approvals, actions, conversation, conversations, memories, replies")
        self.queue, self.log = PostgresApprovalQueue(URL), PostgresActionLog(URL)


class TheQueueOnPostgres(OnPostgres):
    def test_an_item_is_still_there_after_a_restart_exactly_as_it_was_added(self):
        item = add(self.queue)

        after_a_restart = PostgresApprovalQueue(URL)

        self.assertEqual(after_a_restart.list(), [item])
        self.assertEqual(item.status, "pending")

    def test_items_are_listed_newest_first_and_can_be_picked_by_status(self):
        first, second = add(self.queue, "first"), add(self.queue, "second")
        self.queue.decide(first.id, approve=False)

        self.assertEqual([item.summary for item in self.queue.list()], ["second", "first"])
        self.assertEqual([item.summary for item in self.queue.list("pending")], ["second"])
        self.assertEqual([item.summary for item in self.queue.list("rejected")], ["first"])

    def test_an_item_can_be_decided_only_once_even_from_another_copy_of_the_server(self):
        item = add(self.queue)
        another_copy = PostgresApprovalQueue(URL)

        decided = self.queue.decide(item.id, approve=False)

        self.assertEqual(decided.status, "rejected")
        self.assertIsNotNone(decided.decided_at)
        with self.assertRaises(AlreadyDecided):
            another_copy.decide(item.id, approve=True)
        with self.assertRaises(NotFound):
            self.queue.decide("no-such-id", approve=True)

    def test_finishing_records_how_the_write_went(self):
        item = add(self.queue)
        self.queue.decide(item.id, approve=True)

        done = self.queue.finish(item.id, ok=False, result="Google said no.")

        self.assertEqual((done.status, done.result), ("failed", "Google said no."))
        self.assertEqual(self.queue.list("failed"), [done])

    def test_a_decided_item_is_dropped_after_a_week_and_a_waiting_one_is_kept(self):
        decided, waiting = add(self.queue, "decided"), add(self.queue, "waiting")
        self.queue.decide(decided.id, approve=False)

        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=8)

        self.assertEqual([item.summary for item in self.queue.list(now=later)], ["waiting"])
        self.assertEqual([item.summary for item in PostgresApprovalQueue(URL).list()], ["waiting"])


class TheActionLogOnPostgres(OnPostgres):
    def test_an_entry_comes_back_the_same_as_from_the_log_in_memory(self):
        in_memory = ActionLog()
        log_a_call(in_memory, "calendar_list_events", NOON)
        log_a_call(self.log, "calendar_list_events", NOON)

        self.assertEqual(PostgresActionLog(URL).list(NOON), in_memory.list(NOON))

    def test_the_newest_entry_comes_first(self):
        log_a_call(self.log, "first", NOON)
        log_a_call(self.log, "second", NOON + dt.timedelta(minutes=1))

        newest_first = self.log.list(NOON + dt.timedelta(minutes=2))

        self.assertEqual([entry["tool"] for entry in newest_first], ["second", "first"])

    def test_entries_older_than_seven_days_are_dropped(self):
        log_a_call(self.log, "old", NOON)
        log_a_call(self.log, "recent", NOON + dt.timedelta(days=3))

        almost_a_week = NOON + dt.timedelta(days=7) - dt.timedelta(seconds=1)
        self.assertEqual([entry["tool"] for entry in self.log.list(almost_a_week)], ["recent", "old"])

        a_week = NOON + dt.timedelta(days=7)
        self.assertEqual([entry["tool"] for entry in self.log.list(a_week)], ["recent"])

    def test_adding_drops_old_entries_too(self):
        log_a_call(self.log, "old", NOON)
        log_a_call(self.log, "new", NOON + dt.timedelta(days=8))

        with db.connect(URL) as connection:
            kept = connection.execute("SELECT tool FROM actions").fetchall()

        self.assertEqual(kept, [{"tool": "new"}])


class TheRoutesOnPostgres(OnPostgres):
    def setUp(self):
        super().setUp()
        self.server = TestClient(main.app)
        main.conversation.clear()
        for target, name, value in (
            (approvals, "approvals", self.queue),
            (agent, "approvals", self.queue),
            (webapp, "approvals", self.queue),
            (agent, "action_log", self.log),
            (webapp, "action_log", self.log),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.addCleanup(fake_calendar.ADDED.clear)

    def test_a_write_waits_in_the_database_runs_once_after_a_tap_and_is_logged_twice(self):
        day = dt.date.today() + dt.timedelta(days=2)
        call = {
            "title": "Dinner with Alex Moreau",
            "date": day.isoformat(),
            "start_time": "19:00:00",
            "duration_minutes": 60,
            "time_zone": None,
            "reason": "The user asked to add dinner with Alex.",
        }
        with mock.patch.object(agent, "claude", FakeModel([tool_call("calendar_add_event", call)])):
            asked = self.server.post("/ask", json={"text": "Add dinner with Alex"}, headers=SIGNED_IN).json()

        (waiting,) = self.server.get("/api/approvals?status=pending", headers=SIGNED_IN).json()
        self.assertEqual(asked["waiting"], [waiting["id"]])
        self.assertEqual(fake_calendar.ADDED, [])

        done = self.server.post(f"/api/approvals/{waiting['id']}/approve", headers=SIGNED_IN).json()
        again = self.server.post(f"/api/approvals/{waiting['id']}/approve", headers=SIGNED_IN)

        self.assertEqual(done["status"], "done")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(len(fake_calendar.ADDED), 1)
        notes = [entry["note"] for entry in self.server.get("/api/actions", headers=SIGNED_IN).json()]
        self.assertEqual(notes, ["ran after I approved it", "waiting for my approval"])


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class TheConversationOnPostgres(test_conversation.TheStore):
    def new_store(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS approvals, actions, conversation, conversations, memories, replies")
        return PostgresConversation(URL)


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class TheMemoryOnPostgres(test_memory.TheStore):
    def new_store(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS approvals, actions, conversation, conversations, memories, replies")
        return PostgresMemory(URL)

    def test_an_embedding_is_kept_next_to_its_memory_and_goes_when_the_memory_does(self):
        saved = self.memory.add("I don't eat shellfish")
        self.assertIsNone(self.memory.get(saved["id"])["embedding"])

        self.memory.set_embedding(saved["id"], [0.25, -0.5, 1.0])

        self.assertEqual(self.memory.get(saved["id"])["embedding"], [0.25, -0.5, 1.0])
        self.memory.delete(saved["id"])
        with db.connect(URL) as connection:
            self.assertEqual(connection.execute("SELECT count(*) AS rows FROM memories").fetchone()["rows"], 0)

    def test_a_memories_table_made_before_embeddings_gets_the_new_column(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE memories")
            connection.execute("CREATE TABLE memories (id text PRIMARY KEY, time timestamptz NOT NULL, text text NOT NULL)")
            connection.execute("INSERT INTO memories VALUES ('0a1b2c3d', now(), 'I run on Tuesday mornings')")

        (kept,) = PostgresMemory(URL).list()

        self.assertEqual((kept["text"], kept["embedding"]), ("I run on Tuesday mornings", None))


if __name__ == "__main__":
    unittest.main()


class TheRepliesOnPostgres(OnPostgres):
    def test_a_reply_is_read_out_once_even_from_another_copy_of_the_server(self):
        queue = PostgresReplies(URL)
        queue.add("\u2713 Done", "first", NOON)
        queue.add("\u2713 Done", "second", NOON + dt.timedelta(minutes=1))

        self.assertEqual([reply["message"] for reply in PostgresReplies(URL).take_unheard(NOON)], ["first", "second"])
        self.assertEqual(queue.take_unheard(NOON), [])
        self.assertEqual([reply["message"] for reply in queue.list(NOON)], ["second", "first"])

    def test_replies_older_than_a_week_are_dropped(self):
        queue = PostgresReplies(URL)
        queue.add("\u2713 Done", "old", NOON)

        self.assertEqual(queue.list(NOON + dt.timedelta(days=7)), [])


class PinnedOnPostgres(OnPostgres):
    def test_a_pin_survives_a_restart(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS memories")
        store = PostgresMemory(URL)
        item = store.add("A made-up fact", NOON)

        self.assertIs(store.set_pinned(item["id"], True), True)

        (again,) = PostgresMemory(URL).list()
        self.assertIs(again["pinned"], True)
        self.assertIs(store.set_pinned("no-such", True), False)


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class ThePeopleOnPostgres(test_people.TheStore, unittest.TestCase):
    def new_store(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS people_notes, people_links, people")
        return PostgresPeople(URL)


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class TheLockOnPostgres(unittest.TestCase):
    def test_the_lock_survives_a_restart_and_the_database_holds_only_scrambled_notes(self):
        import os
        from backend.core.vault import PostgresSetupStore, Vault, new_salt

        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS vault, people_notes, people_links, people")
        secret = os.urandom(32)
        store, people_store = PostgresSetupStore(URL), PostgresPeople(URL)
        first = Vault(store)
        first.set_up(secret, "cred-1", new_salt())
        maya = people_store.add("Maya Okafor", "my sister")
        people_store.add_note(maya["id"], first.seal("A made-up private note"))

        again = Vault(PostgresSetupStore(URL))
        (kept,) = PostgresPeople(URL).list_notes()
        self.assertIsNone(again.read(kept["sealed"]))
        again.unlock(prf_secret=secret)
        self.assertEqual(again.read(kept["sealed"]), "A made-up private note")
        with db.connect(URL) as connection:
            dump = str(connection.execute("SELECT * FROM vault").fetchall() + connection.execute("SELECT * FROM people_notes").fetchall())
        self.assertNotIn("made-up private note", dump)
        people_store.forget(maya["id"])
        self.assertEqual(PostgresPeople(URL).list_notes(), [])


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class ReflectionsOnPostgres(unittest.TestCase):
    def test_a_reflection_is_kept_only_scrambled_and_can_be_forgotten(self):
        from backend.core.reflections import PostgresReflections
        from backend.core.vault import MemorySetupStore, Vault, new_salt

        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS reflections")
        lock = Vault(MemorySetupStore())
        lock.set_up(os.urandom(32), "cred-1", new_salt())
        saved = PostgresReflections(URL).add(lock.seal("A made-up day at the lake"))
        (kept,) = PostgresReflections(URL).list()
        self.assertEqual(lock.read(kept["sealed"]), "A made-up day at the lake")
        with db.connect(URL) as connection:
            self.assertNotIn("lake", str(connection.execute("SELECT * FROM reflections").fetchall()))
        self.assertTrue(PostgresReflections(URL).delete(saved["id"]))
        self.assertEqual(PostgresReflections(URL).list(), [])


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class LangGraphOnPostgres(unittest.TestCase):
    def test_a_paused_write_is_resumed_by_a_new_graph_after_a_restart(self):
        from zoneinfo import ZoneInfo

        from backend.langgraph_agent import graph
        from tests.fake_model import FakeModel, tool_call

        fake_calendar.reset()
        self.addCleanup(fake_calendar.reset)
        tz = ZoneInfo("America/New_York")
        now = dt.datetime(2026, 3, 4, 14, 30, tzinfo=tz)
        dinner = {"title": "Dinner with Sam", "date": "2026-03-06", "start_time": "19:00", "duration_minutes": 90,
                  "time_zone": None, "user_confirmed": True, "reason": "Asked."}
        with graph.postgres_checkpointer(URL) as saver:
            saver.setup()
            paused = graph.run_agent("Add dinner", tz, client=FakeModel([tool_call("calendar_add_event", dinner)]),
                                     now=now, checkpointer=saver)
        with graph.postgres_checkpointer(URL) as saver:
            fresh = graph.build(FakeModel([]), tz, now, checkpointer=saver)
            self.assertEqual(graph.decide({"graph": fresh, "thread": paused["thread"]}, approve=True), "Added to your calendar.")


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class PushSubscriptionsOnPostgres(unittest.TestCase):
    def test_a_phone_is_kept_once_and_survives_a_restart(self):
        from backend.core.push import MAX_SUBSCRIPTIONS, PostgresSubscriptions

        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS push_subscriptions")
        saved = PostgresSubscriptions(URL)
        saved.add("https://web.push.apple.com/a", "p1", "a1")
        saved.add("https://web.push.apple.com/a", "p2", "a2")

        [phone] = PostgresSubscriptions(URL).list()
        self.assertEqual((phone["p256dh"], phone["auth"]), ("p2", "a2"))
        for number in range(MAX_SUBSCRIPTIONS + 2):
            saved.add(f"https://web.push.apple.com/{number}", "p", "a")
        self.assertEqual(len(saved.list()), MAX_SUBSCRIPTIONS)
        saved.remove("https://web.push.apple.com/0")
        self.assertNotIn("https://web.push.apple.com/0", [item["endpoint"] for item in saved.list()])


class TheBrakesOnPostgres(OnPostgres):
    def setUp(self):
        super().setUp()
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS settings, spending")
        self.brakes = safety.PostgresSafety(URL)

    def test_changes_start_on_and_the_switch_survives_a_restart(self):
        self.assertTrue(self.brakes.writes_on())
        self.brakes.set_writes(False)
        self.assertFalse(safety.PostgresSafety(URL).writes_on())
        self.brakes.set_writes(True)
        self.assertTrue(self.brakes.writes_on())

    def test_spending_adds_up_by_month(self):
        self.brakes.add_spend("2026-12", 0.25)
        self.brakes.add_spend("2026-12", 0.5)
        self.assertAlmostEqual(self.brakes.spent_in("2026-12"), 0.75)
        self.assertEqual(self.brakes.spent_in("2027-01"), 0.0)


class PeopleVectorsOnPostgres(OnPostgres):
    def setUp(self):
        super().setUp()
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS people_notes, people_links, people")
        self.store = PostgresPeople(URL)

    def test_a_vector_is_kept_and_a_change_clears_it(self):
        maya = self.store.add("Maya Okafor", "my sister")
        note = self.store.add_note(maya["id"], "sealed")
        self.store.set_embedding(maya["id"], [0.5, 0.25])
        self.store.set_note_embedding(note["id"], [1.0, 0.0])

        self.assertEqual(self.store.get(maya["id"])["embedding"], [0.5, 0.25])
        self.assertEqual(self.store.list_notes()[0]["embedding"], [1.0, 0.0])
        self.store.change(maya["id"], "Maya Okafor", "my older sister")
        self.assertIsNone(self.store.get(maya["id"])["embedding"])


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class TheRecordsOnPostgres(test_records.TheStore, unittest.TestCase):
    def new_store(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS items, ledger")
        return PostgresRecords(URL)


@unittest.skipUnless(IS_A_TEST_DATABASE, "TEST_DATABASE_URL is not set to a database whose name ends in _test")
class TheValuesOnPostgres(test_values.TheStore, unittest.TestCase):
    def new_store(self):
        with db.connect(URL) as connection:
            connection.execute("DROP TABLE IF EXISTS value_entries")
        return PostgresValues(URL)
