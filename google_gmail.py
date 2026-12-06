"""My real email: searches and reads the Gmail inboxes of my work and shopping accounts. It can only read."""
import base64
import datetime as dt
import html
import re

import httpx

import config
import google_auth
from errors import ToolError

API = "https://gmail.googleapis.com/gmail/v1/users/me"
SIGNIN_COMMANDS = {
    "work": "python scripts/google_signin.py",
    "shopping": "python scripts/google_signin.py --account shopping",
}

_labels = {}


def refresh_tokens() -> dict:
    return {"work": config.GOOGLE_REFRESH_TOKEN, "shopping": config.GOOGLE_SHOPPING_REFRESH_TOKEN}


def connected() -> list[str]:
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET):
        return []
    return [account for account, token in refresh_tokens().items() if token]


def sign_in_again(account: str) -> str:
    return (
        f"The Google sign-in for the {account} account has expired or was revoked, so its email can't be read. "
        f"Calling the tool again for that account won't help: the user has to run {SIGNIN_COMMANDS[account]} "
        "again and save the new refresh token."
    )


def get(account: str, path: str, params: list) -> dict:
    try:
        token = google_auth.access_token(
            config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET, refresh_tokens()[account]
        )
    except ToolError as error:
        if str(error) == google_auth.SIGN_IN_AGAIN:
            raise ToolError(sign_in_again(account)) from error
        raise
    try:
        response = google_auth.http.get(API + path, headers={"Authorization": f"Bearer {token}"}, params=params)
    except httpx.HTTPError as error:
        raise ToolError("Couldn't reach Gmail. Try once more, then tell the user.") from error

    if response.status_code == 401:
        google_auth.forget_access_token()
        raise ToolError(sign_in_again(account))
    if response.status_code == 403:
        raise ToolError(
            f"Google refused: the {account} account's sign-in doesn't allow reading email. Calling the tool again "
            f"won't help: the user has to run {SIGNIN_COMMANDS[account]} again and allow Gmail."
        )
    if response.status_code == 404:
        raise ToolError("There is no email with that id in that account. Search again and use an id from the result.")
    if response.status_code != 200:
        raise ToolError(
            f"Gmail returned an error ({response.status_code}). Calling the tool again won't help: "
            "tell the user the email couldn't be read."
        )
    return response.json()


def search(account: str, query: str, limit: int) -> tuple[list[dict], bool]:
    listing = get(account, "/messages", [("q", query), ("maxResults", str(limit))])
    params = [("format", "metadata")] + [("metadataHeaders", name) for name in ("From", "To", "Subject")]
    found = [
        to_email(account, get(account, f"/messages/{item['id']}", params))
        for item in listing.get("messages", [])
    ]
    return found, "nextPageToken" in listing


def read(account: str, message_id: str) -> dict:
    message = get(account, f"/messages/{message_id}", [("format", "full")])
    return {**to_email(account, message), "body": body_text(message.get("payload", {}))}


def to_email(account: str, message: dict) -> dict:
    headers = {
        header["name"].lower(): header["value"] for header in message.get("payload", {}).get("headers", [])
    }
    sent = dt.datetime.fromtimestamp(int(message.get("internalDate", "0")) / 1000, tz=dt.timezone.utc)
    return {
        "id": message["id"],
        "account": account,
        "from": headers.get("from", ""),
        "to": headers.get("to", ""),
        "subject": headers.get("subject") or "(no subject)",
        "date": sent,
        "snippet": html.unescape(message.get("snippet", "")),
        "labels": label_names(account, message.get("labelIds", [])),
    }


def label_names(account: str, label_ids: list[str]) -> list[str]:
    known = _labels.get(account, {})
    if any(label_id not in known for label_id in label_ids):
        known = {label["id"]: label["name"] for label in get(account, "/labels", []).get("labels", [])}
        _labels[account] = known
    return [known.get(label_id, label_id) for label_id in label_ids]


def body_text(payload: dict) -> str:
    plain = find_part(payload, "text/plain")
    if plain:
        return tidy(decode(plain))
    page = find_part(payload, "text/html")
    if not page:
        return ""
    without_code = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", decode(page))
    return tidy(html.unescape(re.sub(r"(?s)<[^>]+>", " ", without_code)))


def find_part(part: dict, mime_type: str) -> str:
    if part.get("mimeType") == mime_type and not part.get("filename") and part.get("body", {}).get("data"):
        return part["body"]["data"]
    for child in part.get("parts", []):
        found = find_part(child, mime_type)
        if found:
            return found
    return ""


def decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def tidy(text: str) -> str:
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.replace("\r", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
