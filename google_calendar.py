"""My real calendar: lists events from my primary Google Calendar. Read-only: nothing here can write."""
import datetime as dt
from zoneinfo import ZoneInfo

import httpx

import config
import google_auth
from errors import ToolError

EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
PAGE_SIZE = 250


def list_events(start_date: dt.date, end_date: dt.date, local_tz: ZoneInfo, today: dt.date) -> list[dict]:
    token = google_auth.access_token(
        config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET, config.GOOGLE_REFRESH_TOKEN
    )
    first_moment = dt.datetime.combine(start_date, dt.time.min, tzinfo=local_tz)
    after_last_day = dt.datetime.combine(end_date + dt.timedelta(days=1), dt.time.min, tzinfo=local_tz)
    try:
        response = google_auth.http.get(
            EVENTS_URL,
            headers={"Authorization": f"Bearer {token}"},
            params={
                "timeMin": first_moment.isoformat(),
                "timeMax": after_last_day.isoformat(),
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": str(PAGE_SIZE),
                "fields": "items(id,summary,start,end)",
            },
        )
    except httpx.HTTPError as error:
        raise ToolError("Couldn't reach Google Calendar. Try once more, then tell the user.") from error

    if response.status_code == 401:
        google_auth.forget_access_token()
        raise ToolError(google_auth.SIGN_IN_AGAIN)
    if response.status_code != 200:
        raise ToolError(
            f"Google Calendar returned an error ({response.status_code}). Calling the tool again won't help: "
            "tell the user the calendar couldn't be read."
        )

    return [
        {
            "id": item["id"],
            "title": item.get("summary") or "(no title)",
            "start": to_local(item["start"], local_tz),
            "end": to_local(item["end"], local_tz),
        }
        for item in response.json().get("items", [])
    ]


def to_local(when: dict, local_tz: ZoneInfo) -> str:
    if "dateTime" in when:
        return dt.datetime.fromisoformat(when["dateTime"]).astimezone(local_tz).isoformat()
    # An all-day event has a date and no time: it becomes midnight to midnight (Google's end date is the day after).
    return dt.datetime.combine(dt.date.fromisoformat(when["date"]), dt.time.min, tzinfo=local_tz).isoformat()
