"""Google sign-in: the sign-in link, swapping the code for a refresh token, and short-lived access tokens."""
import base64
import hashlib
import logging
import time
from urllib.parse import urlencode

import httpx

from backend.core.errors import ToolError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CALENDAR = "https://www.googleapis.com/auth/calendar.events.owned"
# Google's Calendar MCP server doesn't take the narrower "events on calendars I own" permission.
CALENDAR_FOR_MCP = "https://www.googleapis.com/auth/calendar.events"
GMAIL_READ_ONLY = "https://www.googleapis.com/auth/gmail.readonly"
TASKS = "https://www.googleapis.com/auth/tasks"
DRIVE_READ_ONLY = "https://www.googleapis.com/auth/drive.readonly"
# What each Google account is asked for at sign-in. My personal account is never signed in.
ACCOUNTS = {
    "work": {"scopes": [CALENDAR, GMAIL_READ_ONLY, TASKS], "env_name": "GOOGLE_REFRESH_TOKEN"},
    "shopping": {"scopes": [GMAIL_READ_ONLY], "env_name": "GOOGLE_SHOPPING_REFRESH_TOKEN"},
}



def scopes(account: str, with_drive: bool = False, for_mcp: bool = False) -> list[str]:
    asked = [CALENDAR_FOR_MCP if for_mcp and scope == CALENDAR else scope for scope in ACCOUNTS[account]["scopes"]]
    return asked + ([DRIVE_READ_ONLY] if with_drive else [])


SIGN_IN_AGAIN = (
    "Google sign-in has expired or was revoked, so the calendar can't be reached. Calling the tool again "
    "won't help: the user has to run scripts/google_signin.py again and save the new refresh token."
)
NOT_ALLOWED_TO_WRITE = (
    "Google refused: this sign-in may read the calendar but not change it. Run scripts/google_signin.py "
    "again, allow the new permission, and save the new refresh token."
)

http = httpx.Client(timeout=10)
# httpx logs every address it calls, and Google's addresses hold the dates that were asked about.
logging.getLogger("httpx").setLevel(logging.WARNING)

_access = {}


def signin_url(client_id: str, redirect_uri: str, state: str, verifier: str, scopes: list[str]) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTH_URL + "?" + urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(scopes),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )


def exchange_code(client_id: str, client_secret: str, code: str, redirect_uri: str, verifier: str) -> dict:
    response = http.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
    )
    return response.json()


def access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    kept = _access.get(refresh_token)
    if kept and time.monotonic() < kept["expires_at"]:
        return kept["token"]

    try:
        response = http.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
            },
        )
    except httpx.HTTPError as error:
        raise ToolError("Couldn't reach Google to sign in. Try once more, then tell the user.") from error

    if response.status_code != 200:
        problem = error_code(response)
        if problem == "invalid_grant":
            raise ToolError(SIGN_IN_AGAIN)
        raise ToolError(
            f"Google refused the sign-in ({response.status_code} {problem}). Calling the tool again won't help: "
            "the user should check GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
        )

    body = response.json()
    _access[refresh_token] = {
        "token": body["access_token"],
        "expires_at": time.monotonic() + body.get("expires_in", 3600) - 60,
    }
    return body["access_token"]


def error_code(response: httpx.Response) -> str:
    try:
        return str(response.json().get("error", ""))
    except ValueError:
        return ""


def forget_access_token() -> None:
    _access.clear()
