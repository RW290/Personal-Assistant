"""Runs the "would Ryan do this?" evals: each logged decision held out, predicted from my values and the rest.

  python scripts/ryan_evals.py [path]     default: evals/private/decisions.json (ignored by git)

The file's shape is evals/private_example.json. It needs ANTHROPIC_API_KEY in .env: one agent run (Haiku) and one
judge call (Opus) per decision, about 3 cents each. Results go to evals/results/ (ignored by git)."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DATABASE_URL"] = ""

from dotenv import load_dotenv

load_dotenv()

from evals import ryan, runner


def main() -> None:
    key = os.environ.get("ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("Set ANTHROPIC_API_KEY in .env first.")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ryan.PRIVATE
    if not path.exists():
        sys.exit(f"No decisions at {path}. Copy evals/private_example.json there and fill it in.")
    import anthropic

    results = ryan.run(anthropic.Anthropic(api_key=key), ryan.load(path), dt.datetime.now(runner.TIMEZONE))
    print("\n" + "\n".join(ryan.summary(results)))
    folder = Path(__file__).resolve().parent.parent / "evals" / "results"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"ryan-{dt.datetime.now():%Y-%m-%d-%H%M}.json"
    out.write_text(json.dumps(results, indent=1))
    print(f"Saved in {out}")


if __name__ == "__main__":
    main()
