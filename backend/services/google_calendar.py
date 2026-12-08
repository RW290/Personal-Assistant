"""My real calendar: lists the events on my primary Google Calendar, and adds, changes or deletes one after I approve it."""
import datetime as dt
from zoneinfo import ZoneInfo

import httpx

from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_auth

EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
PAGE_SIZE = 250

NOT_CONNECTED = (
    "Google Calendar isn't connected: the server has no Google sign-in yet. Calling the tool again won't "
    "help: tell the user to run scripts/google_signin.py and save the three Google values."
)

NO_SUCH_EVENT = (
    "That event isn't on the calendar: it may have been deleted already, or the id is wrong. Nothing was "
    "changed. List the calendar again to get the event's current id."
)


def access_token() -> str:
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET and config.GOOGLE_REFRESH_TOKEN):
        raise ToolError(NOT_CONNECTED)
    return google_auth.access_token(config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET, config.GOOGLE_REFRESH_TOKEN)


def list_events(start_date: dt.date, end_date: dt.date, local_tz: ZoneInfo, today: dt.date) -> list[dict]:
    token = access_token()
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


def add_event(title: str, start: dt.datetime, end: dt.datetime, time_zone: str) -> dict:
    token = access_token()
    try:
        response = google_auth.http.post(
            EVENTS_URL,
            headers={"Authorization": f"Bearer {token}"},
            params={"fields": "id"},
            json={
                "summary": title,
                "start": {"dateTime": start.isoformat(), "timeZone": time_zone},
                "end": {"dateTime": end.isoformat(), "timeZone": time_zone},
            },
        )
    except httpx.HTTPError as error:
        raise ToolError("Couldn't reach Google Calendar, so the event may not have been added.") from error

    if response.status_code == 401:
        google_auth.forget_access_token()
        raise ToolError(google_auth.SIGN_IN_AGAIN)
    if response.status_code == 403:
        raise ToolError(google_auth.NOT_ALLOWED_TO_WRITE)
    if response.status_code != 200:
        raise ToolError(f"Google Calendar returned an error ({response.status_code}), so the event was not added.")
    return {"id": response.json()["id"], "title": title, "start": start.isoformat(), "end": end.isoformat()}


def one_event(method: str, event_id: str, unreachable: str, **request) -> httpx.Response:
    token = access_token()
    try:
        response = google_auth.http.request(
            method, f"{EVENTS_URL}/{event_id}", headers={"Authorization": f"Bearer {token}"}, **request
        )
    except httpx.HTTPError as error:
        raise ToolError(unreachable) from error

    if response.status_code == 401:
        google_auth.forget_access_token()
        raise ToolError(google_auth.SIGN_IN_AGAIN)
    if response.status_code == 403 and method != "GET":
        raise ToolError(google_auth.NOT_ALLOWED_TO_WRITE)
    if response.status_code in (404, 410):
        raise ToolError(NO_SUCH_EVENT)
    return response


def get_event(event_id: str, local_tz: ZoneInfo, today: dt.date) -> dict:
    response = one_event(
        "GET",
        event_id,
        "Couldn't reach Google Calendar. Try once more, then tell the user.",
        params={"fields": "id,summary,start,end,status"},
    )
    if response.status_code != 200:
        raise ToolError(
            f"Google Calendar returned an error ({response.status_code}). Calling the tool again won't help: "
            "tell the user the event couldn't be read."
        )
    item = response.json()
    if item.get("status") == "cancelled":
        raise ToolError(NO_SUCH_EVENT)
    return {
        "id": item["id"],
        "title": item.get("summary") or "(no title)",
        "start": to_local(item["start"], local_tz),
        "end": to_local(item["end"], local_tz),
        "all_day": "date" in item["start"],
    }


def update_event(
    event_id: str, title: str | None, start: dt.datetime | None, end: dt.datetime | None, time_zone: str | None
) -> None:
    changes = {}
    if title is not None:
        changes["summary"] = title
    if start is not None and end is not None:
        changes["start"] = {"dateTime": start.isoformat(), "timeZone": time_zone}
        changes["end"] = {"dateTime": end.isoformat(), "timeZone": time_zone}
    response = one_event(
        "PATCH",
        event_id,
        "Couldn't reach Google Calendar, so the event may not have been changed.",
        params={"fields": "id"},
        json=changes,
    )
    if response.status_code != 200:
        raise ToolError(f"Google Calendar returned an error ({response.status_code}), so the event was not changed.")


def delete_event(event_id: str) -> None:
    response = one_event(
        "DELETE", event_id, "Couldn't reach Google Calendar, so the event may not have been deleted."
    )
    if response.status_code not in (200, 204):
        raise ToolError(f"Google Calendar returned an error ({response.status_code}), so the event was not deleted.")


def to_local(when: dict, local_tz: ZoneInfo) -> str:
    if "dateTime" in when:
        return dt.datetime.fromisoformat(when["dateTime"]).astimezone(local_tz).isoformat()
    # An all-day event has a date and no time: it becomes midnight to midnight (Google's end date is the day after).
    return dt.datetime.combine(dt.date.fromisoformat(when["date"]), dt.time.min, tzinfo=local_tz).isoformat()
