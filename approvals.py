"""The approval queue: every write waits here until I tap approve. In memory for now; Postgres replaces it later."""
import datetime as dt
import threading
import uuid
from typing import Literal

from pydantic import BaseModel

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


approvals = ApprovalQueue()
