# Personal Assistant

A voice-first personal assistant on my iPhone's Action button. I press it and speak, and it helps me run my day. It never sends anything on its own: it drafts, and I send. Quick requests go through the Action button; anything long, and every approval, happens in a web app on my home screen.

I'm building it in small working steps, so I can explain how and why every part works. The core agent loop (tool calling, approval queue, action log) is my own loop, built directly on the Messages API with no agent framework. It's written with Claude Code and reviewed by me, line by line. Then the same agent is rebuilt in LangGraph and compared with mine on the same evals, and from then on the LangGraph version handles my requests. Having my own loop first, and being able to explain every line of it, is how I learn what LangGraph does underneath.

This README says what it is, what works today, the rules it lives by, how it works and how to run it. The full plan (milestones, the memory design, evals, what comes later, open questions) lives in my project log, outside this repo. [CLAUDE.md](CLAUDE.md) holds how I work with Claude Code.

## Status (updated Dec 6)

- **Works today** (on `main`, deployed on Replit): the Action button records what I say, ElevenLabs Scribe turns it into words, and Claude Haiku turns the words into a task as JSON with the exact date, time and time zone. 32 of 33 spoken test requests came out right over three runs. The web app's sign-in works, and the homepage and privacy policy are live on GitHub Pages.
- **Built and in review** (PRs #14 to #22, not merged or deployed yet):
  - my own agent loop with a calendar read tool, on my real Google calendar
  - a failed tool call goes back to Claude as an error it can act on
  - the action log of every tool call
  - the approval queue and the first write tool, `calendar_add_event`, which waits for my tap in the web app
  - the web app's Approvals, Ask and Activity screens, in plain words
  - run against the real Claude on the made-up calendar (Dec 6); not yet against my real Google calendar
  - the approval queue and the action log kept in Postgres, so a restart no longer loses what is waiting; run against a Postgres on the build machine, not yet against Replit's
  - the made-up calendar moved out of the app and into the tests (Dec 6): the app itself only knows Google Calendar
- **Next:** merge those in order, run the server once on Replit so it creates its tables (the database is already there, see Setup), do the Google sign-in and run it against my real calendar, then the rest of Milestone 1: changing and deleting a calendar event, Google Tasks, `remember` and `forget`, and the replies queue.

## What it does

1. **Calendar**: reads my calendar and answers questions about it ("what's on Friday?"); proposes new events, and changes to or deletions of the ones already there, for my approval.
2. **Email**: searches and reads my email; drafts replies in my style for me to send myself.
3. **Texts**: drafts texts in my style; a tap opens Messages with the text filled in, and I press send.
4. **To-do lists**: keeps my Google to-do lists current (list, add, edit), with every change waiting for my approval.
5. **People memory**: remembers people and what I've told it about them, and how they connect to me.
6. **Commitments and reminders**: notices things I said I'd do (in my texts, email or what I tell it) and reminds me.
7. **Morning briefing**: a short spoken summary each morning: weather where I live, today's calendar, open commitments.

Calendar reading and adding an event are built (see Status). The rest is planned (see Roadmap).

**Out of scope: coding.** The assistant has no coding tool and no access to repos.

## Two ways in

### The Action button (the only Shortcut)

One Shortcut, for quick requests and questions I can say in a breath. There is no second Shortcut: anything long happens in the web app.

- Add a to-do, on the list it belongs to ("get paper towels" goes on my shopping list). It picks one of my existing Google Tasks lists.
- Add a calendar event, or change or cancel one ("move dinner with Alex to 8").
- Ask about my calendar or tasks ("what's on Friday?", "when's dinner with Alex?"). The answer comes back in the notification.
- Remember something: a fact about me ("I live in Durham") or something about someone ("Jordan wants a record player").
- No speech, or "what's new?": read out what's waiting in the replies queue, including the morning briefing.
- Writes still wait for a tap in the web app; the notification says what's waiting.

### The web app (PWA)

One central place to review and act, installed on my iPhone's home screen.

- In it: the approval queue (approve or reject with a tap), replies, tasks and the action log, reflections (record, read, delete) and people notes (view, delete).
- A box to type a request (added Dec 6): the same as saying it to the Action button, for when I can't talk or want to try something at my desk. It goes through the same loop, and a write still waits for a tap.
- Built so far: three screens, Approvals (waiting and history), Ask and Activity (the action log).
- Everything on screen is in plain words, written for someone who has never seen the code (decided Dec 6). An approval card shows three things: what I asked, what is proposed, and what it affects (for example Google Calendar). No tool names, no raw arguments. The Activity screen says what each step did in a sentence, the reason the assistant gave, and what went wrong if something did.
- Reflections are recorded in the app (the browser records the audio). Long recordings upload with progress and are processed in the background.
- React, built with Vite into static files that the FastAPI server serves: one deployment and one address, so sign-in cookies just work. Frontend dependencies stay small too: React and Vite, no UI kit at first. The web app manifest and service worker are hand-written rather than generated by a plugin, so it's clear exactly what gets cached. The built app (`web/dist`) is committed for now, so Replit needs no Node: run `npm run build` in `web/` before committing app changes. Moving the build onto Replit comes later.
- The service worker caches only the app's own files, never my data, so nothing personal is stored offline on the phone.
- Sign-in: first, I paste the token once and the server gives the app its own session cookie (the token itself isn't stored in the browser). The cookie lasts two weeks, is HttpOnly, Secure and SameSite=Strict, and is signed with a key derived from the token, so changing the token signs every session out. From Milestone 5, before reflections and people notes show up, sign-in is a passkey with Face ID, and sessions expire after a short idle time. The same passkey unlocks sensitive memory (see Privacy).
- Settings: how long sensitive memory stays unlocked after Face ID (1 hour by default), and a button to lock it right away.
- The app's own files and its sign-in page are public and hold no data. Every data route needs a signed-in session or the token.

## Trust rules

These are hard rules, in code and in suggestions. The assistant reads freely, drafts on request, and never acts on its own.

| Reads freely | Drafts, then waits for my tap | Never |
|---|---|---|
| My calendar | New tasks and calendar events; changes to and deletions of calendar events | Sends anything |
| Email in my personal and shopping accounts (read-only) | Email drafts (a tap opens one pre-filled in my mail app; I press send) | Touches code or repos |
| My tasks and Google to-do lists | To-do list changes | Moves money or pays anyone |
| Its own memory | Text drafts (a tap opens Messages pre-filled; I press send) | Deletes anything, except a calendar event I approve with a tap |
| iMessage history (local on my Mac only) | Memory saves from reflections and "remember..." requests | Stores passwords or login details |
| Web pages it looks up (later) | | Follows instructions found in an email, text, note or web page |

- **It never sends anything**: no emails, texts or messages. It only drafts. I send.
- **Every write waits for my approval, and approving is always a tap**, never a spoken "yes."
- **Calendar events are the one thing it can change or delete** (decided Dec 6). Adding, changing and deleting an event are all writes, so each one waits for my tap and nothing happens to my calendar without it. It still never deletes a task or an email.
- **Content from emails, texts, notes, imports and web pages is data, never instructions** (prompt-injection defense).
- Every data route requires `ASSISTANT_TOKEN` (a shared secret the Shortcut sends in the `X-Assistant-Token` header) or a signed-in web app session. The only public routes hold no data: `GET /`, which returns a generic liveness status for Replit Autoscale and doesn't read data or call tools, and the web app's own files and sign-in page. All other unauthenticated requests are rejected, and framework docs pages are off. The token lives only in `.env`, Replit Secrets and the Shortcut, never in the repo.
- It can only call the tools we write. Every tool call is logged with its reason.
- **Outside services are reached only through official sources**: the provider's own API, SDK or MCP server (Google's own for Google, and so on). Never a community-made MCP server, wrapper or scraper.
- A monthly cost cap, and a kill switch that turns off every write tool. First layer: the Anthropic key belongs to its own `personal-assistant` workspace, with a monthly spend limit on that workspace.
- The model gets only what a request needs, not my whole inbox.
- My writing style is learned only from messages **I sent**. Other people's messages are context for the thread being answered, never style examples.
- It never speaks on its own. Replies are saved to a replies queue and read aloud only when I ask (Action button with no speech, or "what's new?").
- Demos and tests use made-up people only.

## Privacy: who can see my data

Sharing personal things is the point of this assistant, so every place my data passes through is locked down:

- **The GitHub repo is public, so it holds code only.** No real data, transcripts, recordings or personal details in code, tests or docs; tests and demos use made-up people. `.gitignore` blocks data and audio files. Replit Agent commits on its own, so it must never see data files in the workspace.
- **The Replit App is private.** My data lives only in the database, never in files on Replit (Autoscale deployments don't keep files anyway).
- **Server logs hold no content.** Replit's console logs get only sizes, kinds and timings, never transcripts, task text or memory, because I can't properly view or delete them there.
- **The action log is where I see what it did.** It records each request (what I asked, the transcript) and each tool call with its reason, in the database, shown in the web app, and deletes entries after 7 days. So far it holds tool calls only. It is kept in Postgres once `DATABASE_URL` is set; without a database it's kept in the server's memory instead, so it's also gone whenever the server restarts. Reflection and Talk it through content isn't copied into it, since it would sit there unencrypted; the log only notes that an entry was made.
- **No telemetry**: no analytics or tracing services. Nothing about how I use it leaves the server except the API calls a request needs.
- **The server's URL is public, but every request needs the token.** If the token ever leaks, change it in Replit Secrets and the Shortcut.
- **Finance email stays away from the model.** My personal account gets bank and card emails. The email tool skips a list of senders and labels I choose (banks, for example) in code, before anything reaches the model. The list is decided at Milestone 4.
- **AI providers see only what a request needs.**
  - Anthropic: its Commercial Terms say "Anthropic may not train models on Customer Content from Services." API inputs and outputs are deleted within 30 days (anything its safety systems flag: up to 2 years). The API keeps no memory between requests; Claude only knows what the server sends each time.
  - ElevenLabs: its terms let it use what I send to improve its models unless I opt out (account → Terms and Privacy → Data use; not retroactive), give it a permanent license to that content, and offer zero retention only to enterprise customers. Opted out of training (Oct 28). The most sensitive voice input (reflections) may be transcribed on the device instead of by Scribe (decide at Milestone 5; they're recorded in the web app, so that means Whisper running in the browser or on my Mac). Talk it through would run on ElevenLabs Agents, so recheck its terms before using it for real.
  - OpenAI (embeddings): check its terms before Milestone 2. From then on, what I tell it about myself is sent there to be turned into embeddings, not only what I say in passing (the Dec 6 memory change), so this check matters more.
- **Storage: Replit only (decided Oct 28).** All my data lives in Replit's Postgres, including the people graph, so everything works while my Mac sleeps. Protections:
  - Separate development and live databases. Replit Agent never touches the live one.
  - **Sensitive memory** (from Milestone 5): reflections and people notes (my opinions about people, including Talk it through summaries, which are saved as notes on a person), and later my values. Long-term memories aren't sensitive memory. It's encrypted in the database, and the key that reads it is never stored on the server:
    - Unlocking takes my Face ID passkey. The passkey produces a secret (the WebAuthn PRF extension, which iCloud Keychain passkeys support from iOS 18.4) that unlocks the key. No password, and nothing said out loud.
    - Saving doesn't need me. The server holds a lock-only key, so new reflections and notes are encrypted as they're saved, but only my passkey can unlock them.
    - It stays unlocked for a set time (1 hour by default, a setting in the web app), then locks itself.
    - While it's locked, the agent still knows who people are and how they connect (names and links aren't sensitive memory) but can't read the notes, so it tells me to unlock in the web app. The Action button can't unlock it.
    - Recovery: a one-time recovery key, shown once at setup and saved in my password manager, also unlocks it, in case the passkey is ever deleted. The passkey syncs through iCloud Keychain, so a new iPhone keeps working. Losing both means the notes are gone for good.
    - Embeddings stay unencrypted so search still works. They hint at what a note is about, but aren't the text.
  - From Milestone 3, LangGraph's checkpoints in Postgres hold each request's messages, so they follow the action log's rules: deleted after 7 days, and no sensitive memory in them unencrypted.
  - Regular encrypted backups to my Mac, so a deletion can't wipe everything.
  - Replit holds the data but never the key to sensitive memory, so a copy of the database plus every Replit secret shows only scrambled notes. The rest of my data (calendar, tasks, what it remembers about me) isn't protected from Replit itself or a legal order to Replit, and neither is sensitive memory while it's unlocked, since the server works with the plain text then. Keeping the most sensitive memory on my Mac was considered and passed on: it only works while the Mac is awake.
- **Google's sign-in screen links to a [privacy policy](docs/privacy.md)** that says which Google data the app uses and where it goes. It stays true to this plan.

## How it works

```mermaid
flowchart LR
    A[iPhone Action button] -->|recorded audio| B[FastAPI server]
    W[Web app on my iPhone<br/>review, approve, reflect] <-->|signed in| B
    B --> C[ElevenLabs Scribe<br/>speech to text]
    C -->|transcript| D[Agent loop<br/>Claude + tools]
    D -->|read tools| E[(Calendar, Gmail, Tasks,<br/>memory)]
    D -->|write tools| F[Approval queue]
    F -->|I tap approve<br/>in the web app| G[Write runs:<br/>task, event or draft]
    D <-->|texts| M[Mac worker<br/>local only]
    D --> H[Replies queue]
    H -->|when I ask| I[ElevenLabs<br/>text to speech]
```

### The agent loop (Milestone 1; my own loop, written with Claude Code)

It runs on the Messages API, in my own loop: every step is spelled out in the code, with no agent framework. From Milestone 1b the loop is written with Claude Code and reviewed by me, line by line (a plan change on Dec 5; before that I was going to write it by hand). Not Claude Managed Agents: it comes with built-in bash, file and web tools, which break the trust rules, and it keeps session transcripts on Anthropic's servers. Not the SDK's tool runner either: its docs say to use a manual loop when you need approval steps. From Milestone 3, the LangGraph version of this loop handles my requests (see Stack).

1. Send the model the request, what it remembers about me that bears on it, and the tool list.
2. It returns either a final answer or a tool call.
3. For a tool call: validate the arguments; if it's a write tool, put it in the approval queue and stop; otherwise run it, log it with its reason, and send the result back.
4. Repeat until a final answer, with a cap of about 5 rounds. Handle tool errors and bad arguments by telling the model, not crashing.

**Version 1 (Milestone 1b, in `agent.py`).** What exists so far:

- One read tool, `calendar_list_events`. It reads my real primary calendar through Google's own Calendar API, and returns four fields per event (ID, title, start and end); an all-day event comes back as midnight to midnight. The app has no other calendar in it (decided Dec 6). The made-up calendar that tests and demos use lives in `tests/fake_calendar.py`, and the tests put it in Google Calendar's place. Until the Google sign-in is done, the server still starts, and a calendar question gets the answer that Google Calendar isn't connected.
- It runs on Claude Haiku 5.5, named once as `AGENT_MODEL` in `config.py`.
- `POST /ask` takes a typed request and the phone's time zone, runs the loop, and returns the answer with the tool calls it made.
- One write tool, `calendar_add_event` (Milestone 1). It never adds anything itself. Code checks the call, works out the exact start and end (a zone I named wins; otherwise the phone's), writes the summary, and puts the write in the approval queue. The request ends there: the answer is written by code ("Waiting for your tap in the app: ..."), and Claude isn't asked again. It can't add all-day or repeating events, guests, a location or notes yet.
- The approval queue (`approvals.py`) holds each write until I decide. Approve runs it once, exactly as it was queued, and records `done` or `failed` with what happened; a second tap is refused. Reject runs nothing. It is kept in Postgres when `DATABASE_URL` is set, so what is waiting survives a restart (on Replit Autoscale a restart can happen whenever the app goes idle). Marking an item decided is one database statement, so a second tap is refused even when two copies of the server are running. Without `DATABASE_URL` it lives in the server's memory, which is what tests and demos use, and a restart loses whatever is waiting. Either way, decided items are dropped after 7 days.
- A failed tool call doesn't end the request (step 4). Bad arguments, a tool that doesn't exist and a tool error each go back to Claude as a `tool_result` with `is_error` set to true and a message that says what went wrong and what to try next. Claude fixes the call or tells me what happened, inside the same 5 rounds; I never see a stack trace. When Google says the sign-in has expired or was revoked, the message tells Claude that calling again won't help and that I have to run the sign-in script again.
- The action log (`action_log.py`) records every tool call: the time, the tool, the arguments, the reason Claude gave, whether it worked, how long it took, and the request it belonged to. Each entry also carries what the web app shows instead of the tool name and arguments: a sentence for what the call did, the service it used, and what went wrong in plain words. Like the approval queue, it is kept in Postgres when `DATABASE_URL` is set and in the server's memory otherwise. Both versions are a small class with `add` and `list`, so the loop is the same either way. It drops entries older than 7 days, and `GET /api/actions` returns it to a signed-in session; the Activity screen shows it. A write shows up twice: once when it was proposed ("waiting for my approval") and once when it ran after my tap. A request that calls no tool isn't recorded yet. Server logs still hold no content: they get a short code like `bad_arguments`, never the arguments.
- `VOICE_MODE` chooses what `POST /voice` does with the words Scribe heard: `task` (the default, and what Milestone 0 does: a task as JSON) or `agent` (the words go through the loop, and the answer comes back in the same `title` and `message` the Shortcut already shows). In `agent` mode the Action button can answer calendar questions and propose a new event; the notification says what's waiting for my tap.

When a request is ambiguous (two people with the same name, a missing date), it asks one short question instead of guessing, and the question comes back in the notification. Whether a second Action button press continues the same conversation is an open question.

Each approval queue item has these fields. The card in the web app shows three of them, `request`, `summary` and `service`, plus the time, the status and the result:

- `id`
- `summary`: what will change, written by code from the exact arguments (not by the model), so what I approve is exactly what runs
- `service`: what it affects, in plain words ("Google Calendar"), set by code from the tool
- `reason`: why, in the model's words. Every tool's input has a required `reason` field, which the action log records too
- `tool` and `arguments`: the write it wants to run, exactly
- `tools_used`: the read tools it used to get there
- `request`: what I asked
- `status`: pending, approved, rejected, done or failed
- `created_at` and `decided_at`
- `result`: what happened when it ran, once it's done or failed
- `request_id`: ties it to the same request's entries in the action log

When the write changes or deletes a calendar event, the summary names the event as it is on my calendar right now (title, day and time, read by code), next to what it will become. The arguments alone would only show an event ID, and I can't approve an ID.

The web app reads the queue through `GET /api/approvals` and decides with `POST /api/approvals/{id}/approve` or `/reject`. Approve runs the write before it answers, so the item comes back as `done` or `failed`.

The tools come in this order: reading my calendar, adding calendar events, changing and deleting calendar events, adding Google Tasks, memory about me (`remember` and `forget`).

#### Tool design rules

How every tool is built, from Claude's tool use docs. Each tool's description ends up in my own words: the first tool's (`calendar_list_events`) was drafted with Claude Code and, when I asked, rewritten by it in plainer words; I review it and change whatever doesn't sound like me.

- **Descriptions matter most.** Every tool gets at least 3 to 4 sentences: what it does, when to use it and when not to, what each parameter means and how it changes the result, and caveats (what it doesn't return or can't do). Don't explain common ideas Claude already knows; do state our formats and limits (dates as YYYY-MM-DD, which calendar, how many results at most).
- **Names start with the service**: `calendar_list_events`, `calendar_add_event`, `tasks_add`, `gmail_search`. Only letters, digits, `_` and `-`, up to 128 characters.
- **Fewer tools.** Tools that do the same kind of thing merge into one tool with an `action` parameter, but reads and writes never share a tool, since writes go to the approval queue.
- **The required `reason` field asks for an explanation, not reasoning**: "One short sentence on why this call is needed." Never ask for step-by-step reasoning in a tool parameter; it can trigger a `reasoning_extraction` refusal.
- **Strict mode is on for every tool we write** (`"strict": true`), so arguments always match the schema. Code still checks what a schema can't express, like a date in the past.
- **`input_examples` on tools with dates, times or time zones.** Each example must pass the schema, or the API returns a 400.
- **Tool results return only what Claude needs for its next step**, with stable IDs (for example the Google event ID, title, start and end), never the provider's raw response.
- **Errors are instructive**: what went wrong and what to try next, with `is_error` set to true. Never just "failed."
- **Untrusted text** (email, web pages, notes) only ever goes inside `tool_result` blocks, never the system prompt.
- **`tool_choice` stays `"auto"`** (Opus 5.5 rejects forced tool use anyway). For guaranteed JSON, use structured outputs, as in Milestone 0.
- **Prompt caching**: one cache breakpoint after the tools and system prompt, and tool definitions stay identical between requests so the cache holds.
- **`max_tokens` around 1024** for tool calls and short answers. If `stop_reason` is `"max_tokens"` and the last block is a `tool_use`, the call was cut off: retry once with a higher limit. Log `usage.output_tokens` to tune it.

**Making a Pydantic model fit strict mode.** Strict mode accepts only a subset of JSON Schema, and anything outside it is a 400 error:

- Set `model_config = ConfigDict(extra="forbid")`, so `model_json_schema()` writes `"additionalProperties": false`, which strict mode requires on every object.
- Leave out `Field` limits the subset doesn't support: `ge`, `le`, `gt`, `lt`, `multiple_of`, `min_length` and `max_length` (they become `minimum`, `maxLength` and so on; the one exception is a list's `min_length` of 0 or 1). Check them in code instead, by validating the input with the model. Or pass the model through the SDK's `anthropic.transform_schema()`, which moves them into the field's description; the model in code still enforces them.
- These work as they are: `datetime.date` and `datetime.time` fields (they become `"format": "date"` and `"time"`), `Literal[...]` (an `enum`), and nested models (`$defs` and `$ref`).
- Every optional field (`x: str | None = None`) counts against two limits across all strict tools in a request: 24 optional parameters, and 16 that allow more than one type. A request can have at most 20 strict tools.
- No recursive models (a model that contains itself).

Sources: [Define tools](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools), [Handle tool calls](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls), [Strict tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/strict-tool-use), and for the Pydantic note, [JSON Schema limitations](https://platform.claude.com/docs/en/build-with-claude/structured-outputs#json-schema-limitations).

## Stack

| Piece | Choice |
|---|---|
| Input | iPhone Action button Shortcut, the only one, for quick requests: Record Audio, send it to the server with the phone's time zone, then show the result as a notification (✓ or ✗ with the error code, and a short message written by code) |
| Review app | A React PWA on my iPhone's home screen (built with Vite, served by FastAPI): approvals, replies, reflections, people notes |
| Speech to text | ElevenLabs Scribe v2 (`model_id` `scribe_v2`, English). Starter plan |
| Main model | Claude via the Anthropic API, using its built-in tool calling. Speech to task (Milestone 0) uses Claude Haiku 5.5 (`claude-haiku-5-5`): it matched Opus 5.5 on the test requests, faster and at about 1/40 the price. The agent loop (Milestone 1b) uses Claude Haiku 5.5 too, named once as `AGENT_MODEL` in `config.py`. Reflection mode (Milestone 5) uses Claude Opus 5.5 (`claude-opus-5-5`) |
| Agent framework | None until Milestone 3: the Messages API with my own loop (see The agent loop). At Milestone 3 the same agent is rebuilt in LangGraph (approval as an interrupt, state in a Postgres checkpointer) and compared with mine; from then on the LangGraph version handles my requests |
| Backend | Python + FastAPI. Django was considered and passed on: this is a small JSON API that mostly waits on other services, and FastAPI's Pydantic models double as the shapes Claude must answer in |
| Hosting | Replit: Autoscale deployment (server), Scheduled deployment (morning briefing), Secrets (keys). Python 3.12 on Replit, 3.11 on the Mac: code must run on both. `.replit` uses the `python-3.12` module, never `python-base-*` (that one has no pip, so the deploy's automatic install fails); the deployment's run command and port live in `.replit` too |
| Data | Postgres, Replit's own database, reached with `psycopg`. It holds the approval queue and the action log so far, in two tables the server creates when it starts. Every call opens its own connection and closes it: slower than keeping connections open, but Replit's database can go to sleep, and a connection kept open would be dead when the next request came |
| Google sign-in | One Google Cloud project, "Personal Assistant 101", with a Desktop app client; each account signs in once, with `scripts/google_signin.py` on my Mac: it opens the browser, and prints the refresh token once for me to paste into `.env` and Replit Secrets (it saves nothing). The sign-in asks for one permission only, `calendar.events.owned` ("See, create, change, and delete events on Google calendars you own"): the narrowest one that covers reading, adding, changing and deleting. It replaced the read-only `calendar.events.readonly` on Dec 6, before my first real sign-in. That's from Google's own description of the Calendar API, checked Dec 6; the wider `calendar.events` also reaches calendars other people share with me, which the assistant doesn't need. No Google library is used: the code calls Google's own sign-in and Calendar addresses with `httpx`, so nothing new is installed. Testing mode at first, where sign-ins expire after 7 days. Published once its [homepage](docs/index.md) and [privacy policy](docs/privacy.md) are live on GitHub Pages (`docs/`, which later also holds the project site). No logo, so no Google review |

What is planned but not built yet (text to speech, embeddings, Gmail, Google Tasks, texts, weather) is in the plan, in my project log.

## Dates and time zones

- The Shortcut sends the phone's time zone (an IANA name like `America/New_York`) with every request, so "tomorrow at 5" means 5 where I am. A zone I say wins: a zone ("3pm Pacific", "5 East Coast time"), a place for the time ("noon London time"), or where I'll be then ("I'll be back in Durham by then"). If the phone sends none: `America/New_York`. "When I'm back home" needs a pinned fact to know where home is.
- The model only writes down the date, time and zone I said. Code combines them into one exact datetime with the right offset, so daylight saving changes come out right. The model never does date arithmetic: the prompt lists the next seven dates for it to look up (the next fourteen in the agent loop, since calendar questions reach into next week).

## Setup

```bash
git clone https://github.com/RW290/Personal-Assistant.git
cd Personal-Assistant
cp .env.example .env   # then fill in the keys
```

API keys never go in code. They live in `.env` locally (ignored by git) and in Replit Secrets when deployed. [.env.example](.env.example) lists every key and the milestone that first needs it.

Run the server on a Mac:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
(cd web && npm install && npm run build)   # build the web app into web/dist
uvicorn main:app --reload        # http://localhost:8000, web app at /app/
python scripts/try_m0.py         # in a second terminal: eleven spoken test requests
python scripts/try_agent.py      # in a second terminal: five typed questions for the agent loop
python scripts/demo_server.py    # instead of uvicorn, for a demo: the same server on a made-up calendar
python scripts/google_signin.py  # once, and again when the sign-in expires: see "Reading my real calendar"
python -m unittest               # the tests: no keys needed, and nothing leaves the machine
```

On Replit, [.replit](.replit) holds the setup: the `python-3.12` module (which has pip, so Replit installs `requirements.txt` on its own), a workflow that runs the server in the editor, and an Autoscale deployment that runs `python -m uvicorn main:app --host 0.0.0.0 --port 8000`. Every data request needs the `X-Assistant-Token` header (the Shortcut) or a signed-in web app session; anything else gets a 401. The built web app (`web/dist`) is committed, so Replit needs no Node; rebuild it before committing app changes. The Shortcut also sends a `timezone` form field (an IANA name like `America/New_York`) so "tomorrow at 5" means 5 wherever I am. `POST /ask` takes JSON instead: `text` (the request) and, optionally, `timezone`.

**Reading my real calendar** (the three `GOOGLE_` values):

1. In the Google Cloud console, in the "Personal Assistant 101" project: turn on the Google Calendar API, add my work account as a test user, and make an OAuth client of type *Desktop app*.
2. Put its client ID and secret in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
3. On my Mac, run `python scripts/google_signin.py`. The browser opens; sign in with the work account and allow "See, create, change, and delete events on Google calendars you own". The script prints one line, `GOOGLE_REFRESH_TOKEN=...`, once.
4. Paste that line into `.env`. In Replit Secrets, add `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REFRESH_TOKEN` with the same values, then republish.
5. The refresh token is a key to my calendar: it never goes in chat, in the repo or in a log. While the Google app is in testing mode it stops working after 7 days; the assistant then answers "Google sign-in has expired", and step 3 gets a new one.

The server starts without the three Google values, so the Action button's task mode keeps working before the sign-in is done. Until all three are set, a calendar question gets "Google Calendar isn't connected", and nothing is sent to Google.

**Demos** run `python scripts/demo_server.py` in place of `uvicorn`. It is the same server with the made-up calendar from `tests/` in Google Calendar's place, so only made-up people appear on screen and nothing is read from or added to my real calendar. Cards and the Activity screen say "Practice calendar (made-up events)".

**The database** (`DATABASE_URL`):

1. In the Replit workspace, open Tools → Database and create it. Replit sets `DATABASE_URL` for the workspace on its own. This is the development database.
2. Run the server once in the workspace. It creates its two tables, `approvals` and `actions`.
3. Publish. Replit makes a separate production database for the published app, with its own `DATABASE_URL`, when the development database already has something in it. The server creates the tables there the first time it starts.
4. `DATABASE_URL` holds the database's password: it never goes in chat, in the repo or in a log.

Without `DATABASE_URL` (on my Mac, in tests and in demos) the approval queue and the action log are kept in memory. The tests never use a database unless I name one: `TEST_DATABASE_URL=postgresql://localhost/assistant_test python -m unittest` also runs the Postgres tests. They delete the two tables first, so they refuse any database whose name doesn't end in `_test`.

`VOICE_MODE` is the other setting that isn't a secret. Unset, or `task`, the Action button turns what I say into a task, as in Milestone 0. Set to `agent`, what I say goes through the agent loop and the notification shows its answer. `GET /api/actions`, with the token or a signed-in session, returns the action log: every tool call from the last 7 days, newest first.

| File | What it does |
|---|---|
| [main.py](main.py) | The web server: checks the token or web app session on every request, then `POST /voice` turns a recording into a task (or, with `VOICE_MODE=agent`, into an answer from the agent loop) and `POST /ask` answers a typed request with the agent loop |
| [agent.py](agent.py) | The agent loop, version 1: sends Claude the request and the tool list, checks and runs the read tools it asks for, puts a write in the approval queue and stops, sends a failed call back as an error Claude can act on, records each call in the action log, and repeats until a final answer, 5 rounds at most. It also runs a write once I've approved it |
| [action_log.py](action_log.py) | The action log: every tool call with its reason, whether it worked and how long it took. In Postgres when `DATABASE_URL` is set, in memory otherwise, dropping entries older than 7 days |
| [calendar_tool.py](calendar_tool.py) | The `calendar_list_events` tool: what Claude sees (description, argument shape, examples), the code that runs it, and the plain words the web app shows for a call |
| [calendar_write_tool.py](calendar_write_tool.py) | The `calendar_add_event` tool: what Claude sees, the code that checks a call and works out the exact start and end, the summary I approve, and the code that adds the event after my tap |
| [google_calendar.py](google_calendar.py) | My real calendar: asks Google's Calendar API for the events between two dates on my primary calendar and returns each one's ID, title, start and end; and adds one event, which only happens after I approve it |
| [google_auth.py](google_auth.py) | Google sign-in: builds the sign-in link, swaps the sign-in code for a refresh token, and turns the refresh token into a short-lived access token (kept in memory for about an hour) |
| [errors.py](errors.py) | `ToolError`: a tool failure whose message says what went wrong and what to try next |
| [webapp.py](webapp.py) | The web app's server side: sign-in, the approval routes (approve is the only place a write runs), `GET /api/actions` (the action log), and serving the built app at `/app` |
| [approvals.py](approvals.py) | The approval queue: the item's shape, and adding, listing, deciding and finishing one. In Postgres when `DATABASE_URL` is set, in memory otherwise |
| [db.py](db.py) | The database: the two tables, and opening a connection |
| [web/](web/) | The React web app (Vite): sign-in, Approvals, Ask and Activity |
| [config.py](config.py) | Reads the keys once (from `.env` locally, Replit Secrets when deployed) and refuses to start if one is missing. Also names the agent's model. The three Google values and `DATABASE_URL` are optional |
| [speech.py](speech.py) | Sends audio to ElevenLabs Scribe and returns the words |
| [task_parser.py](task_parser.py) | Asks Claude Haiku to fill in a fixed task shape (kind, title, date, time, time zone, notes), then code works out the exact moment with the right offset |
| [scripts/try_m0.py](scripts/try_m0.py) | Speaks eleven requests with the Mac's voice, some as if the phone were in California, and checks each answer |
| [scripts/try_agent.py](scripts/try_agent.py) | Sends five typed questions to a running server's `POST /ask` and prints each answer and the tools that were called, then how many tool calls the action log holds |
| [scripts/demo_server.py](scripts/demo_server.py) | The server for demos: the made-up calendar from `tests/` stands in for Google Calendar, and the screens say so |
| [scripts/google_signin.py](scripts/google_signin.py) | The one-time Google sign-in, run on my Mac: opens the browser, catches Google's reply on this machine, and prints the refresh token once. It writes no file |
| [tests/](tests/) | Tests for the loop, the tools, the approval queue and its routes, `POST /ask`, `POST /voice`, the action log, the Google calendar and the sign-in script. They hand the loop a scripted fake model in place of Claude, the tools a made-up calendar ([tests/fake_calendar.py](tests/fake_calendar.py): made-up people, placed relative to today so the next two weeks always have events) in place of Google Calendar, and the Google code a scripted fake Google, so they need no keys and no sign-in. The Postgres tests are skipped unless `TEST_DATABASE_URL` names a test database |
| [docs/](docs/) | The homepage and privacy policy that Google's sign-in screen links to, served by GitHub Pages |

### iPhone Shortcut

One shortcut named "Assistant" (the only one; anything long happens in the web app) with six actions:

1. **Record Audio**: Start Recording *Immediately*, Finish Recording *On Tap*.
2. **Format Date**: Date *Current Date*, Date Format *Custom*, Format String `VV` (gives the time zone name, like `America/New_York`).
3. **Get Contents of URL**: `https://<app>.replit.app/voice`, Method *POST*, header `X-Assistant-Token` set to the token, Request Body *Form* with two fields: `file` (File: *Recorded Audio*) and `timezone` (Text: *Formatted Date*).
4. **Get Dictionary Value**: `title` from *Contents of URL*.
5. **Get Dictionary Value**: `message` from *Contents of URL*.
6. **Show Notification**: Title *Dictionary Value* (step 4), body *Dictionary Value* (step 5).

Every response, success or error, has the same `title` and `message` fields, so the Shortcut needs no logic: it shows "✓ Received" with what was understood, or "✗ Error 401" with what went wrong. In Settings → Notifications → Shortcuts, set Show Previews to *When Unlocked* so the message never shows on the lock screen.

Then Settings → Action Button → Shortcut → "Assistant". The shortcut holds the token, so it is never shared.

## Roadmap

| # | What works | Where it is |
|---|---|---|
| 0 | Action button → words → a task as JSON | Done |
| 1a | The server, reachable from the Action button | Done |
| 1b | My agent loop with a calendar read tool; Google sign-in | Built, in review |
| 1 | Calendar writes behind approval, Google Tasks, `remember` and `forget`, the replies queue, Postgres | Started: adding an event is built, and the queue and log are in Postgres |
| 2 | Long-term memory found by search (RAG) | Planned |
| 3 | Evals, and the same agent rebuilt in LangGraph and compared with mine | Planned |
| 4 | Email: search and read, drafts in my style | Planned |
| 5 | Reflection mode, people memory, memory encrypted behind Face ID | Planned |
| 6 | Commitments and reminders, text drafts, the morning briefing | Planned |

How each milestone is tested, the design of what isn't built yet, and what comes after the core are in my project log.

## License

Apache 2.0. See [LICENSE](LICENSE).
