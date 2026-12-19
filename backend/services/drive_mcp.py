"""My Google Drive through Google's Drive MCP server, read-only: the same functions as google_drive, so the tool doesn't change."""
import base64
import binascii

from backend.core import config
from backend.core.errors import ToolError
from backend.services import google_mcp
from backend.services.google_drive import MAX_PDF_BYTES, PDF, SIGN_IN, connected, quoted

NO_SUCH_FILE = "There is no file with that id. Search again and use an id from the result."


def call(tool: str, arguments: dict) -> dict:
    try:
        return google_mcp.call("drive", tool, arguments, config.GOOGLE_REFRESH_TOKEN, SIGN_IN, "it couldn't be read")
    except LookupError as error:
        raise ToolError(NO_SUCH_FILE) from error


def shown(item: dict) -> dict:
    return {"id": item["id"], "name": item.get("title", ""), "kind": item.get("mimeType", ""),
            "modified": item.get("modifiedTime", ""), "link": item.get("viewUrl", "")}


def search(words: str, limit: int) -> list[dict]:
    found = call("search_files", {"query": f"fullText contains {quoted(words)} and trashed = false",
                                  "pageSize": limit, "excludeContentSnippets": True})
    return [shown(item) for item in found.get("files", [])]


def read(file_id: str) -> tuple[dict, str | bytes]:
    """A file's text, or for a PDF its bytes, which Claude reads itself."""
    item = call("get_file_metadata", {"fileId": file_id})
    if not item.get("id"):
        raise ToolError(NO_SUCH_FILE)
    if item.get("mimeType") == PDF:
        if int(item.get("fileSize") or 0) > MAX_PDF_BYTES:
            raise ToolError("That PDF is too big to read (over 20 MB). Tell the user, and give them the link instead.")
        try:
            data = base64.b64decode(call("download_file_content", {"fileId": file_id}).get("content", ""))
        except (binascii.Error, ValueError) as error:
            raise ToolError("Google Drive sent that PDF back garbled. Tell the user, and give them the link.") from error
        if not data.startswith(b"%PDF-"):
            raise ToolError("That file says it's a PDF but isn't one. Tell the user, and give them the link instead.")
        return shown(item), data
    content = call("read_file_content", {"fileId": file_id})
    if content.get("textFormattingNotSupported") or not content.get("fileContent"):
        raise ToolError(
            f"Google Drive can't give the text of {item.get('mimeType') or 'this kind of file'}. "
            "Tell the user, and give them the link instead."
        )
    return shown(item), content["fileContent"]


__all__ = ["connected", "search", "read"]
