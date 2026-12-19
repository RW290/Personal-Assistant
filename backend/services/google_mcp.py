"""Google's own MCP servers for Calendar, Tasks, Gmail and Drive: one session per server and account, and Google's refusals turned into instructive errors."""
from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_auth
from backend.services.mcp_client import McpError, Session

# The self-mode endpoints: this client has no form elicitation, so it uses the tools that work without it.
SERVERS = {
    "calendar": "https://calendarmcp.googleapis.com/mcp/v1self",
    "tasks": "https://tasksmcp.googleapis.com/mcp/v1self",
    "gmail": "https://gmailmcp.googleapis.com/mcp/v1self",
    "drive": "https://drivemcp.googleapis.com/mcp/v1self",
}
NAMES = {"calendar": "Google Calendar", "tasks": "Google Tasks", "gmail": "Gmail", "drive": "Google Drive"}

NOT_SET_UP = (
    "Google refused the {name} MCP server. Calling the tool again won't help: tell the user to check three things "
    "in their Google Cloud project: the {name} MCP API is enabled, the OAuth client has \"Use this client for an "
    "AI-powered agent\" ticked, and they signed in again with scripts/google_signin.py after that."
)

_sessions = {}


def session(service: str, refresh_token: str) -> Session:
    key = (service, refresh_token)
    if key not in _sessions:
        _sessions[key] = Session(SERVERS[service], google_auth.http)
    return _sessions[key]


def forget_sessions() -> None:
    _sessions.clear()


def call(service: str, tool: str, arguments: dict, refresh_token: str, sign_in_again: str, failed: str) -> dict:
    """Calls one tool. sign_in_again is the error for an expired sign-in; failed says what didn't happen."""
    try:
        token = google_auth.access_token(config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET, refresh_token)
    except ToolError as error:
        if str(error) == google_auth.SIGN_IN_AGAIN:
            raise ToolError(sign_in_again) from error
        raise
    try:
        return session(service, refresh_token).call_tool(token, tool, arguments)
    except McpError as error:
        if error.status == 401:
            google_auth.forget_access_token()
            _sessions.pop((service, refresh_token), None)
            raise ToolError(sign_in_again) from error
        if error.status == 403:
            raise ToolError(NOT_SET_UP.format(name=NAMES[service])) from error
        if str(error) == "unreachable":
            raise ToolError(f"Couldn't reach {NAMES[service]}, so {failed}. Try once more, then tell the user.") from error
        if error.status is None and "not found" in str(error).lower():
            raise LookupError(str(error)) from error
        raise ToolError(f"{NAMES[service]} returned an error, so {failed}. Tell the user.") from error
