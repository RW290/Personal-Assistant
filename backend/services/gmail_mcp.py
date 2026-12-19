"""My email through Google's Gmail MCP server, read-only: the same functions as google_gmail, so the tools don't change."""
import datetime as dt
import html

from backend.core.errors import ToolError
from backend.services import google_mcp
from backend.services.google_gmail import connected, refresh_tokens, sign_in_again, tidy

NO_SUCH_EMAIL = "There is no email with that id in that account. Search again and use an id from the result."


def call(account: str, tool: str, arguments: dict) -> dict:
    try:
        return google_mcp.call("gmail", tool, arguments, refresh_tokens()[account], sign_in_again(account),
                               "the email couldn't be read")
    except LookupError as error:
        raise ToolError(NO_SUCH_EMAIL) from error


def when(message: dict) -> dt.datetime:
    if message.get("date"):
        return dt.datetime.fromisoformat(message["date"].replace("Z", "+00:00"))
    return dt.datetime.fromtimestamp(int(message.get("internalDate") or 0) / 1000, tz=dt.timezone.utc)


def to_email(account: str, message: dict) -> dict:
    return {
        "id": message["id"],
        "account": account,
        "from": message.get("sender", ""),
        "to": ", ".join(message.get("toRecipients", [])),
        "subject": message.get("subject") or "(no subject)",
        "date": when(message),
        "snippet": html.unescape(message.get("snippet", "")),
    }


def search(account: str, query: str, limit: int, since: dt.datetime) -> tuple[list[dict], bool]:
    found = call(account, "search_threads",
                 {"query": f"({query}) after:{int(since.timestamp())}", "pageSize": limit})
    messages = [to_email(account, message) for thread in found.get("threads", []) for message in thread.get("messages", [])]
    messages.sort(key=lambda email: email["date"], reverse=True)
    return messages[:limit], bool(found.get("nextPageToken")) or len(messages) > limit


def read(account: str, message_id: str) -> dict:
    message = call(account, "get_message", {"messageId": message_id, "messageFormat": "PLAIN_TEXT"})
    if not message.get("id"):
        raise ToolError(NO_SUCH_EMAIL)
    return {**to_email(account, message), "body": tidy(message.get("plaintextBody", ""))}


__all__ = ["connected", "search", "read"]
