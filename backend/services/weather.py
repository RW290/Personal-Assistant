"""The weather for a place, from Open-Meteo's own forecast API. No key, and nothing about the place is kept."""
import datetime as dt
from zoneinfo import ZoneInfo

import httpx

from backend.core.errors import ToolError

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DAYS = 7

http = httpx.Client(timeout=10)

# The World Meteorological Organization's weather codes, as Open-Meteo returns them.
SKIES = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "freezing fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "freezing drizzle",
    57: "freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "freezing rain",
    67: "freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light rain showers",
    81: "rain showers",
    82: "heavy rain showers",
    85: "snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with hail",
}


def sky(code: int) -> str:
    return SKIES.get(code, "unknown")


def forecast(latitude: float, longitude: float, local_tz: ZoneInfo) -> dict:
    try:
        response = http.get(
            FORECAST_URL,
            params={
                "latitude": str(latitude),
                "longitude": str(longitude),
                "current": "temperature_2m,weather_code",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "temperature_unit": "fahrenheit",
                "timezone": local_tz.key,
                "forecast_days": str(DAYS),
            },
        )
    except httpx.HTTPError as error:
        raise ToolError("Couldn't reach the weather service. Try once more, then tell the user.") from error
    if response.status_code != 200:
        raise ToolError(
            f"The weather service returned an error ({response.status_code}). Calling the tool again won't "
            "help: tell the user the weather couldn't be read."
        )

    found = response.json()
    now, daily = found["current"], found["daily"]
    return {
        "now": {"temperature_f": round(now["temperature_2m"]), "sky": sky(now["weather_code"])},
        "days": [
            {
                "date": dt.date.fromisoformat(day).isoformat(),
                "sky": sky(code),
                "high_f": round(high),
                "low_f": round(low),
                "chance_of_rain_or_snow_percent": chance,
            }
            for day, code, high, low, chance in zip(
                daily["time"],
                daily["weather_code"],
                daily["temperature_2m_max"],
                daily["temperature_2m_min"],
                daily["precipitation_probability_max"],
            )
        ],
    }
