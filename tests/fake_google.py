"""A scripted stand-in for Google's servers, so the Google calendar code can be tested with no sign-in."""
import httpx

import google_auth


class FakeGoogle:
    def __init__(self, events: list | None = None, token_reply=None, events_reply=None, add_reply=None):
        self.events = events or []
        self.add_reply = add_reply
        self.token_reply = token_reply or httpx.Response(200, json={"access_token": "made-up-access", "expires_in": 3600})
        self.events_reply = events_reply
        self.requests = []
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url) == google_auth.TOKEN_URL:
            return self.token_reply
        if request.method == "POST":
            return self.add_reply or httpx.Response(200, json={"id": "made-up-new-id"})
        return self.events_reply or httpx.Response(200, json={"items": self.events})

    def calendar_requests(self) -> list:
        return [request for request in self.requests if request.url.host == "www.googleapis.com"]


def timed(event_id: str, title: str, start: str, end: str) -> dict:
    return {"id": event_id, "summary": title, "start": {"dateTime": start}, "end": {"dateTime": end}}


def all_day(event_id: str, title: str, first_day: str, day_after: str) -> dict:
    return {"id": event_id, "summary": title, "start": {"date": first_day}, "end": {"date": day_after}}
