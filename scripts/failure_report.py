"""The failure taxonomy for a saved eval run: counts by category and loop, and a review file of every failure.

  python scripts/failure_report.py evals/results/2026-12-20-1400.json

Prints the counts, and writes evals/results/failures-<run>.md: each failed case with the request, the tools it
called with their arguments, the answer, the grader's problems, the automatic category and a blank "My category"
line. Read those transcripts, fix the categories, and add new ones to evals/taxonomy.py when a pattern shows up."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals import taxonomy


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = Path(sys.argv[1])
    results = json.loads(path.read_text())["results"]
    counts = taxonomy.tally(results)
    loops = sorted({loop for loop, _ in counts})
    print(f"{'category':<28}" + "".join(f"{loop:>11}" for loop in loops))
    for category in taxonomy.CATEGORIES:
        print(f"{category:<28}" + "".join(f"{counts.get((loop, category), 0):>11}" for loop in loops))
    lines = [f"# Failures in {path.name}", ""]
    for result in results:
        if result.get("passed"):
            continue
        lines += [
            f"## {result['id']} ({result.get('loop', 'mine')}, run {result.get('run', 1)})",
            f"- Request: {result.get('say', '')}",
            f"- Problems: {'; '.join(result.get('problems', []))}",
            f"- Automatic category: {', '.join(sorted({taxonomy.classify(p) for p in result.get('problems', [])}))}",
            "- My category: ",
            f"- Answer: {result.get('answer', '')}",
            "- Calls:",
        ]
        lines += [f"    - {call.get('tool')} {json.dumps(call.get('arguments', {}))}" for call in result.get("calls", [])]
        lines.append("")
    out = path.with_name(f"failures-{path.stem}.md")
    out.write_text("\n".join(lines))
    print(f"\nTranscripts to review: {out}")


if __name__ == "__main__":
    main()
