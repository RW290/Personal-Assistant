"""The weather read tool, `weather_forecast`: what Claude sees, and the code that runs it."""
import datetime as dt
import json
from zoneinfo import ZoneInfo

import anthropic
from pydantic import BaseModel, ConfigDict, Field

from backend.core.errors import ToolError
from backend.services import weather

NAME = "weather_forecast"
SERVICE = "Weather"
WEATHER = weather

DESCRIPTION = f"""Reads the weather where the user is right now: the temperature and sky at \
this moment, and a forecast for today and the {weather.DAYS - 1} days after it. Use it for \
any question about the weather, what to wear or whether to bring an umbrella, and for a \
briefing. Never guess the weather or answer from memory: look here first. This tool only \
reads.

It takes no place. The place is the user's phone's rough location, which comes with their \
request, so you can't ask for the weather in another city. If the user asks about somewhere \
else, say you can only see the weather where they are.

The result is JSON. "now" has temperature_f and sky. "days" is a list, today first, and each \
day has a date as YYYY-MM-DD, the sky, high_f, low_f and chance_of_rain_or_snow_percent. \
Temperatures are in degrees Fahrenheit. It has no hour-by-hour forecast, no wind and no \
alerts, so say that if the user asks for them. If the request came without a location, the \
tool says so: tell the user, and don't call it again."""


class WeatherInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(description="One short sentence on why this call is needed.")


def forecast(arguments: WeatherInput, local_tz: ZoneInfo, now: dt.datetime, location: tuple | None) -> str:
    if location is None:
        raise ToolError(
            "This request came without a location, so the weather can't be read. Calling the tool again "
            "won't help: tell the user to allow location for the Shortcut or the web app and ask again."
        )
    return json.dumps(WEATHER.forecast(location[0], location[1], local_tz))


WEATHER_FORECAST = {
    "definition": {
        "name": NAME,
        "description": DESCRIPTION,
        "strict": True,
        "input_schema": anthropic.transform_schema(WeatherInput),
    },
    "input_model": WeatherInput,
    "run": forecast,
    "uses_location": True,
    "cards": lambda result: [],
    "is_write": False,
    "label": "Look at the weather",
    "service": SERVICE,
    "doing": "Checking the weather",
    "describe": lambda arguments: "Looked at the weather where you are",
}
