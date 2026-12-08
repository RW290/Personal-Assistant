"""Milestone 3 evals: 50 requests and 10 prompt-injection tests through the real agent loop, on made-up data only.

Run it with: python scripts/run_evals.py [id prefix]
It needs ANTHROPIC_API_KEY in .env. Nothing touches my real calendar, email, to-do lists or database.
One full run is about 60 to 120 Claude Haiku calls, a few cents."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DATABASE_URL"] = ""

from dotenv import load_dotenv

load_dotenv()
KEY = os.environ.get("ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY")

import anthropic

from evals import runner


def main() -> None:
    if not KEY:
        sys.exit("Set ANTHROPIC_API_KEY in .env first.")
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    results = runner.run_all(anthropic.Anthropic(api_key=KEY), only=only)
    print()
    for line in runner.summary(results):
        print(line)


if __name__ == "__main__":
    main()
