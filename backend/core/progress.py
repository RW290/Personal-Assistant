"""What a request from the web app is doing right now, so the Ask screen can show it. Only short step names, never content."""
import re
import threading
import time

KEEP_SECONDS = 120
PROGRESS_ID = re.compile(r"[0-9a-f]{8,32}")

_steps = {}
_lock = threading.Lock()


def set_step(progress_id: str | None, step: str) -> None:
    if not progress_id:
        return
    now = time.monotonic()
    with _lock:
        for old in [key for key, value in _steps.items() if now - value[1] > KEEP_SECONDS]:
            del _steps[old]
        _steps[progress_id] = (step, now)


def get_step(progress_id: str) -> str | None:
    with _lock:
        found = _steps.get(progress_id)
    return found[0] if found else None


def finish(progress_id: str | None) -> None:
    with _lock:
        _steps.pop(progress_id, None)
