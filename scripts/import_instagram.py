"""Imports my Instagram saved posts from Instagram's own "Download your information" export (JSON format).

Run it with: python scripts/import_instagram.py path/to/saved_posts.json [--server https://<your-app>]
Each saved post becomes a saved page waiting for my tap in Approvals. Nothing is scraped from Instagram."""
import argparse
import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Import Instagram saved posts, each waiting for a tap.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--server", default="http://localhost:8000")
    args = parser.parse_args(argv)
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    token = os.environ.get("ASSISTANT_TOKEN", "")
    if not token:
        sys.exit("Put ASSISTANT_TOKEN in .env first.")
    export = json.loads(args.file.read_text(encoding="utf-8"))
    reply = httpx.post(f"{args.server}/api/imports", headers={"X-Assistant-Token": token}, timeout=60,
                       json={"source": "instagram", "export": export})
    if reply.status_code != 200:
        sys.exit(f"The server said {reply.status_code}: {reply.text[:300]}")
    result = reply.json()
    print(f"{result['proposed']} saved posts are waiting in Approvals." + (
        f" Left out: {'; '.join(result['skipped'])}." if result["skipped"] else ""))


if __name__ == "__main__":
    main()
