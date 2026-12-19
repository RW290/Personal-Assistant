"""My calendar through Google's Calendar MCP server: the same functions as google_calendar, so the tools don't change."""
import datetime as dt
from zoneinfo import ZoneInfo

from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_auth, google_calendar, google_mcp
from backend.services.google_calendar import NO_SUCH_EVENT, NOT_CONNECTED, to_local

PAGE_SIZE = 250
MAX_PAGES = 4


def call(tool: str, arguments: dict, failed: str) -> dict:
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET and config.GOOGLE_REFRESH_TOKEN):
        raise ToolError(NOT_CONNECTED)
    try:
        return google_mcp.call("calendar", tool, arguments, config.GOOGLE_REFRESH_TOKEN,
                               google_auth.SIGN_IN_AGAIN, failed)
    except LookupError as error:
        raise ToolError(NO_SUCH_EVENT) from error


def local(moment: dt.datetime, time_zone: str) -> str:
    if moment.tzinfo is not None:
        moment = moment.astimezone(ZoneInfo(time_zone))
    return moment.replace(tzinfo=None).isoformat(timespec="seconds")


def zone_name(local_tz) -> str:
    return getattr(local_tz, "key", str(local_tz))


def list_events(start_date: dt.date, end_date: dt.date, local_tz: ZoneInfo, today: dt.date) -> list[dict]:
    arguments = {
        "startTime": f"{start_date.isoformat()}T00:00:00",
        "endTime": f"{(end_date + dt.timedelta(days=1)).isoformat()}T00:00:00",
        "timeZone": zone_name(local_tz),
        "orderBy": "startTime",
        "pageSize": PAGE_SIZE,
    }
    items = []
    for _ in range(MAX_PAGES):
        page = call("list_events", arguments, "the calendar couldn't be read")
        items += page.get("events", [])
        if not page.get("nextPageToken"):
            break
        arguments = {**arguments, "pageToken": page["nextPageToken"]}
    return [
        {
            "id": item["id"],
            "title": item.get("summary") or "(no title)",
            "start": to_local(item["start"], local_tz),
            "end": to_local(item["end"], local_tz),
        }
        for item in items
        if item.get("status") != "cancelled"
    ]


def add_event(title: str, start: dt.datetime, end: dt.datetime, time_zone: str) -> dict:
    made = call(
        "create_event",
        {"summary": title, "startTime": local(start, time_zone), "endTime": local(end, time_zone), "timeZone": time_zone},
        "the event may not have been added",
    )
    if not made.get("id"):
        raise ToolError("Google Calendar didn't confirm the new event, so it may not have been added. Tell the user.")
    return {"id": made["id"], "title": title, "start": start.isoformat(), "end": end.isoformat()}


def get_event(event_id: str, local_tz: ZoneInfo, today: dt.date) -> dict:
    item = call("get_event", {"eventId": event_id}, "the event couldn't be read")
    if not item.get("id") or item.get("status") == "cancelled":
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
    changes = {"eventId": event_id}
    if title is not None:
        changes["summary"] = title
    if start is not None and end is not None:
        changes.update({"startTime": local(start, time_zone), "endTime": local(end, time_zone), "timeZone": time_zone})
    call("update_event", changes, "the event may not have been changed")


def delete_event(event_id: str) -> None:
    # Deleting needs Google's own confirmation form on the MCP server, which this client can't show yet.
    google_calendar.delete_event(event_id)
