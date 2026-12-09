"""My Google Drive, read-only: finds files by their words and reads Google Docs, Sheets, Slides, PDFs and plain text files."""
import httpx

from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_auth

API = "https://www.googleapis.com/drive/v3/files"
MAX_BYTES = 1_000_000
MAX_PDF_BYTES = 20 * 1024 * 1024
PDF = "application/pdf"
EXPORTS = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.presentation": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
}
PLAIN = ("text/plain", "text/markdown", "text/csv")
FIELDS = "id,name,mimeType,modifiedTime,webViewLink,size"
SIGN_IN = (
    "The Google sign-in can't read Drive. Calling the tool again won't help: the user has to turn on Drive "
    "(GOOGLE_DRIVE=on), run python scripts/google_signin.py --with-drive, allow Drive and save the new refresh token."
)


def connected() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET and config.GOOGLE_REFRESH_TOKEN)


def get(path: str, params: dict) -> httpx.Response:
    try:
        token = google_auth.access_token(config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET, config.GOOGLE_REFRESH_TOKEN)
    except ToolError as error:
        if str(error) == google_auth.SIGN_IN_AGAIN:
            raise ToolError(SIGN_IN) from error
        raise
    try:
        response = google_auth.http.get(API + path, headers={"Authorization": f"Bearer {token}"}, params=params)
    except httpx.HTTPError as error:
        raise ToolError("Couldn't reach Google Drive. Try once more, then tell the user.") from error
    if response.status_code == 401:
        google_auth.forget_access_token()
        raise ToolError(SIGN_IN)
    if response.status_code == 403 and any(code in response.text for code in ("accessNotConfigured", "SERVICE_DISABLED")):
        raise ToolError(
            "The Google Drive API isn't turned on in the user's Google Cloud project. Calling the tool again won't "
            "help: tell the user to enable it under APIs & Services > Library."
        )
    if response.status_code == 403:
        raise ToolError(SIGN_IN if "insufficient" in response.text.lower() or "scope" in response.text.lower() else
                        "Google refused to share that file. Calling the tool again won't help: tell the user.")
    if response.status_code == 404:
        raise ToolError("There is no file with that id. Search again and use an id from the result.")
    if response.status_code != 200:
        raise ToolError(f"Google Drive returned an error ({response.status_code}). Tell the user it couldn't be read.")
    return response


def quoted(words: str) -> str:
    return "'" + words.replace("\\", "\\\\").replace("'", "\\'") + "'"


def search(words: str, limit: int) -> list[dict]:
    query = f"fullText contains {quoted(words)} and trashed = false"
    found = get("", {"q": query, "pageSize": str(limit), "fields": f"files({FIELDS})", "spaces": "drive"}).json()
    return [shown(item) for item in found.get("files", [])]


def shown(item: dict) -> dict:
    return {"id": item["id"], "name": item.get("name", ""), "kind": item.get("mimeType", ""),
            "modified": item.get("modifiedTime", ""), "link": item.get("webViewLink", "")}


def read(file_id: str) -> tuple[dict, str | bytes]:
    """A file's text, or for a PDF its bytes, which Claude reads itself."""
    item = get(f"/{file_id}", {"fields": FIELDS}).json()
    kind = item.get("mimeType", "")
    if kind == PDF:
        if int(item.get("size") or 0) > MAX_PDF_BYTES:
            raise ToolError("That PDF is too big to read (over 20 MB). Tell the user, and give them the link instead.")
        data = get(f"/{file_id}", {"alt": "media"}).content
        if not data.startswith(b"%PDF-"):
            raise ToolError("That file says it's a PDF but isn't one. Tell the user, and give them the link instead.")
        return shown(item), data
    if kind in EXPORTS:
        text = get(f"/{file_id}/export", {"mimeType": EXPORTS[kind]}).text
    elif kind in PLAIN:
        if int(item.get("size") or 0) > MAX_BYTES:
            raise ToolError("That file is too big to read. Tell the user.")
        text = get(f"/{file_id}", {"alt": "media"}).text
    else:
        raise ToolError(
            f"It can read Google Docs, Sheets, Slides, PDFs and plain text files, not {kind or 'this kind of file'}. "
            "Tell the user, and give them the link instead."
        )
    return shown(item), text
