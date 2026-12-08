"""The weather: the Open-Meteo call against a scripted reply, the tool, the loop, and the location on both routes."""
import datetime as dt
import json
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient

from backend import main
from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue
from backend.core.config import ASSISTANT_TOKEN
from backend.core.errors import ToolError
from backend.services import weather
from backend.tools import weather_tool
from backend.tools.weather_tool import WeatherInput
from tests import fake_weather
from tests.fake_model import FakeModel, answer, tool_call

NEW_YORK = ZoneInfo("America/New_York")
NOW = dt.datetime(2026, 3, 4, 14, 30, tzinfo=NEW_YORK)
SIGNED_IN = {"X-Assistant-Token": ASSISTANT_TOKEN}
WEATHER_CALL = {"reason": "The user asked for a briefing."}
TODAY_CALL = {"start_date": "2026-03-04", "end_date": "2026-03-04", "reason": "The user asked for a briefing."}
MADE_UP_PLACE = (12.3, 45.7)
REPLY = {
    "current": {"time": "2026-03-04T14:30", "temperature_2m": 40.7, "weather_code": 0},
    "daily": {
        "time": ["2026-03-04", "2026-03-05"],
        "weather_code": [63, 3],
        "temperature_2m_max": [65.9, 46.6],
        "temperature_2m_min": [39.9, 35.1],
        "precipitation_probability_max": [100, 0],
    },
}


class TheWeatherService(unittest.TestCase):
    def use_reply(self, reply) -> list:
        requests = []

        def handle(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if isinstance(reply, Exception):
                raise reply
            return reply

        swap = mock.patch.object(weather, "http", httpx.Client(transport=httpx.MockTransport(handle)))
        swap.start()
        self.addCleanup(swap.stop)
        return requests

    def test_the_reply_becomes_plain_words_and_whole_degrees(self):
        self.use_reply(httpx.Response(200, json=REPLY))

        found = weather.forecast(*MADE_UP_PLACE, NEW_YORK)

        self.assertEqual(found["now"], {"temperature_f": 41, "sky": "clear"})
        self.assertEqual(
            found["days"],
            [
                {"date": "2026-03-04", "sky": "rain", "high_f": 66, "low_f": 40, "chance_of_rain_or_snow_percent": 100},
                {"date": "2026-03-05", "sky": "overcast", "high_f": 47, "low_f": 35, "chance_of_rain_or_snow_percent": 0},
            ],
        )

    def test_it_asks_for_that_place_in_my_time_zone_in_fahrenheit_with_no_key(self):
        (requests) = self.use_reply(httpx.Response(200, json=REPLY))

        weather.forecast(*MADE_UP_PLACE, NEW_YORK)

        (request,) = requests
        self.assertEqual(str(request.url).split("?")[0], "https://api.open-meteo.com/v1/forecast")
        sent = dict(request.url.params)
        self.assertEqual((sent["latitude"], sent["longitude"]), ("12.3", "45.7"))
        self.assertEqual((sent["timezone"], sent["temperature_unit"]), ("America/New_York", "fahrenheit"))
        self.assertNotIn("authorization", request.headers)

    def test_a_code_it_does_not_know_is_unknown_not_a_crash(self):
        self.use_reply(httpx.Response(200, json={**REPLY, "current": {**REPLY["current"], "weather_code": 42}}))

        self.assertEqual(weather.forecast(*MADE_UP_PLACE, NEW_YORK)["now"]["sky"], "unknown")

    def test_an_error_from_the_service_gives_the_status_and_nothing_else(self):
        self.use_reply(httpx.Response(500, text="made-up failure text"))

        with self.assertRaises(ToolError) as caught:
            weather.forecast(*MADE_UP_PLACE, NEW_YORK)
        self.assertIn("(500)", str(caught.exception))
        self.assertNotIn("made-up failure text", str(caught.exception))

    def test_no_network_is_a_tool_error(self):
        self.use_reply(httpx.ConnectError("made-up network failure"))

        with self.assertRaises(ToolError) as caught:
            weather.forecast(*MADE_UP_PLACE, NEW_YORK)
        self.assertIn("Couldn't reach the weather service", str(caught.exception))


class ThroughTheLoop(unittest.TestCase):
    def setUp(self):
        fake_weather.ASKED.clear()
        self.addCleanup(fake_weather.ASKED.clear)

    def run_agent(self, replies: list, location) -> tuple[dict, FakeModel]:
        model = FakeModel(replies)
        result = agent.run_agent(
            "Brief me", NEW_YORK, client=model, now=NOW, actions=ActionLog(), queue=ApprovalQueue(), location=location
        )
        return result, model

    def test_a_briefing_reads_the_weather_and_the_calendar(self):
        replies = [tool_call("weather_forecast", WEATHER_CALL), tool_call("calendar_list_events", TODAY_CALL), answer("48 and partly cloudy.")]

        result, model = self.run_agent(replies, MADE_UP_PLACE)

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertEqual(json.loads(tool_result["content"])["now"], {"temperature_f": 48, "sky": "partly cloudy"})
        self.assertEqual(fake_weather.ASKED, [MADE_UP_PLACE])
        self.assertEqual([call["tool"] for call in result["tool_calls"]], ["weather_forecast", "calendar_list_events"])
        self.assertEqual([card["kind"] for card in result["cards"]], ["event"])

    def test_the_place_is_never_in_what_the_model_is_sent(self):
        _, model = self.run_agent([tool_call("weather_forecast", WEATHER_CALL), answer("48 and partly cloudy.")], MADE_UP_PLACE)

        everything = json.dumps([model.requests[1]["system"], model.requests[1]["messages"]], default=str)
        self.assertNotIn("12.3", everything)
        self.assertNotIn("45.7", everything)

    def test_without_a_location_the_model_is_told_and_nothing_is_asked(self):
        _, model = self.run_agent([tool_call("weather_forecast", WEATHER_CALL), answer("I need your location.")], None)

        (tool_result,) = model.requests[1]["messages"][-1]["content"]
        self.assertTrue(tool_result["is_error"])
        self.assertIn("came without a location", tool_result["content"])
        self.assertEqual(fake_weather.ASKED, [])

    def test_the_tool_takes_nothing_but_a_reason(self):
        self.assertEqual(set(WeatherInput.model_json_schema()["properties"]), {"reason"})
        self.assertFalse(weather_tool.WEATHER_FORECAST["is_write"])


class TheLocationOnBothRoutes(unittest.TestCase):
    def setUp(self):
        self.server = TestClient(main.app)
        main.conversation.clear()
        self.addCleanup(main.conversation.clear)
        fake_weather.ASKED.clear()
        self.addCleanup(fake_weather.ASKED.clear)

    def use_model(self) -> None:
        model = FakeModel([tool_call("weather_forecast", WEATHER_CALL), answer("48 and partly cloudy.")])
        swap = mock.patch.object(agent, "claude", model)
        swap.start()
        self.addCleanup(swap.stop)

    def test_a_typed_request_carries_the_place_rounded_to_one_decimal(self):
        self.use_model()

        response = self.server.post(
            "/ask", json={"text": "Brief me", "latitude": 12.3456789, "longitude": 45.6543211}, headers=SIGNED_IN
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(fake_weather.ASKED, [(12.3, 45.7)])

    def test_a_spoken_request_carries_it_too(self):
        self.use_model()
        recording = {"file": ("recording.m4a", b"made-up audio bytes", "audio/m4a")}
        with mock.patch.object(main, "VOICE_MODE", "agent"), mock.patch.object(main, "transcribe", return_value="Brief me"):
            response = self.server.post(
                "/voice", files=recording, data={"latitude": "12.3456789", "longitude": "45.6543211"}, headers=SIGNED_IN
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(fake_weather.ASKED, [(12.3, 45.7)])

    def test_a_place_that_is_missing_or_not_a_place_is_no_place(self):
        for latitude, longitude in ((None, None), ("", ""), ("north", "west"), (91, 0), (0, 181), (12.3, None)):
            with self.subTest(latitude=latitude):
                self.assertIsNone(main.rough_place(latitude, longitude))

    def test_the_server_log_never_holds_the_place(self):
        self.use_model()

        with self.assertLogs("assistant", level="INFO") as logged:
            self.server.post("/ask", json={"text": "Brief me", "latitude": 12.3456789, "longitude": 45.6543211}, headers=SIGNED_IN)

        self.assertNotIn("12.3", "\n".join(logged.output))
        self.assertNotIn("45.", "\n".join(logged.output))


if __name__ == "__main__":
    unittest.main()
