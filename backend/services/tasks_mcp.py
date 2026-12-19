"""My to-do lists through Google's Tasks MCP server: the same functions as google_tasks, so the tools don't change."""
import datetime as dt

from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_mcp
from backend.services.google_tasks import MAX_LISTS, MAX_TASKS, NO_SUCH_TASK, NOT_CONNECTED, SIGN_IN_AGAIN


def call(tool: str, arguments: dict, failed: str) -> dict:
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET and config.GOOGLE_REFRESH_TOKEN):
        raise ToolError(NOT_CONNECTED)
    try:
        return google_mcp.call("tasks", tool, arguments, config.GOOGLE_REFRESH_TOKEN, SIGN_IN_AGAIN, failed)
    except LookupError as error:
        raise ToolError(NO_SUCH_TASK) from error


def due_date(item: dict) -> str | None:
    return item.get("scheduledDate") or item.get("deadlineDate") or None


def list_tasks() -> dict:
    found = call("list_task_lists", {"pageSize": MAX_LISTS}, "the lists couldn't be read")
    lists = [{"id": item["id"], "name": item.get("title") or "(no name)"} for item in found.get("taskLists", [])]
    names = {each["id"]: each["name"] for each in lists}
    tasks = []
    for each in lists:
        page = call("list_tasks", {"filter": {"taskListId": each["id"], "state": "UNCOMPLETED"}, "pageSize": MAX_TASKS},
                    "the to-dos couldn't be read")
        tasks += [
            {"id": item["id"], "list": names.get(item.get("taskListId"), each["name"]),
             "title": item.get("title") or "(no title)", "due": due_date(item)}
            for item in page.get("tasks", [])
            if not item.get("completed") and not item.get("deleted") and (item.get("title") or "").strip()
        ]
    return {"lists": lists, "tasks": tasks}


def get_task(task_id: str) -> dict:
    item = call("get_task", {"taskId": task_id}, "the to-do couldn't be read")
    if not item.get("id") or item.get("completed") or item.get("deleted"):
        raise ToolError(NO_SUCH_TASK)
    return {"id": item["id"], "title": item.get("title") or "(no title)", "due": due_date(item)}


def add_task(list_id: str, title: str, due: dt.date | None) -> dict:
    arguments = {"title": title, "taskListId": list_id}
    if due:
        arguments["scheduledDate"] = due.isoformat()
    made = call("create_task", arguments, "the to-do may not have been added")
    return {"id": made.get("id", ""), "title": title, "due": due.isoformat() if due else None}


def update_task(task_id: str, changes: dict) -> None:
    if changes.get("status") == "completed":
        call("complete_task", {"taskId": task_id}, "the to-do may not have been marked done")
        return
    arguments = {"taskId": task_id}
    if changes.get("title"):
        arguments["title"] = changes["title"]
    if changes.get("due"):
        arguments["scheduledDate"] = changes["due"][:10]
    call("update_task", arguments, "the to-do may not have been changed")
