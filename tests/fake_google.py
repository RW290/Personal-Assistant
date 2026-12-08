"""A scripted stand-in for Google's servers, so the Google calendar and Gmail code can be tested with no sign-in."""
import base64
import datetime as dt
from urllib.parse import parse_qs
import httpx

from backend.services import google_auth


class FakeGoogle:
    def __init__(
        self,
        events: list | None = None,
        token_reply=None,
        events_reply=None,
        add_reply=None,
        emails: list | None = None,
        more_emails: bool = False,
        gmail_reply=None,
        one_reply=None,
    ):
        self.events = events or []
        self.emails = emails or []
        self.more_emails = more_emails
        self.gmail_reply = gmail_reply
        self.add_reply = add_reply
        self.one_reply = one_reply
        self.token_reply = token_reply
        self.events_reply = events_reply
        self.requests = []
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url) == google_auth.TOKEN_URL:
            return self.token_reply or self.access_for(request)
        if request.url.host == "gmail.googleapis.com":
            return self.gmail_reply or self.gmail(request)
        if not request.url.path.endswith("/events"):
            return self.one_reply or self.one_event(request)
        if request.method == "POST":
            return self.add_reply or httpx.Response(200, json={"id": "made-up-new-id"})
        return self.events_reply or httpx.Response(200, json={"items": self.events})

    def one_event(self, request: httpx.Request) -> httpx.Response:
        event_id = request.url.path.rsplit("/", 1)[-1]
        found = [event for event in self.events if event["id"] == event_id]
        if not found:
            return httpx.Response(404, json={"error": {"code": 404, "message": "Not Found"}})
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json=found[0])

    def access_for(self, request: httpx.Request) -> httpx.Response:
        # The work account keeps the old made-up token; any other refresh token gets one named after it.
        refresh_token = parse_qs(request.content.decode()).get("refresh_token", [""])[0]
        name = "made-up-access" if refresh_token in ("", "made-up-refresh-token") else f"access-for-{refresh_token}"
        return httpx.Response(200, json={"access_token": name, "expires_in": 3600})

    def gmail(self, request: httpx.Request) -> httpx.Response:
        last = request.url.path.rsplit("/", 1)[-1]
        if last == "messages":
            listing = {"messages": [{"id": email["id"]} for email in self.emails]} if self.emails else {}
            if self.more_emails:
                listing["nextPageToken"] = "made-up-page"
            return httpx.Response(200, json={**listing, "resultSizeEstimate": len(self.emails)})
        for email in self.emails:
            if email["id"] == last:
                return httpx.Response(200, json=email)
        return httpx.Response(404, json={"error": {"code": 404, "message": "Requested entity was not found."}})

    def calendar_requests(self) -> list:
        return [request for request in self.requests if request.url.host == "www.googleapis.com"]

    def gmail_requests(self) -> list:
        return [request for request in self.requests if request.url.host == "gmail.googleapis.com"]


def timed(event_id: str, title: str, start: str, end: str) -> dict:
    return {"id": event_id, "summary": title, "start": {"dateTime": start}, "end": {"dateTime": end}}


def all_day(event_id: str, title: str, first_day: str, day_after: str) -> dict:
    return {"id": event_id, "summary": title, "start": {"date": first_day}, "end": {"date": day_after}}


def encoded(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def gmail_message(
    email_id: str,
    sender: str,
    subject: str,
    plain: str = "",
    page: str = "",
    sent: str = "2026-03-03T15:00:00+00:00",
    to: str = "me@work.example",
) -> dict:
    """One email the way Gmail's API returns it. With both plain and page it is a two-part email."""
    parts = [
        {"mimeType": mime_type, "filename": "", "body": {"data": encoded(text)}}
        for mime_type, text in (("text/plain", plain), ("text/html", page))
        if text
    ]
    payload = parts[0] if len(parts) == 1 else {"mimeType": "multipart/alternative", "body": {"size": 0}, "parts": parts}
    headers = [("From", sender), ("To", to), ("Subject", subject)]
    return {
        "id": email_id,
        "labelIds": ["INBOX"],
        "snippet": (plain or "A page of HTML")[:60],
        "internalDate": str(int(dt.datetime.fromisoformat(sent).timestamp() * 1000)),
        "payload": {**payload, "headers": [{"name": name, "value": value} for name, value in headers if value]},
    }
