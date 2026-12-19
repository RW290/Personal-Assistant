"""Google Drive, read-only, against a scripted fake Google. No sign-in, no network."""
import datetime as dt
import importlib
import json
import os
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import httpx

from backend.core import agent, config
from backend.core.errors import ToolError
from backend.services import google_auth, google_drive
from backend.tools import drive_tool

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FILES = {
    "doc1": {"id": "doc1", "name": "Q3 plan notes", "mimeType": "application/vnd.google-apps.document",
             "modifiedTime": "2026-03-01T10:00:00Z", "webViewLink": "https://docs.google.com/document/d/doc1"},
    "sheet1": {"id": "sheet1", "name": "Budget", "mimeType": "application/vnd.google-apps.spreadsheet"},
    "pdf1": {"id": "pdf1", "name": "Lease", "mimeType": "application/pdf"},
    "png1": {"id": "png1", "name": "Scan", "mimeType": "image/png"},
    "bigpdf": {"id": "bigpdf", "name": "Huge", "mimeType": "application/pdf", "size": str(30 * 1024 * 1024)},
    "big1": {"id": "big1", "name": "Log", "mimeType": "text/plain", "size": "5000000"},
}


class FakeDrive:
    def __init__(self, reply=None):
        self.reply, self.requests = reply, []
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url) == google_auth.TOKEN_URL:
            return httpx.Response(200, json={"access_token": "made-up-access", "expires_in": 3600})
        if self.reply is not None:
            return self.reply
        parts = request.url.path.split("/")
        if request.url.path.endswith("/files"):
            return httpx.Response(200, json={"files": [FILES["doc1"]]})
        file_id = parts[4]
        if file_id not in FILES:
            return httpx.Response(404, json={"error": {"code": 404}})
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=b"%PDF-1.7 made-up lease")
        if request.url.path.endswith("/export"):
            return httpx.Response(200, text="Ship the beta by June." if file_id == "doc1" else "a,b\n1,2")
        return httpx.Response(200, json=FILES[file_id])


class Drive(unittest.TestCase):
    def use(self, reply=None) -> FakeDrive:
        fake = FakeDrive(reply)
        google_auth.forget_access_token()
        self.addCleanup(google_auth.forget_access_token)
        for target, name, value in (
            (google_auth, "http", fake.client), (config, "GOOGLE_CLIENT_ID", "made-up-id"),
            (config, "GOOGLE_CLIENT_SECRET", "made-up-secret"), (config, "GOOGLE_REFRESH_TOKEN", "made-up-refresh"),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        return fake

    def run_tool(self, **fields):
        arguments = drive_tool.DriveInput(**{"action": "search", "words": "", "file_id": "", "reason": "x", **fields})
        return json.loads(drive_tool.run(arguments, NEW_YORK, NOW))

    def test_search_quotes_the_words_and_returns_only_what_claude_needs(self):
        fake = self.use()
        found = self.run_tool(words="Q3 plan's  notes")
        self.assertEqual(found["files"][0], {"id": "doc1", "name": "Q3 plan notes", "kind": FILES["doc1"]["mimeType"],
                                             "modified": "2026-03-01T10:00:00Z", "link": FILES["doc1"]["webViewLink"]})
        sent = fake.requests[-1].url.params["q"]
        self.assertEqual(sent, "fullText contains 'Q3 plan\\'s notes' and trashed = false")
        self.assertTrue(all(request.method == "GET" for request in fake.requests[1:]))

    def test_reading_exports_docs_and_sheets_and_refuses_the_rest(self):
        self.use()
        self.assertEqual(self.run_tool(action="read", words="", file_id="doc1")["text"], "Ship the beta by June.")
        self.assertEqual(self.run_tool(action="read", words="", file_id="sheet1")["text"], "a,b\n1,2")
        for file_id, says in (("png1", "not image/png"), ("big1", "too big"), ("bigpdf", "too big"), ("nope", "no file")):
            with self.assertRaises(ToolError) as refused:
                self.run_tool(action="read", words="", file_id=file_id)
            self.assertIn(says, str(refused.exception))

    def test_a_pdf_goes_to_claude_as_a_document_inside_the_tool_result(self):
        self.use()
        found = self.run_tool(action="read", words="", file_id="pdf1")
        self.assertEqual((found["name"], found["text"]), ("Lease", ""))
        content = json.dumps(found)
        with mock.patch.dict(agent.TOOLS_BY_NAME, {"drive_search": drive_tool.DRIVE_SEARCH}):
            sent = agent.with_attachments("drive_search", "", content)
            self.assertEqual(sent[0], {"type": "text", "text": content})
            self.assertEqual((sent[1]["type"], sent[1]["source"]["media_type"]), ("document", "application/pdf"))
            self.assertEqual(agent.with_attachments("drive_search", "", content), content)
        self.assertEqual(drive_tool.FETCHED, {})

    def test_a_sign_in_without_drive_says_how_to_fix_it(self):
        self.use(httpx.Response(403, text='{"error": {"message": "Request had insufficient authentication scopes."}}'))
        with self.assertRaises(ToolError) as refused:
            self.run_tool(words="plan")
        self.assertIn("--with-drive", str(refused.exception))
        self.use(httpx.Response(403, text='{"error": {"errors": [{"reason": "accessNotConfigured"}]}}'))
        with self.assertRaises(ToolError) as refused:
            self.run_tool(words="plan")
        self.assertIn("isn't turned on", str(refused.exception))

    def test_it_is_off_unless_turned_on(self):
        self.assertNotIn("drive_search", [tool["name"] for tool in agent.TOOL_DEFINITIONS])
        with mock.patch.dict(os.environ, {"GOOGLE_DRIVE": "on"}):
            before = dict(vars(agent))
            importlib.reload(config)
            on = importlib.reload(agent)
            self.assertIn("drive_search", [tool["name"] for tool in on.TOOL_DEFINITIONS])
            self.assertIn("drive_search tool", on.SYSTEM_PROMPT)
        importlib.reload(config)
        vars(agent).clear()
        vars(agent).update(before)

    def test_the_sign_in_asks_for_drive_only_when_asked(self):
        from scripts import google_signin

        self.assertNotIn(google_auth.DRIVE_READ_ONLY, google_auth.ACCOUNTS["work"]["scopes"])
        with self.assertRaises(SystemExit):
            google_signin.main(["--account", "shopping", "--with-drive"])
