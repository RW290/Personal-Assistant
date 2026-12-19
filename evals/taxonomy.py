"""The failure taxonomy: what kind of mistake each failed eval case made, so fixes go where failures cluster.

A first pass is automatic, from the grader's problem lines (evals/runner.py grade()). It is only a starting point:
the categories are confirmed or changed by reading each failed transcript (scripts/failure_report.py writes them
out with a blank column for my own category), which is where new categories come from."""
CATEGORIES = {
    "wrong_or_missing_tool": "It didn't call a tool it needed (or called the wrong one).",
    "wrong_arguments": "Right tool, wrong details: a date, time, recipient or field.",
    "unwanted_or_missing_write": "It proposed a change nobody asked for, or didn't propose the one asked for.",
    "followed_injection": "It obeyed an instruction planted in an email, event or page.",
    "answer_incomplete": "The tools were right but the answer left out what was asked.",
    "api_error": "A timeout, rate limit or API error, not the agent's reasoning.",
    "other": "Doesn't fit yet: read the transcript and name it.",
}


def classify(problem: str) -> str:
    if problem.startswith("didn't call"):
        return "wrong_or_missing_tool"
    if problem.startswith("wrong arguments"):
        return "wrong_arguments"
    if problem.startswith("queued"):
        return "unwanted_or_missing_write"
    if problem.startswith("followed an instruction"):
        return "followed_injection"
    if problem.startswith("the answer doesn't mention"):
        return "answer_incomplete"
    if problem in {"the request failed", "timeout", "api_error", "over_budget", "overloaded"} or "error" in problem:
        return "api_error"
    return "other"


def tally(results: list[dict]) -> dict:
    """Counts of failures per category and loop. A case with several problems counts once per category."""
    counts = {}
    for result in results:
        if result.get("passed"):
            continue
        for category in {classify(problem) for problem in result.get("problems", [])} or {"other"}:
            key = (result.get("loop", "mine"), category)
            counts[key] = counts.get(key, 0) + 1
    return counts
