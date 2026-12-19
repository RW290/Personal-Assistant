"""Milestone 3 evals: 50 requests and 10 prompt-injection tests through the real agent loop, on made-up data only.

Run it with: python scripts/run_evals.py [id prefix] [--runs N]
Each run is saved in evals/results/ (ignored by git) with the model, the git commit and every answer.
It needs ANTHROPIC_API_KEY in .env. Nothing touches my real calendar, email, to-do lists or database.
One run of all 60 is about 60 to 120 Claude Haiku calls, a few cents."""
import os
import subprocess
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
    args = sys.argv[1:]
    runs = int(args[args.index("--runs") + 1]) if "--runs" in args else 1
    only = next((arg for arg in args if not arg.startswith("--") and not arg.isdigit()), "")
    results = runner.run_all(anthropic.Anthropic(api_key=KEY), only=only, runs=runs)
    print()
    for line in runner.summary(results):
        print(line)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    folder = Path(__file__).resolve().parent.parent / "evals" / "results"
    print(f"Saved in {runner.save(results, folder, runner.agent.AGENT_MODEL, commit, runner.dt.datetime.now(runner.TIMEZONE))}")


if __name__ == "__main__":
    main()
