"""Milestone 1b check: send five typed questions to the server's POST /ask, and print each
answer and which tools the agent loop called.

Usage (with the server running):
    python scripts/try_agent.py                              # local server
    python scripts/try_agent.py https://<your-app>.replit.app

The token is read from ASSISTANT_TOKEN (.env locally, Replit Secrets on Replit); it is
never printed. With CALENDAR_SOURCE=fake, the answers come from the made-up calendar.
"""
import datetime as dt
import os
import sys

import httpx
from dotenv import load_dotenv

TIMEZONE = "America/New_York"

QUESTIONS = [
    "What's on my calendar on Friday?",
    "Am I free tomorrow afternoon?",
    "When is my next dinner, and who is it with?",
    "What do I have next week?",
    "What can you help me with right now?",  # no tool needed: it should answer directly
]


def main() -> None:
    load_dotenv()
    url = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/") + "/ask"
    headers = {"X-Assistant-Token": os.environ["ASSISTANT_TOKEN"]}

    answered = 0
    for question in QUESTIONS:
        print(f"\nQ: {question}")
        started = dt.datetime.now()
        try:
            response = httpx.post(url, headers=headers, json={"text": question, "timezone": TIMEZONE}, timeout=90)
        except httpx.HTTPError as error:
            print(f"   FAIL  couldn't reach {url}: {type(error).__name__}")
            continue
        seconds = (dt.datetime.now() - started).total_seconds()
        body = response.json()
        if response.status_code != 200:
            print(f"   FAIL  HTTP {response.status_code}: {body.get('message')}")
            continue
        answered += 1
        print(f"A: {body['message']}")
        if not body["tool_calls"]:
            print("   tools: none")
        for call in body["tool_calls"]:
            arguments = dict(call["arguments"])
            reason = arguments.pop("reason", "")
            details = ", ".join(f"{name}={value}" for name, value in arguments.items())
            print(f"   tool: {call['tool']}({details})")
            print(f"         reason: {reason}")
        print(f"   {body['rounds']} round(s), {seconds:.1f}s")
    print(f"\n{answered}/{len(QUESTIONS)} answered")


if __name__ == "__main__":
    main()
