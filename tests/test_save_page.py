"""Save from the web: Anthropic reads a page the user linked, and saving it waits for a tap like any other item."""
import datetime as dt
import importlib
import os
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from anthropic.types import DirectCaller, ServerToolUseBlock, TextBlock, WebFetchToolResultBlock, WebFetchToolResultErrorBlock

from backend.core import agent
from backend.core import records as records_module
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.records import Records
from backend.tools import records_tool, web_search_tool
from tests.fake_model import FakeModel, answer, tool_call
from tests.test_records import change
from tests.test_web_search import reply

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
LINK = "https://example.com/articles/sleep"


def fetch(url: str = LINK, call_id: str = "srvtoolu_9") -> ServerToolUseBlock:
    return ServerToolUseBlock(type="server_tool_use", id=call_id, name="web_fetch", input={"url": url},
                              caller=DirectCaller(type="direct"))


def fetch_failed(call_id: str = "srvtoolu_9") -> WebFetchToolResultBlock:
    return WebFetchToolResultBlock(
        type="web_fetch_tool_result", tool_use_id=call_id, caller=DirectCaller(type="direct"),
        content=WebFetchToolResultErrorBlock(type="web_fetch_tool_result_error", error_code="url_not_accessible"),
    )


class WebFetch(unittest.TestCase):
    def test_it_is_off_unless_turned_on(self):
        self.assertNotIn(web_search_tool.WEB_FETCH, agent.TOOL_DEFINITIONS)
        self.assertNotIn("web_fetch", agent.SYSTEM_PROMPT)

    def test_turned_on_it_reads_only_links_the_user_typed(self):
        with mock.patch.dict(os.environ, {"WEB_FETCH": "on"}):
            from backend.core import config
            before = dict(vars(agent))
            importlib.reload(config)
            on = importlib.reload(agent)
            definition = on.TOOL_DEFINITIONS[-1]
            self.assertEqual((definition["type"], definition["max_uses"]), ("web_fetch_20260318", 2))
            self.assertEqual(definition["url_sources"], {"client_tool_results": {"type": "none"}, "server_tool_results": {"type": "none"}})
            self.assertTrue(on.SYSTEM_PROMPT.endswith(web_search_tool.FETCH_PROMPT))
        importlib.reload(config)
        vars(agent).clear()
        vars(agent).update(before)

    def test_a_failed_read_is_logged_with_the_site_only(self):
        actions = ActionLog()
        agent.run_agent(f"Save this page {LINK}", NEW_YORK, now=NOW, actions=actions, queue=ApprovalQueue(), client=FakeModel([
            reply([fetch(), fetch_failed(), TextBlock(type="text", text="I couldn't open it.")], "end_turn")]))
        [logged] = actions.list()
        self.assertEqual((logged["tool"], logged["ok"], logged["error"]), ("web_fetch", False, "url_not_accessible"))
        self.assertEqual(logged["what"], "Read the page at example.com")


class SavingAPage(unittest.TestCase):
    def setUp(self):
        self.records = Records()
        for target in (records_module, records_tool):
            swap = mock.patch.object(target, "records", self.records)
            swap.start()
            self.addCleanup(swap.stop)

    def test_saving_waits_for_a_tap_and_then_lists_the_link(self):
        queue = ApprovalQueue()
        model = FakeModel([
            tool_call("records_update", change(
                "add_item", kind="page", url=LINK, text="Why sleep matters: a short guide to sleeping better.")),
        ])
        agent.run_agent(f"Save this page {LINK}", NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=queue)
        (item,) = queue.list(status="pending")
        self.assertEqual(item.summary, "Save the page from example.com: Why sleep matters: a short guide to sleeping better.")
        self.assertEqual(self.records.list_items(), [])
        self.assertEqual(agent.run_approved(queue.decide(item.id, approve=True), ActionLog()), (True, "Saved the page."))
        (saved,) = self.records.list_items()
        self.assertEqual((saved["kind"], saved["url"]), ("page", LINK))

    def test_only_a_plain_https_link_on_a_page(self):
        for wrong in (
            change("add_item", kind="page", url="http://example.com", text="x"),
            change("add_item", kind="page", url="javascript:alert(1)", text="x"),
            change("add_item", kind="page", url="https://me:pw@example.com", text="x"),
            change("add_item", kind="page", url="", text="x"),
            change("add_item", kind="quote", url=LINK, text="x"),
        ):
            queue = ApprovalQueue()
            model = FakeModel([tool_call("records_update", wrong), answer("Sorry.")])
            agent.run_agent("Save it", NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=queue)
            self.assertEqual(queue.list(), [], wrong)
