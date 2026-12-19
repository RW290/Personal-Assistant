"""Imports Apple Notes from the folders I name, on my Mac. Nothing is saved until I tap each proposal in Approvals.

Run it with: python scripts/import_notes.py "Folder name" [more folders] [--server https://<your-app>]
It reads the notes with Apple's own scripting (osascript), so macOS asks once to let Terminal control Notes."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

READ_FOLDER = """
function run(argv) {
  const notes = Application('Notes');
  const found = notes.folders.whose({name: argv[0]})();
  if (found.length === 0) { return JSON.stringify({missing: argv[0]}); }
  return JSON.stringify(found[0].notes().map(n => ({title: n.name(), body: n.plaintext()})));
}
"""
BATCH = 50


def read_folder(name: str) -> list[dict]:
    done = subprocess.run(["osascript", "-l", "JavaScript", "-e", READ_FOLDER, name], capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"Couldn't read Notes: {done.stderr.strip()}")
    found = json.loads(done.stdout)
    if isinstance(found, dict):
        sys.exit(f"There is no Notes folder named {found['missing']!r}.")
    return found


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Import Apple Notes folders, each thing found waiting for a tap.")
    parser.add_argument("folders", nargs="+")
    parser.add_argument("--server", default="http://localhost:8000")
    args = parser.parse_args(argv)
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    token = os.environ.get("ASSISTANT_TOKEN", "")
    if not token:
        sys.exit("Put ASSISTANT_TOKEN in .env first.")
    notes = [note for folder in args.folders for note in read_folder(folder)]
    print(f"Read {len(notes)} notes. Sending them in batches of {BATCH} to be sorted.")
    for start in range(0, len(notes), BATCH):
        reply = httpx.post(f"{args.server}/api/imports", headers={"X-Assistant-Token": token}, timeout=180,
                           json={"source": "notes", "notes": notes[start:start + BATCH]})
        if reply.status_code != 200:
            sys.exit(f"The server said {reply.status_code}: {reply.text[:300]}")
        result = reply.json()
        print(f"{result['proposed']} things are waiting in Approvals." + (
            f" Left out: {'; '.join(result['skipped'])}." if result["skipped"] else ""))


if __name__ == "__main__":
    main()
