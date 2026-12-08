"""The to-do list tools, on made-up lists, and the Google Tasks code against a scripted fake Google. No sign-in, no network."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import httpx

from backend.core import agent, config
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.errors import ToolError
from backend.services import google_auth, google_tasks
from tests import fake_tasks
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
LIST_CALL = {"reason": "The user asked what is on their to-do list."}


def update(action: str, task_id=None, title="", due_date=None, list_id=None) -> dict:
    return {"action": action, "task_id": task_id, "title": title, "due_date": due_date, "list_id": list_id,
            "reason": "The user asked for it."}


def run(request: str, model: FakeModel, queue: ApprovalQueue) -> dict:
    return agent.run_agent(request, NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=queue)


def approve(queue: ApprovalQueue) -> tuple[bool, str]:
    (item,) = queue.list(status="pending")
    item = queue.decide(item.id, approve=True)
    return agent.run_approved(item, ActionLog())


class TasksCase(unittest.TestCase):
    def setUp(self):
        fake_tasks.reset()
        self.addCleanup(fake_tasks.reset)
        self.queue = ApprovalQueue()


class ReadingTasks(TasksCase):
    def test_open_to_dos_come_back_with_their_list_and_due_day(self):
        model = FakeModel([tool_call("tasks_list", LIST_CALL), answer("Three things.")])

        run("What's on my to-do list?", model, self.queue)

        (result,) = model.requests[1]["messages"][-1]["content"]
        tasks = json.loads(result["content"])["tasks"]
        self.assertEqual(
            tasks[0], {"id": "list-home~t1", "list": "Home", "title": "Buy birthday card for Maya Okafor", "due": "2026-03-06"}
        )
        self.assertEqual(len(tasks), 3)

    def test_reading_never_waits_for_a_tap(self):
        model = FakeModel([tool_call("tasks_list", LIST_CALL), answer("Three things.")])

        result = run("What's on my to-do list?", model, self.queue)

        self.assertEqual(result["waiting"], [])
        self.assertEqual(self.queue.list(), [])


class ChangingTasks(TasksCase):
    def test_adding_waits_for_a_tap_and_only_then_lands(self):
        model = FakeModel([tool_call("tasks_update", update("add", title="Renew my passport", due_date="2026-03-13"))])

        result = run("Add renew my passport, due next Friday", model, self.queue)

        self.assertEqual(len(result["waiting"]), 1)
        self.assertEqual(fake_tasks.ADDED, [])
        self.assertEqual(
            self.queue.list()[0].summary, "Add the to-do “Renew my passport” (due Fri, Mar 13) to your Home list"
        )
        self.assertEqual(approve(self.queue), (True, "Added to your Home list."))
        self.assertEqual([task["title"] for task in fake_tasks.ADDED], ["Renew my passport"])

    def test_adding_to_a_named_list(self):
        model = FakeModel([tool_call("tasks_update", update("add", title="Book the room", list_id="list-work"))])

        run("Add book the room to my work list", model, self.queue)

        self.assertEqual(self.queue.list()[0].summary, "Add the to-do “Book the room” (no due date) to your Work list")

    def test_completing_marks_it_done_after_the_tap(self):
        model = FakeModel([tool_call("tasks_update", update("complete", task_id="list-home~t2"))])

        run("I called the landlord", model, self.queue)

        self.assertEqual(self.queue.list()[0].summary, "Mark the to-do “Call the landlord about the sink” as done")
        self.assertNotIn("list-home~t2", fake_tasks.DONE)
        approve(self.queue)
        self.assertIn("list-home~t2", fake_tasks.DONE)

    def test_changing_the_due_day(self):
        model = FakeModel([tool_call("tasks_update", update("change", task_id="list-work~t3", due_date="2026-03-09"))])

        run("Push the slides to Monday", model, self.queue)

        self.assertEqual(
            self.queue.list()[0].summary,
            "Change the to-do “Send slides to Theo Lindqvist” (due Thu, Mar 5): make it due Mon, Mar 9",
        )
        approve(self.queue)
        self.assertEqual(fake_tasks.TASKS["list-work~t3"]["due"], "2026-03-09")

    def test_a_due_day_in_the_past_goes_back_as_an_error(self):
        model = FakeModel(
            [tool_call("tasks_update", update("add", title="Pay rent", due_date="2026-03-01")), answer("Which day?")]
        )

        result = run("Add pay rent due Sunday", model, self.queue)

        self.assertEqual(result["waiting"], [])
        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertIs(tool_result["is_error"], True)
        self.assertIn("already passed", tool_result["content"])

    def test_an_unknown_to_do_goes_back_as_an_error(self):
        model = FakeModel([tool_call("tasks_update", update("complete", task_id="list-home~gone")), answer("Can't find it.")])

        run("I did the gone thing", model, self.queue)

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertEqual(tool_result["content"], google_tasks.NO_SUCH_TASK)

    def test_there_is_no_way_to_delete_a_to_do(self):
        schema = agent.TOOLS_BY_NAME["tasks_update"]["definition"]["input_schema"]
        self.assertEqual(schema["properties"]["action"]["enum"], ["add", "change", "complete"])


class FakeGoogleTasks:
    def __init__(self, status: int = 200):
        self.status = status
        self.requests = []
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url) == google_auth.TOKEN_URL:
            return httpx.Response(200, json={"access_token": "made-up-access", "expires_in": 3600})
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": self.status}})
        path = request.url.path
        if path.endswith("/users/@me/lists"):
            return httpx.Response(200, json={"items": [{"id": "L1", "title": "My Tasks"}]})
        if request.method == "POST":
            return httpx.Response(200, json={"id": "N1"})
        if path.endswith("/lists/L1/tasks"):
            return httpx.Response(200, json={"items": [
                {"id": "T1", "title": "Water the plants", "due": "2026-03-06T00:00:00.000Z", "status": "needsAction"},
                {"id": "T2", "title": "", "status": "needsAction"},
            ]})
        return httpx.Response(200, json={"id": "T1", "title": "Water the plants", "status": "needsAction"})


class TheGoogleTasksCode(unittest.TestCase):
    def use_google(self, **replies) -> FakeGoogleTasks:
        google = FakeGoogleTasks(**replies)
        google_auth.forget_access_token()
        self.addCleanup(google_auth.forget_access_token)
        for target, name, value in (
            (google_auth, "http", google.client),
            (config, "GOOGLE_CLIENT_ID", "made-up-client-id"),
            (config, "GOOGLE_CLIENT_SECRET", "made-up-client-secret"),
            (config, "GOOGLE_REFRESH_TOKEN", "made-up-refresh-token"),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        return google

    def test_it_reads_open_to_dos_and_skips_blank_ones(self):
        self.use_google()

        found = google_tasks.list_tasks()

        self.assertEqual(found["lists"], [{"id": "L1", "name": "My Tasks"}])
        self.assertEqual(found["tasks"], [{"id": "L1~T1", "list": "My Tasks", "title": "Water the plants", "due": "2026-03-06"}])

    def test_it_asks_only_for_to_dos_not_yet_done(self):
        google = self.use_google()

        google_tasks.list_tasks()

        asked = [request for request in google.requests if request.url.path.endswith("/tasks")]
        self.assertEqual(asked[0].url.params["showCompleted"], "false")

    def test_adding_sends_the_title_and_the_day(self):
        google = self.use_google()

        added = google_tasks.add_task("L1", "Water the plants", dt.date(2026, 3, 6))

        self.assertEqual(added["id"], "L1~N1")
        sent = json.loads(google.requests[-1].content)
        self.assertEqual(sent, {"title": "Water the plants", "due": "2026-03-06T00:00:00.000Z"})

    def test_completing_patches_the_status(self):
        google = self.use_google()

        google_tasks.update_task("L1~T1", {"status": "completed"})

        request = google.requests[-1]
        self.assertEqual((request.method, request.url.path), ("PATCH", "/tasks/v1/lists/L1/tasks/T1"))
        self.assertEqual(json.loads(request.content), {"status": "completed"})

    def test_a_sign_in_without_the_tasks_permission_says_how_to_fix_it(self):
        self.use_google(status=403)

        with self.assertRaises(ToolError) as error:
            google_tasks.list_tasks()
        self.assertEqual(str(error.exception), google_tasks.NOT_ALLOWED)

    def test_an_expired_sign_in_says_to_do_lists_not_calendar(self):
        self.use_google(status=401)

        with self.assertRaises(ToolError) as error:
            google_tasks.list_tasks()
        self.assertEqual(str(error.exception), google_tasks.SIGN_IN_AGAIN)
        self.assertIn("to-do lists", str(error.exception))

    def test_a_revoked_refresh_token_says_to_do_lists_too(self):
        google = self.use_google()
        google.handle = lambda request: httpx.Response(400, json={"error": "invalid_grant"})
        google.client = httpx.Client(transport=httpx.MockTransport(google.handle))
        with mock.patch.object(google_auth, "http", google.client), self.assertRaises(ToolError) as error:
            google_tasks.list_tasks()
        self.assertEqual(str(error.exception), google_tasks.SIGN_IN_AGAIN)

    def test_without_a_sign_in_it_says_so(self):
        with mock.patch.object(config, "GOOGLE_REFRESH_TOKEN", ""), self.assertRaises(ToolError) as error:
            google_tasks.list_tasks()
        self.assertEqual(str(error.exception), google_tasks.NOT_CONNECTED)
