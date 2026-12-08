"""Made-up weather that stands in for Open-Meteo in tests and demos. It remembers where it was asked about."""
import datetime as dt
from zoneinfo import ZoneInfo

DAYS = 7
SKIES = ["partly cloudy", "rain", "clear", "clear", "overcast", "light snow", "clear"]
ASKED = []


def forecast(latitude: float, longitude: float, local_tz: ZoneInfo) -> dict:
    ASKED.append((latitude, longitude))
    today = dt.datetime.now(local_tz).date()
    return {
        "now": {"temperature_f": 48, "sky": "partly cloudy"},
        "days": [
            {
                "date": (today + dt.timedelta(days=offset)).isoformat(),
                "sky": sky,
                "high_f": 55 - offset,
                "low_f": 38 - offset,
                "chance_of_rain_or_snow_percent": 80 if "rain" in sky or "snow" in sky else 10,
            }
            for offset, sky in enumerate(SKIES)
        ],
    }
