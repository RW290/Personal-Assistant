"""The to-do list tools: `tasks_list` reads my Google to-do lists, and `tasks_update` proposes adding, changing or completing a to-do."""
import datetime as dt
import json
import re
from typing import Literal
from zoneinfo import ZoneInfo

import anthropic
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_tasks, tasks_mcp

TASKS = tasks_mcp if config.GOOGLE_MCP == "on" else google_tasks
SERVICE = "Google Tasks"
MAX_TITLE_CHARACTERS = 200
TASK_ID = re.compile(r"[A-Za-z0-9_-]+~[A-Za-z0-9_-]+")
LIST_ID = re.compile(r"[A-Za-z0-9_-]+")

LIST_DESCRIPTION = f"""Reads the user's Google to-do lists and returns every to-do that is not \
done yet. Use it for any question about their to-dos, tasks or what they still have to do, and \
before changing or completing a to-do, to get its id. This tool only reads. Don't use it to \
add, change or complete a to-do, and don't use it for calendar events.

The result is JSON. "lists" has each to-do list's id and name. "tasks" has each open to-do \
with its id, the name of its list, its title and its due date (YYYY-MM-DD, or null when it \
has none). Google keeps only the day a to-do is due, never a time. An empty "tasks" list means \
nothing is left to do.

It reads at most {google_tasks.MAX_LISTS} lists and {google_tasks.MAX_TASKS} to-dos in each, \
and never returns finished to-dos or a to-do's notes."""

UPDATE_DESCRIPTION = f"""Proposes one change to the user's Google to-do lists: adding a to-do, \
changing one, or marking one done. It changes nothing by itself. The proposal waits in the \
user's app until they approve it with a tap, and only then does it happen. Use it when the \
user asks to add something to their to-do list, to rename a to-do or move its due date, or \
says they finished one. Don't use it for calendar events, and never delete a to-do: there is \
no way to.

action is "add", "change" or "complete". For "add", title is the to-do in the user's words, \
due_date is the day it is due as YYYY-MM-DD (look the day up in the list of coming dates) or \
null when they gave none, and list_id is the id of the list to add it to, from tasks_list, or \
null for the user's first list. For "change" and "complete", task_id is the to-do's id, \
exactly as tasks_list returned it during this request, so call tasks_list first. For \
"change", give a new title or a new due_date, with "" for a title that stays the same and \
null for a due date that stays the same. For "complete", give "" for title and null for \
due_date and list_id.

A due date is a day only, never a time: if the user gave a time, say it isn't kept. Titles \
are at most {MAX_TITLE_CHARACTERS} characters. Call it once for each to-do. Once you call it \
the request is over, and the user is told what is waiting for their approval."""


class ListTasksInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(description="One short sentence on why this call is needed.")


class UpdateTaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["add", "change", "complete"] = Field(
        description="add a new to-do, change one's title or due date, or complete one."
    )
    task_id: str | None = Field(description="For change and complete: the to-do's id from tasks_list. Null for add.")
    title: str = Field(description="For add: the to-do. For change: its new title, or \"\" to keep it. \"\" for complete.")
    due_date: dt.date | None = Field(description="The day it is due, as YYYY-MM-DD, or null.")
    list_id: str | None = Field(description="For add: the list's id from tasks_list, or null for the first list.")
    reason: str = Field(description="One short sentence on why this call is needed.")

    @model_validator(mode="after")
    def check_limits(self):
        if len(self.title) > MAX_TITLE_CHARACTERS:
            raise ValueError(f"title is longer than {MAX_TITLE_CHARACTERS} characters")
        if self.action == "add":
            if not (self.title or "").strip():
                raise ValueError("add needs a title")
            if self.list_id is not None and not LIST_ID.fullmatch(self.list_id):
                raise ValueError("list_id is not an id that tasks_list returns")
        elif not TASK_ID.fullmatch(self.task_id or ""):
            raise ValueError(f"{self.action} needs a task_id from tasks_list")
        if self.action == "change" and not (self.title or "").strip() and self.due_date is None:
            raise ValueError("change needs a new title or a new due_date")
        return self


UPDATE_EXAMPLES = [
    {
        "action": "add",
        "task_id": None,
        "title": "Renew my passport",
        "due_date": "2026-03-13",
        "list_id": None,
        "reason": "The user asked to add renewing their passport to their to-do list, due next Friday.",
    },
    {
        "action": "complete",
        "task_id": "MTIzNDU2Nzg~dGFzazEyMw",
        "title": "",
        "due_date": None,
        "list_id": None,
        "reason": "The user said they finished the grocery run.",
    },
]


def list_tasks(arguments: ListTasksInput, local_tz: ZoneInfo, now: dt.datetime) -> str:
    return json.dumps(TASKS.list_tasks())


def day(date: str | None) -> str:
    if not date:
        return "no due date"
    when = dt.date.fromisoformat(date)
    return f"due {when:%a, %b} {when.day}"


def prepare(arguments: UpdateTaskInput, local_tz: ZoneInfo, now: dt.datetime) -> dict:
    due = arguments.due_date.isoformat() if arguments.due_date else None
    if due and arguments.due_date < now.date():
        raise ToolError(
            "That due date has already passed. If the user meant a later day, look it up in the list of coming "
            "dates and call the tool again. Otherwise ask them which day they meant."
        )
    if arguments.action == "add":
        lists = TASKS.list_tasks()["lists"]
        if not lists:
            raise ToolError("The user has no to-do lists yet. Calling the tool again won't help: tell them.")
        chosen = next((each for each in lists if each["id"] == arguments.list_id), None) if arguments.list_id else lists[0]
        if chosen is None:
            raise ToolError("No to-do list has that id. Use a list id from tasks_list, or null for the first list.")
        return {"action": "add", "list_id": chosen["id"], "list": chosen["name"],
                "title": " ".join(arguments.title.split()), "due": due}

    task = TASKS.get_task(arguments.task_id)
    write = {"action": arguments.action, "task_id": task["id"], "was": {"title": task["title"], "due": task["due"]}}
    if arguments.action == "complete":
        return write
    title = " ".join((arguments.title or "").split()) or None
    write["title"] = title if title and title != task["title"] else None
    write["due"] = due if due and due != task["due"] else None
    if write["title"] is None and write["due"] is None:
        raise ToolError(
            "The to-do is already like that, so there is nothing to change. Tell the user, or ask what they want different."
        )
    return write


def summarize(write: dict) -> str:
    if write["action"] == "add":
        return f"Add the to-do “{write['title']}” ({day(write['due'])}) to your {write['list']} list"
    was = write["was"]
    if write["action"] == "complete":
        return f"Mark the to-do “{was['title']}” as done"
    changes = []
    if write["title"]:
        changes.append(f"rename it to “{write['title']}”")
    if write["due"]:
        changes.append(f"make it {day(write['due'])}")
    return f"Change the to-do “{was['title']}” ({day(was['due'])}): {' and '.join(changes)}"


def update_task(write: dict) -> str:
    if write["action"] == "add":
        due = dt.date.fromisoformat(write["due"]) if write["due"] else None
        TASKS.add_task(write["list_id"], write["title"], due)
        return f"Added to your {write['list']} list."
    if write["action"] == "complete":
        TASKS.update_task(write["task_id"], {"status": "completed"})
        return "Marked as done."
    changes = {}
    if write["title"]:
        changes["title"] = write["title"]
    if write["due"]:
        changes["due"] = google_tasks.as_due(dt.date.fromisoformat(write["due"]))
    TASKS.update_task(write["task_id"], changes)
    return "Changed on your to-do list."


TASKS_LIST = {
    "definition": {
        "name": "tasks_list",
        "description": LIST_DESCRIPTION,
        "strict": True,
        "input_schema": anthropic.transform_schema(ListTasksInput),
    },
    "input_model": ListTasksInput,
    "run": list_tasks,
    "cards": lambda result: [],
    "is_write": False,
    "label": "Look at your to-do lists",
    "service": SERVICE,
    "doing": "Looking at your to-do lists",
    "describe": lambda arguments: "Looked at your to-do lists",
}

TASKS_UPDATE = {
    "definition": {
        "name": "tasks_update",
        "description": UPDATE_DESCRIPTION,
        "strict": True,
        "input_schema": anthropic.transform_schema(UpdateTaskInput),
        "input_examples": UPDATE_EXAMPLES,
    },
    "input_model": UpdateTaskInput,
    "prepare": prepare,
    "summarize": summarize,
    "run": update_task,
    "kind": lambda write: {"add": "add", "change": "change", "complete": "change"}[write["action"]],
    "is_write": True,
    "label": "Add, change or complete a to-do",
    "service": SERVICE,
    "doing": "Drafting the to-do change for your approval",
}
