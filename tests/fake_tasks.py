"""Made-up to-do lists that stand in for Google Tasks in tests and demos. Every to-do is invented."""
import datetime as dt

from backend.core.errors import ToolError
from backend.services.google_tasks import NO_SUCH_TASK

LISTS = [{"id": "list-home", "name": "Home"}, {"id": "list-work", "name": "Work"}]
# id, list, title, due in this many days from today (None: no due date).
START = [
    ("list-home~t1", "Home", "Buy birthday card for Maya Okafor", 2),
    ("list-home~t2", "Home", "Call the landlord about the sink", None),
    ("list-work~t3", "Work", "Send slides to Theo Lindqvist", 1),
]
TESTS_TODAY = dt.date(2026, 3, 4)
TASKS = {}
DONE = set()
ADDED = []


def due_in(days: int | None, today: dt.date) -> str | None:
    return None if days is None else (today + dt.timedelta(days=days)).isoformat()


def reset(today: dt.date = TESTS_TODAY) -> None:
    TASKS.clear()
    TASKS.update(
        {task_id: {"id": task_id, "list": name, "title": title, "due": due_in(days, today)} for task_id, name, title, days in START}
    )
    DONE.clear()
    ADDED.clear()


reset()


def list_tasks() -> dict:
    return {"lists": list(LISTS), "tasks": [dict(task) for task_id, task in TASKS.items() if task_id not in DONE]}


def get_task(task_id: str) -> dict:
    task = TASKS.get(task_id)
    if task is None or task_id in DONE:
        raise ToolError(NO_SUCH_TASK)
    return {"id": task_id, "title": task["title"], "due": task["due"]}


def add_task(list_id: str, title: str, due: dt.date | None) -> dict:
    name = next(each["name"] for each in LISTS if each["id"] == list_id)
    task = {"id": f"{list_id}~added{len(ADDED) + 1}", "list": name, "title": title, "due": due.isoformat() if due else None}
    TASKS[task["id"]] = task
    ADDED.append(task)
    return task


def update_task(task_id: str, changes: dict) -> None:
    if task_id not in TASKS or task_id in DONE:
        raise ToolError(NO_SUCH_TASK)
    if changes.get("status") == "completed":
        DONE.add(task_id)
    if "title" in changes:
        TASKS[task_id]["title"] = changes["title"]
    if "due" in changes:
        TASKS[task_id]["due"] = changes["due"][:10]
