"""Exports my values and decision log from the running app into evals/private/decisions.json, for the "would Ryan
do this?" evals. Unlock with Face ID in the web app first (locked entries come back empty and are skipped).

  python scripts/export_decisions.py https://my-app.example        (uses ASSISTANT_TOKEN from .env)

Each decision needs its options for the eval: entries from the app have none, so this writes them
as "chose" and "something else". Edit the file to name the real alternatives before running
scripts/ryan_evals.py. The file is ignored by git and never leaves my Mac."""
import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()
OUT = Path(__file__).resolve().parent.parent / "evals" / "private" / "decisions.json"


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    base, token = sys.argv[1].rstrip("/"), os.environ.get("ASSISTANT_TOKEN", "")
    headers = {"X-Assistant-Token": token}
    values = httpx.get(f"{base}/api/values", headers=headers, timeout=20).raise_for_status().json()
    decisions = httpx.get(f"{base}/api/decisions", headers=headers, timeout=20).raise_for_status().json()
    data = {
        "values": [{"layer": v["layer"], "text": v["text"], "example": v["example"]}
                   for v in values if v["retired"] is None and v["text"]],
        "decisions": [{"id": d["id"], "situation": d["situation"], "options": [d["chose"], "something else"],
                       "chose": d["chose"], "why": d["why"], "tags": []}
                      for d in decisions if d["chose"]],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1))
    print(f"{len(data['values'])} values and {len(data['decisions'])} decisions written to {OUT}")


if __name__ == "__main__":
    main()
