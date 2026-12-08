"""The action log: every tool call and its reason. In Postgres when DATABASE_URL is set, else in memory."""
import datetime as dt
import threading

from psycopg.types.json import Jsonb

from backend.core import db
from backend.core.config import DATABASE_URL

KEEP_DAYS = 7


class ActionLog:
    def __init__(self):
        self.entries = []
        self.lock = threading.Lock()

    def add(
        self,
        *,
        request_id: str,
        request: str,
        tool: str,
        arguments: dict,
        reason: str,
        ok: bool,
        error: str | None,
        duration_ms: int,
        note: str = "",
        what: str = "",
        service: str = "",
        problem: str = "",
        now: dt.datetime | None = None,
    ) -> None:
        now = now or dt.datetime.now(dt.timezone.utc)
        entry = {
            "time": now.isoformat(),
            "request_id": request_id,
            "request": request,
            "tool": tool,
            "arguments": arguments,
            "reason": reason,
            "ok": ok,
            "error": error,
            "duration_ms": duration_ms,
            "note": note,
            "what": what,
            "service": service,
            "problem": problem,
        }
        with self.lock:
            self.entries = self.still_kept(now) + [entry]

    def still_kept(self, now: dt.datetime):
        cutoff = now - dt.timedelta(days=KEEP_DAYS)
        return [entry for entry in self.entries if dt.datetime.fromisoformat(entry["time"]) > cutoff]

    def list(self, now: dt.datetime | None = None):
        with self.lock:
            self.entries = self.still_kept(now or dt.datetime.now(dt.timezone.utc))
            return self.entries[::-1]


class PostgresActionLog:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def add(
        self,
        *,
        request_id: str,
        request: str,
        tool: str,
        arguments: dict,
        reason: str,
        ok: bool,
        error: str | None,
        duration_ms: int,
        note: str = "",
        what: str = "",
        service: str = "",
        problem: str = "",
        now: dt.datetime | None = None,
    ) -> None:
        now = now or dt.datetime.now(dt.timezone.utc)
        with db.connect(self.url) as connection:
            self.drop_old(connection, now)
            connection.execute(
                """
                INSERT INTO actions
                    (time, request_id, request, tool, arguments, reason, ok, error, duration_ms,
                     note, what, service, problem)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [now, request_id, request, tool, Jsonb(arguments), reason, ok, error, duration_ms,
                 note, what, service, problem],
            )

    def drop_old(self, connection, now: dt.datetime) -> None:
        connection.execute("DELETE FROM actions WHERE time <= %s", [now - dt.timedelta(days=KEEP_DAYS)])

    def list(self, now: dt.datetime | None = None):
        with db.connect(self.url) as connection:
            self.drop_old(connection, now or dt.datetime.now(dt.timezone.utc))
            rows = connection.execute(
                """
                SELECT time, request_id, request, tool, arguments, reason, ok, error, duration_ms,
                       note, what, service, problem
                FROM actions ORDER BY id DESC
                """
            ).fetchall()
        return [{**row, "time": row["time"].astimezone(dt.timezone.utc).isoformat()} for row in rows]


action_log = PostgresActionLog(DATABASE_URL) if DATABASE_URL else ActionLog()
