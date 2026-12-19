"""A small MCP client over Streamable HTTP: opens a session with a server (initialize), then calls its tools."""
import itertools
import json

import httpx

PROTOCOL_VERSION = "2025-11-25"
CLIENT_INFO = {"name": "personal-assistant", "version": "1.0"}
ACCEPT = "application/json, text/event-stream"


class McpError(Exception):
    """The server refused the request or the tool reported an error. `status` is the HTTP status, if any."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Session:
    def __init__(self, url: str, http: httpx.Client):
        self.url = url
        self.http = http
        self.session_id = ""
        self.version = PROTOCOL_VERSION
        self.ids = itertools.count(1)

    def headers(self, token: str) -> dict:
        headers = {"Authorization": f"Bearer {token}", "Accept": ACCEPT, "Content-Type": "application/json",
                   "MCP-Protocol-Version": self.version}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def post(self, token: str, message: dict) -> httpx.Response:
        try:
            response = self.http.post(self.url, headers=self.headers(token), json=message)
        except httpx.HTTPError as error:
            raise McpError("unreachable") from error
        if response.status_code >= 400:
            raise McpError(response.text[:500], response.status_code)
        return response

    def request(self, token: str, method: str, params: dict) -> dict:
        number = next(self.ids)
        response = self.post(token, {"jsonrpc": "2.0", "id": number, "method": method, "params": params})
        reply = answer_to(response, number)
        if "error" in reply:
            raise McpError(str(reply["error"].get("message", "error")))
        return reply.get("result", {})

    def open(self, token: str) -> None:
        self.session_id = ""
        self.version = PROTOCOL_VERSION
        number = next(self.ids)
        response = self.post(token, {
            "jsonrpc": "2.0", "id": number, "method": "initialize",
            "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
        })
        self.session_id = response.headers.get("mcp-session-id", "")
        reply = answer_to(response, number)
        if "error" in reply:
            raise McpError(str(reply["error"].get("message", "error")))
        self.version = reply.get("result", {}).get("protocolVersion", PROTOCOL_VERSION)
        self.post(token, {"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call_tool(self, token: str, name: str, arguments: dict) -> dict:
        if not self.session_id:
            self.open(token)
        try:
            result = self.request(token, "tools/call", {"name": name, "arguments": arguments})
        except McpError as error:
            # A server forgets old sessions and answers 404: start a new one and try once more.
            if error.status != 404:
                raise
            self.open(token)
            result = self.request(token, "tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise McpError(text_of(result) or "the tool reported an error")
        return contents(result)


def answer_to(response: httpx.Response, number: int) -> dict:
    if "text/event-stream" not in response.headers.get("content-type", ""):
        return response.json()
    for line in response.text.splitlines():
        if line.startswith("data:"):
            message = json.loads(line[5:].strip() or "{}")
            if message.get("id") == number:
                return message
    raise McpError("the server's stream ended without an answer")


def text_of(result: dict) -> str:
    return "\n".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text").strip()


def contents(result: dict) -> dict:
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    text = text_of(result)
    try:
        found = json.loads(text) if text else {}
    except ValueError:
        return {"text": text}
    return found if isinstance(found, dict) else {"items": found}
