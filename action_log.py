"""The action log: every tool call and its reason. In memory for now; Postgres replaces it without touching the loop."""
import datetime as dt
import threading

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


action_log = ActionLog()
