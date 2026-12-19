"""Files I hand the assistant: a PDF or a picture, read by Claude itself for that one request and never kept."""
import base64

MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF87a": "image/gif", b"GIF89a": "image/gif"}


class FileProblem(Exception):
    pass


def media_type(data: bytes) -> str:
    """What the file really is, from its first bytes: the name and the browser's label can both be wrong."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    for start, kind in IMAGE_TYPES.items():
        if data.startswith(start):
            return kind
    if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1"):
        raise FileProblem("That's an HEIC photo, which Claude can't read. Share it as a JPEG (iPhone: Settings, Camera, Formats, Most Compatible).")
    raise FileProblem("Only PDFs and PNG, JPEG, GIF or WebP pictures can be read.")


def as_block(data: bytes) -> dict:
    if not data:
        raise FileProblem("The file is empty.")
    kind = media_type(data)
    limit = MAX_PDF_BYTES if kind == "application/pdf" else MAX_IMAGE_BYTES
    if len(data) > limit:
        raise FileProblem(f"That file is too big: at most {limit // (1024 * 1024)} MB for a {'PDF' if kind == 'application/pdf' else 'picture'}.")
    source = {"type": "base64", "media_type": kind, "data": base64.standard_b64encode(data).decode()}
    return {"type": "document" if kind == "application/pdf" else "image", "source": source}
