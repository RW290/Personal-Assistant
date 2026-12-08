"""The approval queue: every write waits here until I tap approve. In Postgres when DATABASE_URL is set, else in memory."""
import datetime as dt
import threading
import uuid
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel

from backend.core import db
from backend.core.config import DATABASE_URL

Status = Literal["pending", "approved", "rejected", "done", "failed"]
KEEP_DAYS = 7


class Approval(BaseModel):
    id: str
    summary: str  # written by code from the exact arguments, not by the model
    service: str
    reason: str
    tool: str
    arguments: dict
    tools_used: list[str]
    request: str
    request_id: str
    status: Status
    created_at: dt.datetime
    decided_at: dt.datetime | None = None
    result: str | None = None  # what happened when it ran, once it is done or failed


class NotFound(Exception):
    pass


class AlreadyDecided(Exception):
    pass


class ApprovalQueue:
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def add(
        self, *, summary: str, service: str, reason: str, tool: str, arguments: dict, tools_used: list[str],
        request: str, request_id: str,
    ) -> Approval:
        item = Approval(
            id=uuid.uuid4().hex,
            summary=summary,
            service=service,
            reason=reason,
            tool=tool,
            arguments=arguments,
            tools_used=tools_used,
            request=request,
            request_id=request_id,
            status="pending",
            created_at=dt.datetime.now(dt.timezone.utc),
        )
        with self.lock:
            self.items[item.id] = item
        return item

    def list(self, status: Status | None = None, now: dt.datetime | None = None) -> list[Approval]:
        cutoff = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=KEEP_DAYS)
        with self.lock:
            # A decided item is dropped after 7 days, like the action log. One still waiting stays.
            self.items = {
                key: item for key, item in self.items.items() if item.decided_at is None or item.decided_at > cutoff
            }
            items = [item for item in self.items.values() if status is None or item.status == status]
        return sorted(items, key=lambda item: item.created_at, reverse=True)

    def decide(self, approval_id: str, approve: bool) -> Approval:
        with self.lock:
            item = self.items.get(approval_id)
            if item is None:
                raise NotFound(approval_id)
            if item.status != "pending":
                raise AlreadyDecided(approval_id)
            item.status = "approved" if approve else "rejected"
            item.decided_at = dt.datetime.now(dt.timezone.utc)
            return item

    def finish(self, approval_id: str, ok: bool, result: str) -> Approval:
        with self.lock:
            item = self.items[approval_id]
            item.status = "done" if ok else "failed"
            item.result = result
            return item


class PostgresApprovalQueue:
    def __init__(self, url: str):
        self.url = url
        db.create_tables(url)

    def add(
        self, *, summary: str, service: str, reason: str, tool: str, arguments: dict, tools_used: list[str],
        request: str, request_id: str,
    ) -> Approval:
        item = Approval(
            id=uuid.uuid4().hex,
            summary=summary,
            service=service,
            reason=reason,
            tool=tool,
            arguments=arguments,
            tools_used=tools_used,
            request=request,
            request_id=request_id,
            status="pending",
            created_at=dt.datetime.now(dt.timezone.utc),
        )
        row = {**item.model_dump(), "arguments": Jsonb(arguments), "tools_used": Jsonb(tools_used)}
        with db.connect(self.url) as connection:
            connection.execute(
                """
                INSERT INTO approvals
                    (id, summary, service, reason, tool, arguments, tools_used,
                     request, request_id, status, created_at, decided_at, result)
                VALUES
                    (%(id)s, %(summary)s, %(service)s, %(reason)s, %(tool)s, %(arguments)s, %(tools_used)s,
                     %(request)s, %(request_id)s, %(status)s, %(created_at)s, %(decided_at)s, %(result)s)
                """,
                row,
            )
        return item

    def list(self, status: Status | None = None, now: dt.datetime | None = None) -> list[Approval]:
        cutoff = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=KEEP_DAYS)
        with db.connect(self.url) as connection:
            connection.execute("DELETE FROM approvals WHERE decided_at <= %s", [cutoff])
            if status is None:
                rows = connection.execute("SELECT * FROM approvals ORDER BY created_at DESC").fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM approvals WHERE status = %s ORDER BY created_at DESC", [status]
                ).fetchall()
        return [Approval(**row) for row in rows]

    def decide(self, approval_id: str, approve: bool) -> Approval:
        with db.connect(self.url) as connection:
            # One statement, so two taps at once cannot both find it pending.
            row = connection.execute(
                "UPDATE approvals SET status = %s, decided_at = %s WHERE id = %s AND status = 'pending' RETURNING *",
                ["approved" if approve else "rejected", dt.datetime.now(dt.timezone.utc), approval_id],
            ).fetchone()
            if row is None:
                known = connection.execute("SELECT 1 FROM approvals WHERE id = %s", [approval_id]).fetchone()
                raise (AlreadyDecided if known else NotFound)(approval_id)
        return Approval(**row)

    def finish(self, approval_id: str, ok: bool, result: str) -> Approval:
        with db.connect(self.url) as connection:
            row = connection.execute(
                "UPDATE approvals SET status = %s, result = %s WHERE id = %s RETURNING *",
                ["done" if ok else "failed", result, approval_id],
            ).fetchone()
        return Approval(**row)


approvals = PostgresApprovalQueue(DATABASE_URL) if DATABASE_URL else ApprovalQueue()
