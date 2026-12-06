"""The real Gmail source, against a scripted fake Google. No sign-in, no network."""
import datetime as dt
import importlib
import json
import os
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import httpx

import agent
import config
import gmail_tool
import google_auth
import google_gmail
from action_log import ActionLog
from approvals import ApprovalQueue
from errors import ToolError
from tests.fake_google import FakeGoogle, gmail_message
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
EXPIRED = httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})

SHIPPED = gmail_message(
    "18e2a41c0f3b9d27", "Juniper Outfitters <orders@juniper-outfitters.example>", "Your order has shipped",
    plain="Hi, your rain jacket is on its way.\r\n\r\n\r\n\r\nIt should arrive on Thursday.",
    page="<html><body><p>The HTML copy.</p></body></html>",
)
SLIDES = gmail_message(
    "18e2a41c0f3b9d28", "Theo Lindqvist <theo@brightworks.example>", "Slides for Friday",
    page="<html><head><style>p {color: red}</style></head><body><p>Draft attached.</p>"
    "<script>track()</script><p>Can you review slide&nbsp;4 &amp; 5?</p></body></html>",
    labels=("INBOX", "Label_7"),
)
STATEMENT = gmail_message(
    "18e2a41c0f3b9d29", "First Harbor Bank <alerts@firstharborbank.example>", "Your statement is ready",
    plain="Balance: $1,234.56.",
)
LABELS = [{"id": "INBOX", "name": "INBOX"}, {"id": "Label_7", "name": "Finance"}]


class GmailCase(unittest.TestCase):
    def use_google(self, shopping: bool = True, **replies) -> FakeGoogle:
        google = FakeGoogle(**replies)
        google_auth.forget_access_token()
        google_gmail._labels.clear()
        self.addCleanup(google_auth.forget_access_token)
        self.addCleanup(google_gmail._labels.clear)
        for target, name, value in (
            (google_auth, "http", google.client),
            (gmail_tool, "GMAIL", google_gmail),
            (config, "GOOGLE_CLIENT_ID", "made-up-client-id"),
            (config, "GOOGLE_CLIENT_SECRET", "made-up-client-secret"),
            (config, "GOOGLE_REFRESH_TOKEN", "made-up-refresh-token"),
            (config, "GOOGLE_SHOPPING_REFRESH_TOKEN", "made-up-shopping-refresh" if shopping else ""),
        ):
            swap = mock.patch.object(target, name, value)
            swap.start()
            self.addCleanup(swap.stop)
        return google


class Searching(GmailCase):
    def test_it_asks_gmail_for_the_query_then_for_each_email_without_its_body(self):
        google = self.use_google(emails=[SHIPPED], labels=LABELS)

        found, more = google_gmail.search("work", "order shipped newer_than:14d", 10)

        listing, one, labels = google.gmail_requests()
        self.assertEqual(listing.method, "GET")
        self.assertEqual(listing.url.path, "/gmail/v1/users/me/messages")
        self.assertEqual(dict(listing.url.params), {"q": "order shipped newer_than:14d", "maxResults": "10"})
        self.assertEqual(one.url.path, "/gmail/v1/users/me/messages/18e2a41c0f3b9d27")
        self.assertEqual(one.url.params["format"], "metadata")
        self.assertEqual(one.url.params.get_list("metadataHeaders"), ["From", "To", "Subject"])
        self.assertEqual(labels.url.path, "/gmail/v1/users/me/labels")
        self.assertIs(more, False)
        self.assertEqual(
            found,
            [
                {
                    "id": "18e2a41c0f3b9d27",
                    "account": "work",
                    "from": "Juniper Outfitters <orders@juniper-outfitters.example>",
                    "to": "me@work.example",
                    "subject": "Your order has shipped",
                    "date": dt.datetime(2026, 3, 3, 15, 0, tzinfo=dt.timezone.utc),
                    "snippet": "Hi, your rain jacket is on its way.\r\n\r\n\r\n\r\nIt should arrive on"[:60],
                    "labels": ["INBOX"],
                }
            ],
        )

    def test_every_request_only_reads(self):
        google = self.use_google(emails=[SHIPPED, SLIDES], labels=LABELS)

        google_gmail.search("work", "anything", 10)
        google_gmail.read("work", SLIDES["id"])

        self.assertEqual({request.method for request in google.gmail_requests()}, {"GET"})

    def test_no_match_is_an_empty_list(self):
        self.use_google(emails=[])
        self.assertEqual(google_gmail.search("work", "zeppelin", 10), ([], False))

    def test_a_next_page_means_there_were_more(self):
        self.use_google(emails=[SHIPPED], labels=LABELS, more_emails=True)
        self.assertIs(google_gmail.search("work", "order", 10)[1], True)

    def test_label_ids_become_the_names_i_see_in_gmail_and_are_fetched_once(self):
        google = self.use_google(emails=[SLIDES, SHIPPED], labels=LABELS)

        found, _ = google_gmail.search("work", "slides", 10)
        google_gmail.search("work", "slides", 10)

        self.assertEqual(found[0]["labels"], ["INBOX", "Finance"])
        self.assertEqual(sum(request.url.path.endswith("/labels") for request in google.gmail_requests()), 1)

    def test_each_account_signs_in_with_its_own_token(self):
        google = self.use_google(emails=[SHIPPED], labels=LABELS)

        google_gmail.search("work", "order", 10)
        google_gmail.search("shopping", "order", 10)
        google_gmail.search("work", "order", 10)

        tokens = [request.headers["Authorization"] for request in google.gmail_requests()]
        self.assertEqual(set(tokens[:3]), {"Bearer made-up-access"})
        self.assertEqual(set(tokens[3:6]), {"Bearer access-for-made-up-shopping-refresh"})
        self.assertEqual(set(tokens[6:]), {"Bearer made-up-access"})
        self.assertEqual(sum(str(request.url) == google_auth.TOKEN_URL for request in google.requests), 2)

    def test_an_email_with_no_subject_says_so(self):
        self.use_google(emails=[gmail_message("18e2a41c0f3b9d30", "a@b.example", "", plain="Hello.")], labels=LABELS)
        self.assertEqual(google_gmail.search("work", "hello", 10)[0][0]["subject"], "(no subject)")


class Reading(GmailCase):
    def test_the_plain_text_part_is_the_body_tidied_up(self):
        google = self.use_google(emails=[SHIPPED], labels=LABELS)

        email = google_gmail.read("work", SHIPPED["id"])

        self.assertEqual(email["body"], "Hi, your rain jacket is on its way.\n\nIt should arrive on Thursday.")
        self.assertEqual(google.gmail_requests()[0].url.params["format"], "full")

    def test_an_html_only_email_is_turned_into_plain_text(self):
        self.use_google(emails=[SLIDES], labels=LABELS)

        body = google_gmail.read("work", SLIDES["id"])["body"]

        self.assertEqual(body, "Draft attached. Can you review slide 4 & 5?")

    def test_an_attachment_is_never_read_as_the_body(self):
        attached = gmail_message("18e2a41c0f3b9d31", "a@b.example", "Notes", plain="See the file.")
        attached["payload"] = {
            "mimeType": "multipart/mixed",
            "headers": attached["payload"]["headers"],
            "parts": [
                {"mimeType": "text/plain", "filename": "notes.txt", "body": {"attachmentId": "made-up", "data": "QQ"}},
                {"mimeType": "text/plain", "filename": "", "body": {"data": attached["payload"]["body"]["data"]}},
            ],
        }
        self.use_google(emails=[attached], labels=LABELS)

        self.assertEqual(google_gmail.read("work", attached["id"])["body"], "See the file.")

    def test_an_email_with_no_text_has_an_empty_body(self):
        empty = gmail_message("18e2a41c0f3b9d32", "a@b.example", "Empty")
        self.use_google(emails=[empty], labels=LABELS)
        self.assertEqual(google_gmail.read("work", empty["id"])["body"], "")


class WhenGoogleSaysNo(GmailCase):
    def error_from(self, account: str = "work", **replies) -> str:
        self.use_google(**replies)
        with self.assertRaises(ToolError) as error:
            google_gmail.search(account, "order", 10)
        return str(error.exception)

    def test_an_expired_sign_in_names_the_account_and_the_command(self):
        message = self.error_from("shopping", token_reply=EXPIRED)
        self.assertIn("shopping account", message)
        self.assertIn("python scripts/google_signin.py --account shopping", message)

    def test_a_401_from_gmail_forgets_the_token_and_asks_for_a_new_sign_in(self):
        message = self.error_from(gmail_reply=httpx.Response(401, json={"error": {"code": 401}}))
        self.assertIn("work account", message)
        self.assertEqual(google_auth._access, {})

    def test_a_sign_in_without_gmail_says_to_sign_in_again_and_allow_it(self):
        message = self.error_from(gmail_reply=httpx.Response(403, json={"error": {"code": 403}}))
        self.assertIn("doesn't allow reading email", message)
        self.assertIn("python scripts/google_signin.py", message)

    def test_an_id_gmail_does_not_know_says_to_search_again(self):
        self.use_google(emails=[], labels=LABELS)
        with self.assertRaises(ToolError) as error:
            google_gmail.read("work", "18e2a41c0f3b9d99")
        self.assertIn("Search again", str(error.exception))

    def test_any_other_error_gives_the_status_and_none_of_googles_text(self):
        message = self.error_from(gmail_reply=httpx.Response(500, text="backend trouble with order"))
        self.assertIn("(500)", message)
        self.assertNotIn("backend", message)

    def test_a_dropped_connection_says_to_try_once_more(self):
        def drop(request):
            if request.url.host == "gmail.googleapis.com":
                raise httpx.ConnectError("made-up failure")
            return httpx.Response(200, json={"access_token": "made-up-access", "expires_in": 3600})

        self.use_google()
        with mock.patch.object(google_auth, "http", httpx.Client(transport=httpx.MockTransport(drop))):
            with self.assertRaises(ToolError) as error:
                google_gmail.search("work", "order", 10)
        self.assertIn("Couldn't reach Gmail", str(error.exception))


class WhichAccountsAreConnected(GmailCase):
    def test_an_account_counts_once_its_refresh_token_is_set(self):
        self.use_google()
        self.assertEqual(google_gmail.connected(), ["work", "shopping"])
        self.use_google(shopping=False)
        self.assertEqual(google_gmail.connected(), ["work"])

    def test_without_the_client_values_nothing_is_connected(self):
        self.use_google()
        with mock.patch.object(config, "GOOGLE_CLIENT_SECRET", ""):
            self.assertEqual(google_gmail.connected(), [])

    def test_only_the_work_and_shopping_accounts_exist(self):
        self.assertEqual(sorted(google_gmail.refresh_tokens()), ["shopping", "work"])
        self.assertEqual(sorted(google_auth.ACCOUNTS), ["shopping", "work"])
        self.assertEqual(sorted(google_gmail.SIGNIN_COMMANDS), ["shopping", "work"])


class ThroughTheToolAndTheLoop(GmailCase):
    SEARCH = {"action": "search", "query": "statement OR order", "message_id": None, "account": None, "reason": "Asked."}

    def ask(self, model: FakeModel) -> dict:
        return agent.run_agent(
            "Anything about my order?", NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=ApprovalQueue()
        )

    def test_a_finance_email_from_real_gmail_never_reaches_claude(self):
        self.use_google(emails=[SHIPPED, STATEMENT, SLIDES], labels=LABELS)
        model = FakeModel([tool_call("gmail_search", self.SEARCH), answer("Your order has shipped.")])

        self.ask(model)

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        result = json.loads(tool_result["content"])
        self.assertEqual([email["id"] for email in result["emails"]], [SHIPPED["id"], SHIPPED["id"]])
        self.assertEqual({email["account"] for email in result["emails"]}, {"work", "shopping"})
        self.assertEqual(result["left_out"], 4)
        for private in ("Harbor", "1,234.56", "Slides", "Theo"):
            self.assertNotIn(private, tool_result["content"])
        self.assertEqual(result["emails"][0]["date"], "2026-03-03T10:00-05:00")

    def test_with_no_sign_in_claude_is_told_and_google_is_never_called(self):
        google = self.use_google(shopping=False, emails=[SHIPPED], labels=LABELS)
        model = FakeModel([tool_call("gmail_search", self.SEARCH), answer("Email isn't connected.")])

        with mock.patch.object(config, "GOOGLE_REFRESH_TOKEN", ""):
            self.ask(model)

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertIs(tool_result["is_error"], True)
        self.assertEqual(tool_result["content"], gmail_tool.NOT_CONNECTED)
        self.assertEqual(google.requests, [])

    def test_the_server_log_holds_no_search_words_email_text_or_tokens(self):
        self.use_google(emails=[SHIPPED], labels=LABELS)
        read = {"action": "read", "query": None, "message_id": SHIPPED["id"], "account": "work", "reason": "Asked."}
        model = FakeModel([tool_call("gmail_search", self.SEARCH), tool_call("gmail_search", read), answer("Thursday.")])

        with self.assertLogs(level="INFO") as logs:
            self.ask(model)

        written = "\n".join(logs.output)
        self.assertIn("agent: ran gmail_search", written)
        for content in (
            "statement", "Juniper", "Thursday", SHIPPED["id"], "gmail.googleapis.com", "made-up-access",
            "made-up-refresh-token", "made-up-shopping-refresh",
        ):
            self.assertNotIn(content, written)


class Settings(unittest.TestCase):
    def reload_config(self, **settings):
        with mock.patch.dict(os.environ, settings):
            importlib.reload(config)

    def setUp(self):
        self.addCleanup(self.reload_config)

    def test_the_server_starts_without_the_shopping_token_or_a_skip_list(self):
        self.reload_config(GOOGLE_SHOPPING_REFRESH_TOKEN="", GMAIL_SKIP_SENDERS="", GMAIL_SKIP_LABELS="")
        self.assertEqual(config.GOOGLE_SHOPPING_REFRESH_TOKEN, "")
        self.assertEqual((config.GMAIL_SKIP_SENDERS, config.GMAIL_SKIP_LABELS), ([], []))

    def test_the_skip_lists_are_comma_separated_and_case_does_not_matter(self):
        self.reload_config(
            GOOGLE_SHOPPING_REFRESH_TOKEN=" made-up-token ",
            GMAIL_SKIP_SENDERS="FirstHarborBank.example, payroll@brightworks.example ,,",
            GMAIL_SKIP_LABELS="Finance, Taxes",
        )
        self.assertEqual(config.GOOGLE_SHOPPING_REFRESH_TOKEN, "made-up-token")
        self.assertEqual(config.GMAIL_SKIP_SENDERS, ["firstharborbank.example", "payroll@brightworks.example"])
        self.assertEqual(config.GMAIL_SKIP_LABELS, ["finance", "taxes"])


if __name__ == "__main__":
    unittest.main()
