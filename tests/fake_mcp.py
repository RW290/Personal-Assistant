"""A scripted stand-in for Google's MCP servers, so the MCP code can be tested with no sign-in and no network."""
import json

import httpx

from backend.services import google_auth


class FakeGoogleMcp:
    def __init__(self, tools: dict, stream: bool = False, text_only: bool = False):
        self.tools = tools
        self.stream = stream
        self.text_only = text_only
        self.requests = []
        self.calls = []
        self.sessions = 0
        self.forget_next_session = False
        self.reply = None
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        if str(request.url) == google_auth.TOKEN_URL:
            return httpx.Response(200, json={"access_token": "made-up-access", "expires_in": 3600})
        self.requests.append(request)
        message = json.loads(request.content)
        if message["method"] == "initialize":
            self.sessions += 1
            return self.answer(message, {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                                         "serverInfo": {"name": "fake"}}, {"Mcp-Session-Id": f"session-{self.sessions}"})
        if message["method"] == "notifications/initialized":
            return httpx.Response(202)
        if self.reply:
            return self.reply
        if self.forget_next_session:
            self.forget_next_session = False
            return httpx.Response(404, text="Session not found")
        name, arguments = message["params"]["name"], message["params"]["arguments"]
        self.calls.append((request.url.host, name, arguments))
        try:
            found = self.tools[name](arguments)
        except LookupError as error:
            return self.answer(message, {"content": [{"type": "text", "text": f"{error} not found"}], "isError": True})
        if self.text_only:
            return self.answer(message, {"content": [{"type": "text", "text": json.dumps(found)}]})
        return self.answer(message, {"content": [{"type": "text", "text": json.dumps(found)}], "structuredContent": found})

    def answer(self, message: dict, result: dict, headers: dict | None = None) -> httpx.Response:
        body = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        if self.stream:
            text = f"event: message\ndata: {json.dumps(body)}\n\n"
            return httpx.Response(200, text=text, headers={"content-type": "text/event-stream", **(headers or {})})
        return httpx.Response(200, json=body, headers=headers or {})

    def called(self, name: str) -> list[dict]:
        return [arguments for _, tool, arguments in self.calls if tool == name]
