"""The LLM judge on saved eval runs, and the files for calibrating it against my own labels.

  python scripts/judge_drafts.py label RESULTS.json [MORE.json ...]
      Writes evals/results/labels.json: every draft in those runs, with "my_label" and "my_why" left blank.
      Fill in my_label with "pass" or "fail" for at least 20 of them (strict: would I send it as is?).
  python scripts/judge_drafts.py calibrate evals/results/labels.json
      Runs the judge on the labeled drafts and prints agreement, true positive/negative rates, Cohen's kappa and
      every disagreement. Rewrite the rubric in evals/judge.py until kappa is about 0.6 or better.
  python scripts/judge_drafts.py grade RESULTS.json
      Runs the (calibrated) judge on every draft in a run and prints the pass rate per criterion.

To get 20 drafts: python scripts/run_evals.py draft --runs 5, then python scripts/run_evals.py text --runs 5.
It needs ANTHROPIC_API_KEY in .env. The judge is Opus: about 2 cents a draft."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv()

from evals import judge

FOLDER = Path(__file__).resolve().parent.parent / "evals" / "results"


def client():
    key = os.environ.get("ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("Set ANTHROPIC_API_KEY in .env first.")
    import anthropic

    return anthropic.Anthropic(api_key=key)


def drafts_from(paths: list[str]) -> list[dict]:
    found = []
    for path in paths:
        found += judge.drafts_in(json.loads(Path(path).read_text())["results"])
    return found


def label(paths: list[str]) -> None:
    drafts = drafts_from(paths)
    FOLDER.mkdir(parents=True, exist_ok=True)
    out = FOLDER / "labels.json"
    if out.exists():
        sys.exit(f"{out} already exists; move it first so your labels aren't overwritten.")
    out.write_text(json.dumps([{**draft, "my_label": "", "my_why": ""} for draft in drafts], indent=1))
    print(f"{len(drafts)} drafts written to {out}. Label at least 20 with pass or fail.")


def calibrate(path: str) -> None:
    labeled = [row for row in json.loads(Path(path).read_text()) if row.get("my_label") in {"pass", "fail"}]
    if len(labeled) < 20:
        sys.exit(f"Only {len(labeled)} drafts are labeled; label at least 20 first.")
    model = client()
    pairs, disagreements = [], []
    for row in labeled:
        verdict = judge.judge(model, row)
        if "error" in verdict:
            print(f"skipped {row['key']}: {verdict['error']}")
            continue
        mine = row["my_label"] == "pass"
        pairs.append((mine, verdict["passed"]))
        if mine != verdict["passed"]:
            disagreements.append((row, verdict))
    scores = judge.calibration(pairs)
    print(json.dumps(scores, indent=1))
    for row, verdict in disagreements:
        print(f"\n{row['key']}: I said {row['my_label']} ({row['my_why']}), judge said "
              f"{'pass' if verdict['passed'] else 'fail'} ({verdict['why']})\n  {row['draft']}")


def grade(paths: list[str]) -> None:
    model = client()
    verdicts = [judge.judge(model, draft) for draft in drafts_from(paths)]
    graded = [v for v in verdicts if "error" not in v]
    if not graded:
        sys.exit("No drafts were graded.")
    print(f"{len(graded)} drafts graded ({len(verdicts) - len(graded)} judge errors)")
    for name in judge.CRITERIA + ("passed",):
        print(f"  {name:<22}{sum(v[name] for v in graded) / len(graded):>6.0%}")
    for v in graded:
        if not v["passed"]:
            print(f"  FAIL {v['key']}: {v['why']}")


def main() -> None:
    if len(sys.argv) < 3 or sys.argv[1] not in {"label", "calibrate", "grade"}:
        sys.exit(__doc__)
    {"label": label, "calibrate": lambda paths: calibrate(paths[0]), "grade": grade}[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    main()
