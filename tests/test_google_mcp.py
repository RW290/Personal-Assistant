"""The MCP client and the Calendar, Tasks, Gmail and Drive code that runs on Google's MCP servers, against a scripted fake. No sign-in, no network."""
import base64
import datetime as dt
import json
import os
import subprocess
import sys
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import httpx

from backend.core import config
from backend.core.errors import ToolError
from backend.services import calendar_mcp, drive_mcp, gmail_mcp, google_auth, google_mcp, tasks_mcp
from tests.fake_mcp import FakeGoogleMcp

NEW_YORK = ZoneInfo("America/New_York")
TODAY = dt.date(2026, 3, 4)

DINNER = {"id": "made-up-id-1", "status": "confirmed", "summary": "Dinner with Alex Moreau",
          "start": {"dateTime": "2026-03-06T16:00:00-08:00"}, "end": {"dateTime": "2026-03-06T18:00:00-08:00"}}
HOLIDAY = {"id": "made-up-id-2", "summary": "Made-up holiday", "start": {"date": "2026-03-06"}, "end": {"date": "2026-03-07"}}
CANCELLED = {"id": "made-up-id-3", "status": "cancelled", "summary": "Gone", "start": DINNER["start"], "end": DINNER["end"]}


def by_id(items: dict):
    def find(arguments: dict) -> dict:
        key = next(value for name, value in arguments.items() if name.endswith("Id"))
        if key not in items:
            raise LookupError(key)
        return items[key]
    return find


class McpCase(unittest.TestCase):
    def use(self, tools: dict, **options) -> FakeGoogleMcp:
        fake = FakeGoogleMcp(tools, **options)
        google_auth.forget_access_token()
        google_mcp.forget_sessions()
        self.addCleanup(google_auth.forget_access_token)
        self.addCleanup(google_mcp.forget_sessions)
        for target, name, value in (
            (google_auth, "http", fake.client),
            (config, "GOOGLE_CLIENT_ID", "made-up-client-id"),
            (config, "GOOGLE_CLIENT_SECRET", "made-up-client-secret"),
            (config, "GOOGLE_REFRESH_TOKEN", "made-up-refresh-token"),
            (config, "GOOGLE_SHOPPING_REFRESH_TOKEN", "made-up-shopping-token"),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        return fake


class TheProtocol(McpCase):
    def test_a_session_opens_once_and_every_call_carries_its_id_and_version(self):
        fake = self.use({"list_events": lambda arguments: {"events": [DINNER]}})

        calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)
        calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)

        methods = [json.loads(request.content)["method"] for request in fake.requests]
        self.assertEqual(methods, ["initialize", "notifications/initialized", "tools/call", "tools/call"])
        last = fake.requests[-1]
        self.assertEqual(last.headers["Mcp-Session-Id"], "session-1")
        self.assertEqual(last.headers["MCP-Protocol-Version"], "2025-06-18")
        self.assertEqual(last.headers["Authorization"], "Bearer made-up-access")
        self.assertEqual(last.url, httpx.URL("https://calendarmcp.googleapis.com/mcp/v1self"))

    def test_an_answer_sent_as_an_event_stream_is_read_too(self):
        self.use({"list_events": lambda arguments: {"events": [DINNER]}}, stream=True)

        (event,) = calendar_mcp.list_events(TODAY, dt.date(2026, 3, 6), NEW_YORK, TODAY)

        self.assertEqual(event["title"], "Dinner with Alex Moreau")

    def test_an_answer_given_only_as_text_is_read_as_json(self):
        self.use({"list_events": lambda arguments: {"events": [DINNER]}}, text_only=True)

        self.assertEqual(len(calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)), 1)

    def test_a_forgotten_session_is_opened_again_once(self):
        fake = self.use({"list_events": lambda arguments: {"events": []}})
        calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)
        fake.forget_next_session = True

        calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)

        self.assertEqual(fake.sessions, 2)

    def test_an_expired_sign_in_says_to_sign_in_again(self):
        fake = self.use({})
        fake.reply = httpx.Response(401, text="unauthorized")

        with self.assertRaises(ToolError) as caught:
            calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)
        self.assertEqual(str(caught.exception), google_auth.SIGN_IN_AGAIN)

    def test_a_refusal_names_the_three_things_to_check(self):
        fake = self.use({})
        fake.reply = httpx.Response(403, text="PERMISSION_DENIED")

        with self.assertRaises(ToolError) as caught:
            tasks_mcp.list_tasks()
        self.assertIn("AI-powered agent", str(caught.exception))
        self.assertIn("Google Tasks MCP API", str(caught.exception))

    def test_no_sign_in_means_not_connected_and_no_call(self):
        fake = self.use({})
        with mock.patch.object(config, "GOOGLE_REFRESH_TOKEN", ""):
            with self.assertRaises(ToolError):
                calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)
        self.assertEqual(fake.requests, [])


class TheCalendar(McpCase):
    def test_events_come_back_in_local_time_with_cancelled_ones_left_out(self):
        fake = self.use({"list_events": lambda arguments: {"events": [DINNER, HOLIDAY, CANCELLED]}})

        events = calendar_mcp.list_events(dt.date(2026, 3, 6), dt.date(2026, 3, 6), NEW_YORK, TODAY)

        self.assertEqual([event["id"] for event in events], ["made-up-id-1", "made-up-id-2"])
        self.assertEqual(events[0]["start"], "2026-03-06T19:00:00-05:00")
        self.assertEqual(events[1]["start"], "2026-03-06T00:00:00-05:00")
        (asked,) = fake.called("list_events")
        self.assertEqual(asked["startTime"], "2026-03-06T00:00:00")
        self.assertEqual(asked["endTime"], "2026-03-07T00:00:00")
        self.assertEqual(asked["timeZone"], "America/New_York")

    def test_every_page_is_read(self):
        pages = iter([{"events": [DINNER], "nextPageToken": "more"}, {"events": [HOLIDAY]}])
        fake = self.use({"list_events": lambda arguments: next(pages)})

        self.assertEqual(len(calendar_mcp.list_events(TODAY, TODAY, NEW_YORK, TODAY)), 2)
        self.assertEqual(fake.called("list_events")[1]["pageToken"], "more")

    def test_a_new_event_is_sent_in_its_own_time_zone(self):
        fake = self.use({"create_event": lambda arguments: {"id": "made-up-new-id"}})
        start = dt.datetime(2026, 3, 6, 19, 0, tzinfo=NEW_YORK)

        made = calendar_mcp.add_event("Call with Maya Okafor", start, start + dt.timedelta(hours=1), "America/Los_Angeles")

        self.assertEqual(made["id"], "made-up-new-id")
        self.assertEqual(fake.called("create_event"), [{
            "summary": "Call with Maya Okafor", "startTime": "2026-03-06T16:00:00", "endTime": "2026-03-06T17:00:00",
            "timeZone": "America/Los_Angeles"}])

    def test_a_change_sends_only_what_changes(self):
        fake = self.use({"update_event": lambda arguments: {"id": arguments["eventId"]}})

        calendar_mcp.update_event("made-up-id-1", "Dinner with Alex", None, None, None)

        self.assertEqual(fake.called("update_event"), [{"eventId": "made-up-id-1", "summary": "Dinner with Alex"}])

    def test_reading_one_event_and_a_missing_one(self):
        self.use({"get_event": by_id({"made-up-id-2": HOLIDAY, "made-up-id-3": CANCELLED})})

        self.assertTrue(calendar_mcp.get_event("made-up-id-2", NEW_YORK, TODAY)["all_day"])
        for missing in ("made-up-id-3", "nope"):
            with self.assertRaises(ToolError) as caught:
                calendar_mcp.get_event(missing, NEW_YORK, TODAY)
            self.assertIn("isn't on the calendar", str(caught.exception))


class TheToDoLists(McpCase):
    def test_open_to_dos_come_back_with_their_list_and_day(self):
        lists = {"taskLists": [{"id": "~default", "title": "Home"}, {"id": "list-work", "title": "Work"}]}
        tasks = {
            "~default": [{"id": "t1", "taskListId": "~default", "title": "Buy birthday card for Maya Okafor",
                          "scheduledDate": "2026-03-06"}, {"id": "t2", "taskListId": "~default", "title": " "}],
            "list-work": [{"id": "t3", "taskListId": "list-work", "title": "Send the made-up report",
                           "deadlineDate": "2026-03-05"}],
        }
        fake = self.use({"list_task_lists": lambda arguments: lists,
                         "list_tasks": lambda arguments: {"tasks": tasks[arguments["filter"]["taskListId"]]}})

        found = tasks_mcp.list_tasks()

        self.assertEqual(found["tasks"], [
            {"id": "t1", "list": "Home", "title": "Buy birthday card for Maya Okafor", "due": "2026-03-06"},
            {"id": "t3", "list": "Work", "title": "Send the made-up report", "due": "2026-03-05"},
        ])
        self.assertEqual(fake.called("list_tasks")[0]["filter"]["state"], "UNCOMPLETED")

    def test_adding_completing_and_changing(self):
        fake = self.use({"create_task": lambda arguments: {"id": "t9", **arguments},
                         "complete_task": lambda arguments: {"id": arguments["taskId"], "completed": True},
                         "update_task": lambda arguments: {"id": arguments["taskId"]}})

        tasks_mcp.add_task("~default", "Water the plants", dt.date(2026, 3, 7))
        tasks_mcp.update_task("t1", {"status": "completed"})
        tasks_mcp.update_task("t3", {"title": "Send the report", "due": "2026-03-09T00:00:00.000Z"})

        self.assertEqual(fake.called("create_task"), [{"title": "Water the plants", "taskListId": "~default",
                                                       "scheduledDate": "2026-03-07"}])
        self.assertEqual(fake.called("complete_task"), [{"taskId": "t1"}])
        self.assertEqual(fake.called("update_task"), [{"taskId": "t3", "title": "Send the report",
                                                       "scheduledDate": "2026-03-09"}])

    def test_a_done_or_missing_to_do_is_not_there(self):
        self.use({"get_task": by_id({"t1": {"id": "t1", "title": "Old", "completed": True}})})
        for missing in ("t1", "nope"):
            with self.assertRaises(ToolError) as caught:
                tasks_mcp.get_task(missing)
            self.assertIn("isn't there any more", str(caught.exception))


class TheEmail(McpCase):
    def test_a_search_lists_each_email_newest_first_from_the_right_account(self):
        threads = {"threads": [
            {"id": "th1", "messages": [
                {"id": "m1", "sender": "Alex Moreau <alex@example.com>", "toRecipients": ["me@example.com"],
                 "subject": "Dinner", "date": "2026-03-03T18:00:00Z", "snippet": "See you &amp; Sam"},
                {"id": "m2", "sender": "Maya Okafor <maya@example.com>", "subject": "Re: Dinner",
                 "date": "2026-03-04T09:00:00Z", "snippet": "Yes"}]}]}
        fake = self.use({"search_threads": lambda arguments: threads})
        since = dt.datetime(2026, 2, 25, tzinfo=dt.timezone.utc)

        found, more = gmail_mcp.search("shopping", "dinner", 10, since)

        self.assertEqual([email["id"] for email in found], ["m2", "m1"])
        self.assertEqual(found[1]["snippet"], "See you & Sam")
        self.assertFalse(more)
        self.assertEqual(fake.called("search_threads")[0]["query"], f"(dinner) after:{int(since.timestamp())}")

    def test_reading_an_email_gives_its_plain_text(self):
        message = {"id": "m1", "sender": "alex@example.com", "subject": "Dinner", "date": "2026-03-03T18:00:00Z",
                   "plaintextBody": "Hi,\r\n\r\n\r\n\r\nSee you at 7.  "}
        fake = self.use({"get_message": by_id({"m1": message})})

        email = gmail_mcp.read("work", "m1")

        self.assertEqual(email["body"], "Hi,\n\nSee you at 7.")
        self.assertEqual(fake.called("get_message"), [{"messageId": "m1", "messageFormat": "PLAIN_TEXT"}])
        with self.assertRaises(ToolError):
            gmail_mcp.read("work", "nope")


class TheDrive(McpCase):
    def test_search_and_read_a_doc(self):
        doc = {"id": "f1", "title": "Made-up trip plan", "mimeType": "application/vnd.google-apps.document",
               "viewUrl": "https://docs.google.com/document/d/f1", "modifiedTime": "2026-03-01T10:00:00Z"}
        fake = self.use({"search_files": lambda arguments: {"files": [doc]},
                         "get_file_metadata": by_id({"f1": doc}),
                         "read_file_content": lambda arguments: {"fileContent": "Day 1: the made-up museum."}})

        (found,) = drive_mcp.search("trip it's", 5)
        item, text = drive_mcp.read("f1")

        self.assertEqual(found["name"], "Made-up trip plan")
        self.assertEqual(fake.called("search_files")[0]["query"], "fullText contains 'trip it\\'s' and trashed = false")
        self.assertEqual(text, "Day 1: the made-up museum.")
        self.assertEqual(item["link"], "https://docs.google.com/document/d/f1")

    def test_a_pdf_comes_back_as_its_bytes(self):
        pdf = {"id": "f2", "title": "Receipt", "mimeType": "application/pdf", "fileSize": "1200"}
        data = b"%PDF-1.7 made-up"
        self.use({"get_file_metadata": by_id({"f2": pdf}),
                  "download_file_content": lambda arguments: {"content": base64.b64encode(data).decode()}})

        _, got = drive_mcp.read("f2")

        self.assertEqual(got, data)

    def test_a_file_without_text_says_so(self):
        image = {"id": "f3", "title": "Video", "mimeType": "video/mp4"}
        self.use({"get_file_metadata": by_id({"f3": image}),
                  "read_file_content": lambda arguments: {"fileContent": "", "textFormattingNotSupported": True}})
        with self.assertRaises(ToolError):
            drive_mcp.read("f3")


class TheSwitch(unittest.TestCase):
    def test_google_mcp_on_moves_every_google_tool_to_the_mcp_servers(self):
        check = (
            "from backend.tools import calendar_tool, drive_tool, gmail_tool, tasks_tool\n"
            "print(' '.join(m.__name__.rsplit('.', 1)[-1] for m in "
            "(calendar_tool.CALENDAR, tasks_tool.TASKS, gmail_tool.GMAIL, drive_tool.DRIVE)))"
        )
        for switch, expected in (("on", "calendar_mcp tasks_mcp gmail_mcp drive_mcp"),
                                 ("off", "google_calendar google_tasks google_gmail google_drive")):
            env = {**os.environ, "GOOGLE_MCP": switch}
            ran = subprocess.run([sys.executable, "-c", check], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(ran.stdout.strip(), expected)

    def test_signing_in_for_mcp_asks_for_calendar_events(self):
        self.assertIn(google_auth.CALENDAR_FOR_MCP, google_auth.scopes("work", for_mcp=True))
        self.assertNotIn(google_auth.CALENDAR, google_auth.scopes("work", for_mcp=True))
        self.assertEqual(google_auth.scopes("work"), google_auth.ACCOUNTS["work"]["scopes"])
        self.assertEqual(google_auth.scopes("shopping", for_mcp=True), [google_auth.GMAIL_READ_ONLY])
