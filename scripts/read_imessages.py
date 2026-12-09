"""Finds promises in the texts I sent this week, on my Mac. Each one waits as a to-do in Approvals for my tap.

Run it with: python scripts/read_imessages.py [--days 7] [--server https://<your-app>] [--dry-run]
It opens ~/Library/Messages/chat.db read-only, so Terminal needs Full Disk Access (System Settings > Privacy &
Security). Only the words of texts I sent are sent on, with their day: never who they went to, never texts I got."""
import argparse
import datetime as dt
import os
import sqlite3
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

CHAT_DB = Path.home() / "Library" / "Messages" / "chat.db"
APPLE_EPOCH = dt.datetime(2001, 1, 1, tzinfo=dt.timezone.utc)
MAX_TEXTS = 200
SENT_SINCE = """
SELECT message.date, message.text, message.attributedBody FROM message
WHERE message.is_from_me = 1 AND message.date >= ? AND message.associated_message_type = 0
ORDER BY message.date
"""


def from_attributed_body(blob: bytes | None) -> str:
    """Newer macOS keeps a text's words only in a serialized NSAttributedString; the words follow NSString."""
    if not blob or b"NSString" not in blob:
        return ""
    rest = blob.split(b"NSString", 1)[1][5:]
    if not rest:
        return ""
    if rest[0] == 0x81:
        length, start = int.from_bytes(rest[1:3], "little"), 3
    elif rest[0] == 0x82:
        length, start = int.from_bytes(rest[1:5], "little"), 5
    else:
        length, start = rest[0], 1
    return rest[start:start + length].decode("utf-8", errors="ignore")


def apple_time(day: dt.datetime) -> int:
    return int((day - APPLE_EPOCH).total_seconds() * 1_000_000_000)


def sent_texts(database: Path, days: int, now: dt.datetime | None = None) -> list[dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        rows = connection.execute(SENT_SINCE, (apple_time(now - dt.timedelta(days=days)),)).fetchall()
    finally:
        connection.close()
    texts = []
    for when, text, body in rows:
        words = (text or from_attributed_body(body)).replace("￼", "").strip()
        if words:
            day = (APPLE_EPOCH + dt.timedelta(microseconds=when / 1000)).astimezone().date().isoformat()
            texts.append({"day": day, "text": words})
    return texts[-MAX_TEXTS:]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Find promises in texts I sent; each waits in Approvals.")
    parser.add_argument("--days", type=int, default=7, choices=range(1, 8), metavar="1-7")
    parser.add_argument("--server", default="http://localhost:8000")
    parser.add_argument("--dry-run", action="store_true", help="only print how many texts would be sent")
    args = parser.parse_args(argv)
    try:
        texts = sent_texts(CHAT_DB, args.days)
    except sqlite3.OperationalError:
        sys.exit("Couldn't open Messages. Give Terminal Full Disk Access in System Settings, then try again.")
    print(f"Found {len(texts)} texts you sent in the last {args.days} days.")
    if args.dry_run or not texts:
        return
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    token = os.environ.get("ASSISTANT_TOKEN", "")
    if not token:
        sys.exit("Put ASSISTANT_TOKEN in .env first.")
    reply = httpx.post(f"{args.server}/api/imports", headers={"X-Assistant-Token": token}, timeout=180,
                       json={"source": "texts", "texts": texts})
    if reply.status_code != 200:
        sys.exit(f"The server said {reply.status_code}: {reply.text[:300]}")
    result = reply.json()
    print(f"{result['proposed']} promises are waiting in Approvals as to-dos.")


if __name__ == "__main__":
    main()
