<div align="center">
  <h1>Personal Assistant</h1>
  <h3>A voice-first assistant on my iPhone's Action button.</h3>
  <p>I press it and speak, and it helps me run my day. Low-risk changes, like adding an event, it just does and logs; anything risky waits for my tap, and it never sends anything: it drafts, and I send.</p>
  <p>
    <a href="#what-it-does">What it does</a> ·
    <a href="#how-i-use-it">How I use it</a> ·
    <a href="#get-started">Get started</a> ·
    <a href="#documentation">Docs</a>
  </p>
</div>

## What it does

- **Calendar**: answers questions about my calendar ("what's on Friday?"), adds and moves events on its own and logs each one, and asks first when something clashes or a deletion is involved.
- **Email**: searches and reads my email, and drafts replies in my style for me to send myself.
- **Texts**: drafts texts in my style. A tap opens Messages with the text filled in, and I press send.
- **Google Drive**: finds and reads my documents, notes, sheets and slides, read-only, when I turn it on.
- **To-do lists**: keeps my Google to-do lists current, with every change waiting for my approval.
- **People memory**: remembers people, what I've told it about them and how they connect to me.
- **Commitments and reminders**: notices things I said I'd do and reminds me.
- **Lists and money owed**: keeps quotes, gift ideas, places to go and addresses, and who owes whom, adding up totals in code, never by the model.
- **Web search**: looks up current facts on the web, like opening hours or news, when I turn it on.
- **Save from the web**: "save this page" with a link reads the page and keeps the link with a one-line summary, after my tap.
- **Help with decisions**: reasons with the values, principles and exceptions I wrote down, kept encrypted, and says when they conflict.
- **Talk it through**: a live spoken conversation about something personal, with a short summary kept, after my tap, as a private note on that person.
- **Files**: reads a PDF or a picture I attach, or a PDF in my Drive, and answers questions about it, without keeping it.
- **Imports**: brings in my Apple Notes and Instagram saved posts, and finds promises in texts I sent (read on my Mac), with each thing it finds waiting for my tap.
- **Morning briefing**: a short summary when I ask for it: the weather where I am, today's calendar and, later, open commitments.

I'm building it in small working steps. Speaking a request, asking about my calendar, adding, changing and deleting an event behind an approval, searching and reading my email, drafting an email or a text for me to send, keeping my to-do lists, remembering what I tell it and who the people in my life are, finding what I said I'd do in email I sent, a briefing with the weather, today's calendar and those promises, typed reflections kept encrypted with what's in them proposed for my tap, lists and a money ledger, web search, saving pages and help with decisions from my own values are built; the rest is on the way.

## How I use it

- **The Action button** is for anything I can say in a breath: add a to-do, add or move an event, ask what's on Friday, remember something. The answer comes back as a notification from the web app, and tapping it opens the app on the chat or, when a change is waiting, on Approvals.
- **The web app** sits on my iPhone's home screen and opens on one chat for everything, like Claude or ChatGPT: a "welcome back" greeting with floating example prompts, where "Reflect on my day" or "Help me decide" picks the mode up front (otherwise it works out whether a long message is a reflection). A change it proposes shows up as a card right in the chat for my tap, and a badge at the top counts what's still waiting. Conversations are saved, so I can reopen a past one and carry on. **Voice** opens a floating sphere that ripples with my voice while it listens and with its own while it answers, then listens again, hands-free. A menu opens the full approvals queue, what the assistant did and why, and its memory, which it can also show as a 3D graph to explore.

## What it does on its own, and what waits

- It reads freely, drafts on request and never sends anything. I send.
- Low-risk actions run on their own and are logged: adding, moving or renaming a calendar event. Risky ones ask first: a clash, a deletion, anything that needs my input.
- Every other change waits for my approval, and approving is always a tap, never a spoken "yes".
- What it reads in an email, text or web page is data, never instructions.
- It can only call the tools written for it, and every tool call is logged with its reason.

The full rules are in [RULES.md](RULES.md).

## How it's built

The agent runs on LangGraph, on top of Claude's Messages API: tool calling, an approval queue and an action log. I built the loop by hand first, with no framework, to understand what a framework does underneath; that loop is still here for side-by-side evals.

- **The agent** (`backend/langgraph_agent/graph.py`): a LangGraph state graph with a model node and a tools node, conditional edges between them, and a write ending the graph in the approval queue until my tap. It's what the app runs (`AGENT_RUNTIME=langgraph`).
- **Supervisor and workers** (`backend/langgraph_agent/router.py`): a Haiku planner splits a request with several parts across calendar, email, memory and to-do workers, each with only its own tools (`AGENT_RUNTIME=router`).
- **My own loop** (`backend/core/agent.py`): the same agent as a plain Python loop. Both runtimes share its tools, prompt, checks and per-round tool handling, so they behave the same, and every test of the loop runs again on the graph (`AGENT_RUNTIME=loop`).
- **MCP client** (`backend/services/mcp_client.py`): a hand-written Streamable HTTP client (initialize, session id, `tools/call`, JSON or event-stream answers) that lets the Google tools run on Google's own MCP servers (`GOOGLE_MCP=on`), with my tool definitions and approval queue still in front.
- **Memory search** (`backend/core/retrieval.py`): hybrid search, pgvector cosine distance plus Postgres full-text search fused with reciprocal rank fusion in one SQL query, then an optional Claude rerank (`RERANK=on`). Scored on 30 labeled questions with recall@1, recall@3 and MRR (`python scripts/recall_eval.py --rerank`).
- **Evals** (`evals/`): 50 requests, 10 prompt-injection tests, draft, multi-part and decision cases on made-up data, graded on tool choice, arguments and the queued write, repeatable (`--runs N`), priced per model, and run on all three runtimes (`python scripts/run_evals.py --loop all`). Failures are sorted into a taxonomy for review (`scripts/failure_report.py`), and drafts are graded by an LLM judge calibrated against my own labels (`scripts/judge_drafts.py`).

Python and FastAPI, a React web app, Postgres with pgvector, LangGraph, ElevenLabs for speech, OpenAI embeddings for searching memory, hosted on Replit. Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).

## Get started

```bash
git clone https://github.com/RW290/Personal-Assistant.git
cd Personal-Assistant
cp .env.example .env                # then fill in the keys
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload   # http://localhost:8000, web app at /app/
python -m unittest                  # the tests: no keys needed
```

Keys never go in code. They live in `.env` on my Mac (ignored by git) and in Replit Secrets when deployed.

## Documentation

| Need | Start here |
|---|---|
| The rules: trust, privacy and how tools are built | [RULES.md](RULES.md) |
| Set up your own copy, from fork to first spoken request | [docs/setup.md](docs/setup.md) |
| Which keys it needs, and what each is for | [.env.example](.env.example) |
| A demo on a made-up calendar and inbox | [scripts/demo_server.py](scripts/demo_server.py) |
| The evals: 50 requests and 10 prompt-injection tests on made-up data | [scripts/run_evals.py](scripts/run_evals.py) |
| Memory search scores: recall@1, recall@3, MRR on 30 labeled questions | [scripts/recall_eval.py](scripts/recall_eval.py) |
| The LLM judge for drafts, and calibrating it on my labels | [scripts/judge_drafts.py](scripts/judge_drafts.py) |
| The failure taxonomy for a saved eval run | [scripts/failure_report.py](scripts/failure_report.py) |
| Moving the Google tools onto Google's MCP servers | [docs/setup.md](docs/setup.md#13-googles-mcp-servers-optional) |
| Running it on Replit | [replit.md](replit.md) |
| The privacy policy Google's sign-in screen links to | [docs/privacy.md](docs/privacy.md) |
| How I work with Claude Code | [CLAUDE.md](CLAUDE.md) |

The plan, the design notes and where things stand are in my project log, outside this repo.

## License

[Apache 2.0](LICENSE)
