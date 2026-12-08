"""The real calendar source, against a scripted fake Google. No sign-in, no network."""
import datetime as dt
import importlib
import json
import os
import unittest
from unittest import mock
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

import httpx

from backend.core import agent, config
from backend.core.action_log import ActionLog
from backend.core.errors import ToolError
from backend.services import google_auth, google_calendar
from backend.tools import calendar_tool
from backend.tools.calendar_tool import ListEventsInput
from tests.fake_google import FakeGoogle, all_day, timed
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
TODAY = dt.date(2026, 3, 4)
FRIDAY = dt.date(2026, 3, 6)
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
FRIDAY_CALL = {"start_date": "2026-03-06", "end_date": "2026-03-06", "reason": "The user asked about Friday."}

DINNER = timed("made-up-id-1", "Dinner with Alex Moreau", "2026-03-06T16:00:00-08:00", "2026-03-06T18:00:00-08:00")
EXPIRED = httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})


class GoogleCase(unittest.TestCase):
    def use_google(self, **replies) -> FakeGoogle:
        google = FakeGoogle(**replies)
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


class ReadingEvents(GoogleCase):
    def test_a_timed_event_comes_back_in_the_time_zone_of_the_request(self):
        self.use_google(events=[DINNER])

        events = google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)

        self.assertEqual(
            events,
            [
                {
                    "id": "made-up-id-1",
                    "title": "Dinner with Alex Moreau",
                    "start": "2026-03-06T19:00:00-05:00",
                    "end": "2026-03-06T21:00:00-05:00",
                }
            ],
        )

    def test_an_empty_day_gives_an_empty_list(self):
        self.use_google(events=[])
        self.assertEqual(google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY), [])

    def test_an_all_day_event_runs_from_midnight_to_midnight(self):
        self.use_google(events=[all_day("made-up-id-2", "Maya Okafor's birthday", "2026-03-06", "2026-03-07")])

        (event,) = google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)

        self.assertEqual(event["start"], "2026-03-06T00:00:00-05:00")
        self.assertEqual(event["end"], "2026-03-07T00:00:00-05:00")

    def test_an_event_with_no_title_still_has_one(self):
        untitled = {"id": "made-up-id-3", "start": {"date": "2026-03-06"}, "end": {"date": "2026-03-07"}}
        self.use_google(events=[untitled])
        (event,) = google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)
        self.assertEqual(event["title"], "(no title)")

    def test_it_asks_google_for_whole_days_in_my_time_zone_and_only_four_fields(self):
        google = self.use_google(events=[DINNER])

        google_calendar.list_events(FRIDAY, dt.date(2026, 3, 8), NEW_YORK, TODAY)

        (request,) = google.calendar_requests()
        self.assertEqual(request.url.path, "/calendar/v3/calendars/primary/events")
        self.assertEqual(request.headers["Authorization"], "Bearer made-up-access")
        asked = dict(request.url.params)
        self.assertEqual(asked["timeMin"], "2026-03-06T00:00:00-05:00")
        # March 8, 2026 is when daylight saving time starts, so the day after it has a different offset.
        self.assertEqual(asked["timeMax"], "2026-03-09T00:00:00-04:00")
        self.assertEqual(asked["singleEvents"], "true")
        self.assertEqual(asked["orderBy"], "startTime")
        self.assertEqual(asked["fields"], "items(id,summary,start,end)")

    def test_listing_only_ever_reads(self):
        google = self.use_google(events=[DINNER])
        google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)
        self.assertEqual([request.method for request in google.calendar_requests()], ["GET"])

    def test_the_calendar_permission_is_only_events_on_calendars_i_own(self):
        self.assertEqual(google_auth.CALENDAR, "https://www.googleapis.com/auth/calendar.events.owned")

    def test_the_access_token_is_fetched_once_and_reused(self):
        google = self.use_google(events=[DINNER])

        google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)
        google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)

        token_requests = [request for request in google.requests if str(request.url) == google_auth.TOKEN_URL]
        self.assertEqual(len(token_requests), 1)
        sent = parse_qs(token_requests[0].content.decode())
        self.assertEqual(sent["grant_type"], ["refresh_token"])
        self.assertEqual(sent["refresh_token"], ["made-up-refresh-token"])
        self.assertEqual(len(google.calendar_requests()), 2)

    def test_google_is_asked_for_more_events_than_the_tool_returns(self):
        self.assertGreater(google_calendar.PAGE_SIZE, calendar_tool.MAX_EVENTS)


class WhenGoogleSaysNo(GoogleCase):
    def assert_tool_error(self, mentions: str, **replies) -> FakeGoogle:
        google = self.use_google(**replies)
        with self.assertRaises(ToolError) as caught:
            google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)
        self.assertIn(mentions, str(caught.exception))
        return google

    def test_an_expired_sign_in_says_to_run_the_sign_in_script_again(self):
        google = self.assert_tool_error("scripts/google_signin.py", token_reply=EXPIRED)
        self.assertEqual(google.calendar_requests(), [])

    def test_a_rejected_access_token_says_the_same_and_is_forgotten(self):
        google = self.assert_tool_error("scripts/google_signin.py", events_reply=httpx.Response(401, json={}))
        with self.assertRaises(ToolError):
            google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)
        token_requests = [request for request in google.requests if str(request.url) == google_auth.TOKEN_URL]
        self.assertEqual(len(token_requests), 2)

    def test_a_wrong_client_secret_is_named(self):
        self.assert_tool_error("GOOGLE_CLIENT_SECRET", token_reply=httpx.Response(401, json={"error": "invalid_client"}))

    def test_another_google_error_gives_the_status_and_nothing_from_the_reply(self):
        reply = httpx.Response(403, json={"error": {"message": "a private detail from Google"}})
        google = self.use_google(events_reply=reply)
        with self.assertRaises(ToolError) as caught:
            google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)
        self.assertIn("403", str(caught.exception))
        self.assertNotIn("private detail", str(caught.exception))
        self.assertEqual(len(google.calendar_requests()), 1)

    def test_no_network_is_a_tool_error_too(self):
        def unplugged(request):
            raise httpx.ConnectError("no network")

        self.use_google()
        swap = mock.patch.object(google_auth, "http", httpx.Client(transport=httpx.MockTransport(unplugged)))
        swap.start()
        self.addCleanup(swap.stop)

        with self.assertRaises(ToolError) as caught:
            google_calendar.list_events(FRIDAY, FRIDAY, NEW_YORK, TODAY)
        self.assertIn("Couldn't reach Google", str(caught.exception))


class AddingAnEvent(GoogleCase):
    START = dt.datetime(2026, 3, 6, 19, 0, tzinfo=NEW_YORK)
    END = dt.datetime(2026, 3, 6, 21, 0, tzinfo=NEW_YORK)

    def add(self) -> dict:
        return google_calendar.add_event("Dinner with Alex Moreau", self.START, self.END, "America/New_York")

    def test_it_sends_google_the_title_the_times_and_the_zone_once(self):
        google = self.use_google()

        event = self.add()

        (request,) = google.calendar_requests()
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url).split("?")[0], google_calendar.EVENTS_URL)
        self.assertEqual(
            json.loads(request.content),
            {
                "summary": "Dinner with Alex Moreau",
                "start": {"dateTime": "2026-03-06T19:00:00-05:00", "timeZone": "America/New_York"},
                "end": {"dateTime": "2026-03-06T21:00:00-05:00", "timeZone": "America/New_York"},
            },
        )
        self.assertEqual(event["id"], "made-up-new-id")

    def test_a_sign_in_that_may_only_read_says_to_sign_in_again(self):
        self.use_google(add_reply=httpx.Response(403, json={"error": {"message": "a private detail from Google"}}))

        with self.assertRaises(ToolError) as caught:
            self.add()

        self.assertIn("scripts/google_signin.py", str(caught.exception))
        self.assertNotIn("private detail", str(caught.exception))

    def test_an_expired_sign_in_adds_nothing(self):
        google = self.use_google(token_reply=EXPIRED)

        with self.assertRaises(ToolError):
            self.add()

        self.assertEqual(google.calendar_requests(), [])

    def test_another_google_error_says_the_event_was_not_added(self):
        self.use_google(add_reply=httpx.Response(500, json={}))

        with self.assertRaises(ToolError) as caught:
            self.add()

        self.assertIn("was not added", str(caught.exception))


class ThroughTheToolAndTheLoop(GoogleCase):
    def use_google_calendar(self, **replies) -> FakeGoogle:
        swap = mock.patch.object(calendar_tool, "CALENDAR", google_calendar)
        swap.start()
        self.addCleanup(swap.stop)
        return self.use_google(**replies)

    def test_the_tool_returns_the_same_shape_as_with_the_made_up_calendar(self):
        self.use_google_calendar(events=[DINNER])

        result = json.loads(calendar_tool.list_events(ListEventsInput(**FRIDAY_CALL), NEW_YORK, NOW))

        self.assertEqual(sorted(result), ["events", "truncated"])
        self.assertIs(result["truncated"], False)
        (event,) = result["events"]
        self.assertEqual(sorted(event), ["end", "id", "start", "title"])

    def test_more_events_than_the_cap_are_cut_and_marked(self):
        many = [
            timed(f"made-up-id-{i}", f"Event {i}", "2026-03-06T09:00:00-05:00", "2026-03-06T09:30:00-05:00")
            for i in range(calendar_tool.MAX_EVENTS + 5)
        ]
        self.use_google_calendar(events=many)

        result = json.loads(calendar_tool.list_events(ListEventsInput(**FRIDAY_CALL), NEW_YORK, NOW))

        self.assertEqual(len(result["events"]), calendar_tool.MAX_EVENTS)
        self.assertIs(result["truncated"], True)

    def test_an_expired_sign_in_goes_back_to_the_model_as_a_clear_error(self):
        self.use_google_calendar(token_reply=EXPIRED)
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Your Google sign-in has expired.")])

        result = agent.run_agent("What's on Friday?", NEW_YORK, client=model, now=NOW, actions=ActionLog())

        self.assertEqual(result["answer"], "Your Google sign-in has expired.")
        (failed,) = model.requests[1]["messages"][-1]["content"]
        self.assertIs(failed["is_error"], True)
        self.assertIn("scripts/google_signin.py", failed["content"])

    def test_no_sign_in_at_all_goes_back_to_the_model_without_calling_google(self):
        google = self.use_google_calendar()
        swap = mock.patch.object(config, "GOOGLE_REFRESH_TOKEN", "")
        swap.start()
        self.addCleanup(swap.stop)
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Google Calendar isn't connected.")])

        agent.run_agent("What's on Friday?", NEW_YORK, client=model, now=NOW, actions=ActionLog())

        (failed,) = model.requests[1]["messages"][-1]["content"]
        self.assertIs(failed["is_error"], True)
        self.assertIn("isn't connected", failed["content"])
        self.assertEqual(google.requests, [])

    def test_the_server_log_holds_no_dates_titles_or_tokens(self):
        self.use_google_calendar(events=[DINNER])
        model = FakeModel([tool_call("calendar_list_events", FRIDAY_CALL), answer("Dinner at 7 pm.")])

        with self.assertLogs(level="INFO") as logs:
            agent.run_agent("What's on Friday?", NEW_YORK, client=model, now=NOW, actions=ActionLog())

        written = "\n".join(logs.output)
        self.assertIn("agent: ran calendar_list_events", written)
        for content in ("2026-03-06", "timeMin", "Alex Moreau", "made-up-access", "made-up-refresh-token"):
            self.assertNotIn(content, written)


class Settings(unittest.TestCase):
    def reload_config(self, **settings):
        google = {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "", "GOOGLE_REFRESH_TOKEN": ""}
        with mock.patch.dict(os.environ, {**google, **settings}):
            importlib.reload(config)

    def setUp(self):
        self.addCleanup(self.reload_config)

    def test_the_server_starts_without_the_google_values(self):
        self.reload_config()
        self.assertEqual(config.GOOGLE_REFRESH_TOKEN, "")

    def test_the_google_values_are_read_when_they_are_set(self):
        self.reload_config(
            GOOGLE_CLIENT_ID="made-up-id",
            GOOGLE_CLIENT_SECRET="made-up-secret",
            GOOGLE_REFRESH_TOKEN="made-up-token",
        )
        self.assertEqual(config.GOOGLE_REFRESH_TOKEN, "made-up-token")


if __name__ == "__main__":
    unittest.main()
