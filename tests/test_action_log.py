"""The action log on its own: what it keeps, the order it gives back, and the 7-day cut-off."""
import datetime as dt
import unittest

from backend.core.action_log import KEEP_DAYS, ActionLog

NOON = dt.datetime(2026, 3, 4, 12, 0, tzinfo=dt.timezone.utc)


def add(log: ActionLog, tool: str, now: dt.datetime) -> None:
    log.add(
        request_id="made-up-request",
        request="What's on Friday?",
        tool=tool,
        arguments={"reason": "A made-up reason."},
        reason="A made-up reason.",
        ok=True,
        error=None,
        duration_ms=12,
        now=now,
    )


class TheActionLog(unittest.TestCase):
    def test_an_entry_holds_everything_about_one_tool_call(self):
        log = ActionLog()
        add(log, "calendar_list_events", NOON)

        (entry,) = log.list(NOON)

        self.assertEqual(
            entry,
            {
                "time": "2026-03-04T12:00:00+00:00",
                "request_id": "made-up-request",
                "request": "What's on Friday?",
                "tool": "calendar_list_events",
                "arguments": {"reason": "A made-up reason."},
                "reason": "A made-up reason.",
                "ok": True,
                "error": None,
                "duration_ms": 12,
                "note": "",
                "what": "",
                "service": "",
                "problem": "",
            },
        )

    def test_the_newest_entry_comes_first(self):
        log = ActionLog()
        add(log, "first", NOON)
        add(log, "second", NOON + dt.timedelta(minutes=1))
        self.assertEqual([entry["tool"] for entry in log.list(NOON + dt.timedelta(minutes=2))], ["second", "first"])

    def test_entries_older_than_seven_days_are_dropped(self):
        self.assertEqual(KEEP_DAYS, 7)
        log = ActionLog()
        add(log, "old", NOON)
        add(log, "recent", NOON + dt.timedelta(days=3))

        almost_a_week = NOON + dt.timedelta(days=7) - dt.timedelta(seconds=1)
        self.assertEqual([entry["tool"] for entry in log.list(almost_a_week)], ["recent", "old"])

        a_week = NOON + dt.timedelta(days=7)
        self.assertEqual([entry["tool"] for entry in log.list(a_week)], ["recent"])
        self.assertEqual(len(log.entries), 1)

    def test_adding_drops_old_entries_too(self):
        log = ActionLog()
        add(log, "old", NOON)
        add(log, "new", NOON + dt.timedelta(days=8))
        self.assertEqual([entry["tool"] for entry in log.entries], ["new"])


if __name__ == "__main__":
    unittest.main()
