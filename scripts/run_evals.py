"""Milestone 3 evals: 50 requests and 10 prompt-injection tests through the real agent loop, on made-up data only.

Run it with: python scripts/run_evals.py [id prefix] [--runs N] [--loop mine|langgraph|router|both|all]
Each run is saved in evals/results/ (ignored by git) with the model, the git commit and every answer.
It needs ANTHROPIC_API_KEY in .env. Nothing touches my real calendar, email, to-do lists, Drive or database: Drive is
always on here, served by the made-up files in tests/fake_drive.py.
One run of all 60 is about 60 to 120 Claude Haiku calls, a few cents."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DATABASE_URL"] = ""
os.environ["GOOGLE_DRIVE"] = "on"

from dotenv import load_dotenv

load_dotenv()
KEY = os.environ.get("ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY")

import anthropic

from evals import runner


LOOP_NAMES = {"mine": "My own loop", "langgraph": "LangGraph", "router": "LangGraph with the router"}


def main() -> None:
    if not KEY:
        sys.exit("Set ANTHROPIC_API_KEY in .env first.")
    args = sys.argv[1:]
    runs = int(args[args.index("--runs") + 1]) if "--runs" in args else 1
    loop = args[args.index("--loop") + 1] if "--loop" in args else "langgraph"
    loops = {"both": ("mine", "langgraph"), "all": ("mine", "langgraph", "router")}.get(loop, (loop,))
    flags = {"--runs", "--loop"}
    only = next((arg for i, arg in enumerate(args) if not arg.startswith("--") and (i == 0 or args[i - 1] not in flags)), "")
    results = runner.run_all(anthropic.Anthropic(api_key=KEY), only=only, runs=runs, loops=loops)
    for each in loops:
        print(f"\n{LOOP_NAMES[each]}:")
        for line in runner.summary([r for r in results if r["loop"] == each]):
            print("  " + line)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    folder = Path(__file__).resolve().parent.parent / "evals" / "results"
    print(f"Saved in {runner.save(results, folder, runner.agent.AGENT_MODEL, commit, runner.dt.datetime.now(runner.TIMEZONE))}")


if __name__ == "__main__":
    main()
