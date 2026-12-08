"""My Google to-do lists: reads the open tasks in every list, and adds, changes or completes one after I approve it."""
import datetime as dt

import httpx

from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_auth

BASE_URL = "https://tasks.googleapis.com/tasks/v1"
MAX_LISTS = 20
MAX_TASKS = 100

NOT_CONNECTED = (
    "Google Tasks isn't connected: the server has no Google sign-in yet. Calling the tool again won't "
    "help: tell the user to run scripts/google_signin.py and save the three Google values."
)
NOT_ALLOWED = (
    "Google refused: this sign-in wasn't given the to-do list permission yet. Calling the tool again won't "
    "help: tell the user to run scripts/google_signin.py again, allow Google Tasks, and save the new refresh token."
)
SIGN_IN_AGAIN = (
    "Google sign-in has expired or was revoked, so the to-do lists can't be reached. Calling the tool again "
    "won't help: the user has to run scripts/google_signin.py again and save the new refresh token."
)
NO_SUCH_TASK = (
    "That to-do isn't there any more: it may have been completed or deleted, or the id is wrong. Nothing "
    "was changed. Read the to-do lists again to get its current id."
)


def call(method: str, path: str, unreachable: str, **request) -> httpx.Response:
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET and config.GOOGLE_REFRESH_TOKEN):
        raise ToolError(NOT_CONNECTED)
    try:
        token = google_auth.access_token(
            config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET, config.GOOGLE_REFRESH_TOKEN
        )
    except ToolError as error:
        if str(error) == google_auth.SIGN_IN_AGAIN:
            raise ToolError(SIGN_IN_AGAIN) from error
        raise
    try:
        response = google_auth.http.request(
            method, BASE_URL + path, headers={"Authorization": f"Bearer {token}"}, **request
        )
    except httpx.HTTPError as error:
        raise ToolError(unreachable) from error

    if response.status_code == 401:
        google_auth.forget_access_token()
        raise ToolError(SIGN_IN_AGAIN)
    if response.status_code == 403:
        raise ToolError(NOT_ALLOWED)
    if response.status_code in (404, 410):
        raise ToolError(NO_SUCH_TASK)
    return response


def task_id(list_id: str, item_id: str) -> str:
    return f"{list_id}~{item_id}"


def split_id(full_id: str) -> tuple[str, str]:
    list_id, _, item_id = full_id.partition("~")
    if not list_id or not item_id:
        raise ToolError(NO_SUCH_TASK)
    return list_id, item_id


def due_date(item: dict) -> str | None:
    # Google keeps only the day of a due date, written as midnight UTC.
    return item["due"][:10] if item.get("due") else None


def list_tasks() -> dict:
    reading = "Couldn't reach Google Tasks. Try once more, then tell the user."
    response = call("GET", "/users/@me/lists", reading, params={"maxResults": str(MAX_LISTS)})
    if response.status_code != 200:
        raise ToolError(f"Google Tasks returned an error ({response.status_code}), so the lists couldn't be read.")
    lists = [{"id": item["id"], "name": item.get("title") or "(no name)"} for item in response.json().get("items", [])]

    tasks = []
    for each in lists:
        response = call(
            "GET",
            f"/lists/{each['id']}/tasks",
            reading,
            params={"showCompleted": "false", "showHidden": "false", "maxResults": str(MAX_TASKS)},
        )
        if response.status_code != 200:
            raise ToolError(f"Google Tasks returned an error ({response.status_code}), so the to-dos couldn't be read.")
        tasks += [
            {"id": task_id(each["id"], item["id"]), "list": each["name"], "title": item.get("title") or "(no title)",
             "due": due_date(item)}
            for item in response.json().get("items", [])
            if item.get("status") != "completed" and (item.get("title") or "").strip()
        ]
    return {"lists": lists, "tasks": tasks}


def get_task(full_id: str) -> dict:
    list_id, item_id = split_id(full_id)
    response = call("GET", f"/lists/{list_id}/tasks/{item_id}", "Couldn't reach Google Tasks. Try once more.")
    if response.status_code != 200:
        raise ToolError(f"Google Tasks returned an error ({response.status_code}), so the to-do couldn't be read.")
    item = response.json()
    if item.get("status") == "completed" or item.get("deleted"):
        raise ToolError(NO_SUCH_TASK)
    return {"id": full_id, "title": item.get("title") or "(no title)", "due": due_date(item)}


def as_due(day: dt.date | None) -> str | None:
    return f"{day.isoformat()}T00:00:00.000Z" if day else None


def add_task(list_id: str, title: str, due: dt.date | None) -> dict:
    body = {"title": title}
    if due:
        body["due"] = as_due(due)
    response = call(
        "POST", f"/lists/{list_id}/tasks", "Couldn't reach Google Tasks, so the to-do may not have been added.", json=body
    )
    if response.status_code != 200:
        raise ToolError(f"Google Tasks returned an error ({response.status_code}), so the to-do was not added.")
    return {"id": task_id(list_id, response.json()["id"]), "title": title, "due": due.isoformat() if due else None}


def update_task(full_id: str, changes: dict) -> None:
    list_id, item_id = split_id(full_id)
    response = call(
        "PATCH",
        f"/lists/{list_id}/tasks/{item_id}",
        "Couldn't reach Google Tasks, so the to-do may not have been changed.",
        json=changes,
    )
    if response.status_code != 200:
        raise ToolError(f"Google Tasks returned an error ({response.status_code}), so the to-do was not changed.")
