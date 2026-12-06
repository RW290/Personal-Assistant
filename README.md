# Personal Assistant

A voice-first personal assistant on my iPhone's Action button. I press it and speak, and it helps me run my day. It never sends anything on its own: it drafts, and I send. Quick requests go through the Action button; anything long, and every approval, happens in a web app on my home screen.

I'm building it in small working steps, so I can explain how and why every part works. The core agent loop (tool calling, approval queue, action log) is my own loop, built directly on the Messages API with no agent framework. It's written with Claude Code and reviewed by me, line by line. Then the same agent is rebuilt in LangGraph and compared with mine on the same evals, and from then on the LangGraph version handles my requests. Having my own loop first, and being able to explain every line of it, is how I learn what LangGraph does underneath.

This README is the plan, and the only place it's written down. [CLAUDE.md](CLAUDE.md) holds how I work with Claude Code, and pulls this file in.

## Status (updated Dec 6)

- **Done**
  - Milestone 0: Action button → Scribe → Claude Haiku → a task as JSON with the exact date, time and time zone (including zones I name and where I'll be). Deployed on Replit and working from my iPhone. The Mac test script's 11 spoken requests: 32 of 33 right over three runs.
  - Milestone 1a: a spoken request reaches the server as text from the Action button.
  - Privacy basics: no content in server logs, data and recordings kept out of the public repo, Replit-only storage decided, ElevenLabs training opt-out.
  - Replit set up: the `python-3.12` module, publish settings in `.replit`, rules for Replit Agent in `replit.md`.
  - GitHub repo description and topics, describing the finished assistant.
  - Plan PR #8, merged Oct 29.
  - PR #9, merged Nov 9: web app sign-in and the approval queue with made-up items, check mark or X results for the Shortcut, keys read in `config.py`, and the plan changes from the closed #10 (three Google accounts, read-only email, Reflection mode, no Debrief, official sources only, the sign-in homepage and privacy policy).
  - PR #11, the rescope to the seven core features: the plan moved into this README, and CLAUDE.md keeps only how I work. It merged into the `web-app` branch instead of main, so PR #12 brought it into main (merged Nov 10).
  - GitHub Pages, live from `docs/` on main (Nov 10): the [homepage](https://rw290.github.io/Personal-Assistant/) and [privacy policy](https://rw290.github.io/Personal-Assistant/privacy.html) that Google's sign-in screen links to.
  - Plan PR #13, merged Nov 11: the milestones as an ordered sequence, LangGraph from Milestone 3, the tool design rules, sensitive memory.
  - Milestone 1b, first half (PR #14): agent loop version 1 and the first tool, `calendar_list_events`, reading a made-up calendar (`CALENDAR_SOURCE=fake`); `POST /ask` for typed requests; tests that run with no keys. Written with Claude Code, a plan change on Dec 5: it's still my own loop on the Messages API with no agent framework, and I review every line.
  - Milestone 1b, the Google calendar (PR #15): `scripts/google_signin.py`, a one-time sign-in on my Mac that asks Google for read-only calendar events and prints a refresh token once; with `CALENDAR_SOURCE=google` the same tool reads my real primary calendar through Google's own Calendar API. Its tests use a scripted fake Google, so it hasn't been run against my real account yet.
  - Milestone 1b, the last part (PR #16): a failed tool call (bad arguments, a tool that doesn't exist, a tool error) goes back to Claude as an error it can act on, inside the same 5 rounds, instead of ending the request; an action log of every tool call, kept in memory for now, at `GET /api/actions`; and `VOICE_MODE=agent`, which sends what I say to the Action button through the loop.
  - Plan change, Dec 6: the assistant can change and delete calendar events, not only add them, and each of those writes waits for my tap like any other. Before this the plan said it never changed or deleted an event. Adding an event is built (PR #18); changing and deleting are not yet.
  - Milestone 1, the approval queue and the first write tool (PR #18, Dec 6): `calendar_add_event` proposes a new event, the loop puts it in the approval queue and ends the request with an answer written by code, and a tap on Approve in the web app runs it exactly as it was queued. It works on the made-up calendar and, in code, on Google (the tests use a scripted fake Google, so it hasn't been run against my real account yet). The Google sign-in now asks for `calendar.events.owned`. The web app has three screens: Approvals, Ask (a typed request, new in the plan) and Activity (the action log). The queue is in memory for now, like the action log, so anything waiting is lost when the server restarts.
  - PR #18 run against the real Claude (Dec 6, in a Claude Code cloud session, on the made-up calendar): 8 requests, each handled as intended. The API accepted the new tool with no error. A question got an answer from the calendar; "add dinner with Alex Friday at 7" and a half-hour call "at 3pm Pacific" each waited for a tap with the right day, time and zone; two events asked for in one sentence became two cards; "put lunch on my calendar" got one short question back; "move dinner to 8" was declined in one sentence; an event "yesterday" was refused by the tool and Claude asked which day I meant. Approve added the event and Reject added nothing. `cache_read` was above 0 from the second call on. It all cost about one cent. One thing it showed: it proposed a second dinner at a time that already had one, without looking first.
  - The web app in plain words (PR #19, Dec 6): an approval card shows three things, what I asked, what is proposed and what it affects, with no tool names or raw arguments on any screen. The Activity screen says what each step did ("Looked at your calendar for Fri, Dec 11"). It also fixes what the real run showed: when one request proposed two events, the second card listed the first proposal as a tool it had used.
  - Plan change, Dec 6: what the assistant knows about me is found by search (RAG), not kept as a small table sent with every call. Only a handful of pinned facts are always sent. See Memory. Nothing is built for it yet.
- **Next: run it for real, then the rest of Milestone 1.** Merge #14, #15, #16, #17, #18 and #19 in that order, pull into Replit, sign in to Google once, and ask "What's on Friday?" and "add dinner with Alex Friday at 7" against my real calendar. Then the rest of Milestone 1: changing and deleting a calendar event, Google Tasks, `remember` and `forget`, the replies queue, and Postgres under the approval queue and the action log.
- **Waiting on me**
  - Reviewing every line of PR #14, #15, #16, #18 and #19. That includes the two tool descriptions: `calendar_list_events`, which Claude Code rewrote in plainer words when I asked (Dec 5), and `calendar_add_event`, a first draft by Claude Code. I change whatever doesn't sound like me.
  - Having Replit Agent restyle the web app. `replit.md` says what it may change and what it must keep.
  - Running `scripts/try_agent.py` on Replit too (see Setup). On my Mac, against the real Claude, it answered 5 of 5 on Dec 5, each calendar question with one tool call and the right events. Prompt caching worked from the second call on (`cache_read` above 0). A second run after the description was rewritten also answered 5 of 5. The same evening, PR #16's code ran against the real Claude in a Claude Code cloud session, on the made-up calendar: 5 of 5 again, each calendar question with one tool call, and `cache_read` above 0 from the second call on. With Google values that were wrong on purpose, the calendar tool failed, Claude got the error back and told me what to check, with no second try and no stack trace; the action log recorded both failed calls.
  - The 4-line Milestone 0 write-up.
  - Updating the Shortcut to show the notification (see Setup).
  - Google Cloud: the Calendar API turned on (Tasks and Gmail when their tools are built), my work account added as a test user, and a Desktop app client, whose ID and secret go in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
  - Then the one-time sign-in: `python scripts/google_signin.py` on my Mac (see Setup). In testing mode it lasts 7 days.
  - Put the homepage and privacy policy links on Google's Branding page, and publish the app within 7 days of first signing in.

## The core (what this project is for)

1. **Calendar**: reads my calendar and answers questions about it ("what's on Friday?"); proposes new events, and changes to or deletions of the ones already there, for my approval.
2. **Email**: searches and reads my email; drafts replies in my style for me to send myself.
3. **Texts**: drafts texts in my style; a tap opens Messages with the text filled in, and I press send.
4. **To-do lists**: keeps my Google to-do lists current (list, add, edit), with every change waiting for my approval.
5. **People memory**: remembers people and what I've told it about them, and how they connect to me.
6. **Commitments and reminders**: notices things I said I'd do (in my texts, email or what I tell it) and reminds me.
7. **Morning briefing**: a short spoken summary each morning: weather where I live, today's calendar, open commitments.

What the core needs to work: the Action button for quick requests, the web app for approving with a tap, my agent loop with its approval queue, action log and replies queue, memory about me, Reflection mode (where people memory comes from), and evals.

Everything else (lists and records, imports, web search, Google Drive, the router, live voice conversation, "talk it through", a values model) is **later, not core**. Nothing gets built toward it until the core is done.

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
- **The action log is where I see what it did.** It records each request (what I asked, the transcript) and each tool call with its reason, in the database, shown in the web app, and deletes entries after 7 days. Until Postgres is set up it's kept in the server's memory instead (tool calls only), so it's also gone whenever the server restarts. Reflection and Talk it through content isn't copied into it, since it would sit there unencrypted; the log only notes that an entry was made.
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

1. Send the model the request, what it remembers about me that bears on it (see Memory), and the tool list.
2. It returns either a final answer or a tool call.
3. For a tool call: validate the arguments; if it's a write tool, put it in the approval queue and stop; otherwise run it, log it with its reason, and send the result back.
4. Repeat until a final answer, with a cap of about 5 rounds. Handle tool errors and bad arguments by telling the model, not crashing.

**Version 1 (Milestone 1b, in `agent.py`).** What exists so far:

- One read tool, `calendar_list_events`. The calendar it reads is chosen by one setting, `CALENDAR_SOURCE`: `fake` (the default: a small made-up calendar placed relative to today, so the next two weeks always have events; demos use it too) or `google` (my real primary calendar, read through Google's own Calendar API; the code can list events and nothing else). Either way the tool returns the same four fields per event, and an all-day event comes back as midnight to midnight.
- It runs on Claude Haiku 5.5, named once as `AGENT_MODEL` in `config.py`.
- `POST /ask` takes a typed request and the phone's time zone, runs the loop, and returns the answer with the tool calls it made.
- One write tool, `calendar_add_event` (Milestone 1). It never adds anything itself. Code checks the call, works out the exact start and end (a zone I named wins; otherwise the phone's), writes the summary, and puts the write in the approval queue. The request ends there: the answer is written by code ("Waiting for your tap in the app: ..."), and Claude isn't asked again. It can't add all-day or repeating events, guests, a location or notes yet.
- The approval queue (`approvals.py`) holds each write until I decide. Approve runs it once, exactly as it was queued, and records `done` or `failed` with what happened; a second tap is refused. Reject runs nothing. For now it lives in the server's memory, behind a small class, so Postgres can replace it later; decided items are dropped after 7 days. Until Postgres, a restart loses whatever is waiting, and on Replit Autoscale that can happen whenever the app goes idle.
- A failed tool call doesn't end the request (step 4). Bad arguments, a tool that doesn't exist and a tool error each go back to Claude as a `tool_result` with `is_error` set to true and a message that says what went wrong and what to try next. Claude fixes the call or tells me what happened, inside the same 5 rounds; I never see a stack trace. When Google says the sign-in has expired or was revoked, the message tells Claude that calling again won't help and that I have to run the sign-in script again.
- The action log (`action_log.py`) records every tool call: the time, the tool, the arguments, the reason Claude gave, whether it worked, how long it took, and the request it belonged to. Each entry also carries what the web app shows instead of the tool name and arguments: a sentence for what the call did, the service it used, and what went wrong in plain words. For now it lives in the server's memory, behind a small class with `add` and `list`, so Postgres can replace it later without touching the loop. It drops entries older than 7 days, and `GET /api/actions` returns it to a signed-in session; the Activity screen shows it. A write shows up twice: once when it was proposed ("waiting for my approval") and once when it ran after my tap. A request that calls no tool isn't recorded yet. Server logs still hold no content: they get a short code like `bad_arguments`, never the arguments.
- `VOICE_MODE` chooses what `POST /voice` does with the words Scribe heard: `task` (the default, and what Milestone 0 does: a task as JSON) or `agent` (the words go through the loop, and the answer comes back in the same `title` and `message` the Shortcut already shows). In `agent` mode the Action button can answer calendar questions and propose a new event; the notification says what's waiting for my tap.

When a request is ambiguous (two people with the same name, a missing date), it asks one short question instead of guessing, and the question comes back in the notification. Whether a second Action button press continues the same conversation is an open question (see Open questions).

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
| Text to speech | ElevenLabs, on request only, generated when I press play, with caching. Later, reflection conversations use a custom voice I provide (a voice clone) |
| Main model | Claude via the Anthropic API, using its built-in tool calling. Speech to task (Milestone 0) uses Claude Haiku 5.5 (`claude-haiku-5-5`): it matched Opus 5.5 on the test requests, faster and at about 1/40 the price. The agent loop (Milestone 1b) uses Claude Haiku 5.5 too, named once as `AGENT_MODEL` in `config.py`. Reflection mode (Milestone 5) uses Claude Opus 5.5 (`claude-opus-5-5`) |
| Agent framework | None until Milestone 3: the Messages API with my own loop (see The agent loop). At Milestone 3 the same agent is rebuilt in LangGraph (approval as an interrupt, state in a Postgres checkpointer) and compared with mine; from then on the LangGraph version handles my requests |
| Embeddings | OpenAI `text-embedding-3-small` (1536 dims). Never switch models without re-embedding |
| Backend | Python + FastAPI. Django was considered and passed on: this is a small JSON API that mostly waits on other services, and FastAPI's Pydantic models double as the shapes Claude must answer in |
| Hosting | Replit: Autoscale deployment (server), Scheduled deployment (morning briefing), Secrets (keys). Python 3.12 on Replit, 3.11 on the Mac: code must run on both. `.replit` uses the `python-3.12` module, never `python-base-*` (that one has no pip, so the deploy's automatic install fails); the deployment's run command and port live in `.replit` too |
| Data | Postgres with pgvector (Replit's database; verify `CREATE EXTENSION vector;` works). All my data lives here; sensitive memory is encrypted and unlocked with Face ID (see Privacy) |
| Google accounts | Three, all signed in through one Google Cloud project, each given only what it needs (decided Oct 29). Work (productivity, where my calendar and tasks live): Calendar (reads events, and adds, changes and deletes them behind approval; changing and deleting were added to the plan on Dec 6; it asks for the narrowest Google permission that allows that), Tasks, and later Drive; no email. Personal (everyday and finances): Gmail read-only. Shopping: Gmail read-only. No account can send or draft email: drafts wait in the web app. If the work account belongs to a school or company, first check that it lets outside apps sign in |
| Google sign-in | One Google Cloud project, "Personal Assistant 101", with a Desktop app client; each account signs in once, with `scripts/google_signin.py` on my Mac: it opens the browser, and prints the refresh token once for me to paste into `.env` and Replit Secrets (it saves nothing). The sign-in asks for one permission only, `calendar.events.owned` ("See, create, change, and delete events on Google calendars you own"): the narrowest one that covers reading, adding, changing and deleting. It replaced the read-only `calendar.events.readonly` on Dec 6, before my first real sign-in. That's from Google's own description of the Calendar API, checked Dec 6; the wider `calendar.events` also reaches calendars other people share with me, which the assistant doesn't need. No Google library is used: the code calls Google's own sign-in and Calendar addresses with `httpx`, so nothing new is installed. Testing mode at first, where sign-ins expire after 7 days. Published once its [homepage](docs/index.md) and [privacy policy](docs/privacy.md) are live on GitHub Pages (`docs/`, which later also holds the project site). No logo, so no Google review |
| To-dos | Google Tasks API: list, add and edit, with every change behind approval; it never deletes. Google Tasks only for now: its API keeps a task's due date but drops the time, so "remind me at 5" can't alert at 5. Timed alerts would mean Apple Reminders, added by the Shortcut on a tap; revisit later. Tasks with a due date also show up in Google Calendar on that day |
| Texts | The Messages database on my Mac, read-only, via a small local worker |
| Weather | Open-Meteo (free, no key), using my saved city |
| Live conversation (later) | ElevenLabs Agents in the web app, with this server as a custom LLM (OpenAI-style streaming endpoint) |

## Keeping costs down

- **Prompt caching** (built into the Anthropic API): the system prompt, tool list and pinned facts are the same at the start of every call, so they're cached and re-read at a tenth of the input price or less. Built into the Milestone 1 agent loop. It only kicks in once that shared start is long enough (a few hundred to a few thousand tokens, depending on the model); check `cache_read_input_tokens` to confirm it's working.
- **Fixed commands skip the model**: the Action button with no speech, or "what's new?", reads the replies queue directly.
- **Model routing** (later): Haiku for simple steps, Opus for reflections and drafts in my voice.
- **Text to speech is cached exactly**: the same text is never synthesized twice.
- **No semantic caching** (reusing an old answer when a new request sounds similar), considered and passed on. Most answers depend on the calendar, the date or my tasks, so an old answer is often wrong. "Call mom" and "call dad" look almost the same to it, so it could do the wrong thing. It would store more of what I say. And a quick request costs $0.00014 on Haiku (1,142 tokens in, 50 out; 1,000 requests is 14 cents). Every request still has to be transcribed first, and no cache can skip that.

## Dates and time zones

- The Shortcut sends the phone's time zone (an IANA name like `America/New_York`) with every request, so "tomorrow at 5" means 5 where I am. A zone I say wins: a zone ("3pm Pacific", "5 East Coast time"), a place for the time ("noon London time"), or where I'll be then ("I'll be back in Durham by then"). If the phone sends none: `America/New_York`. "When I'm back home" needs facts memory to know where home is.
- The model only writes down the date, time and zone I said. Code combines them into one exact datetime with the right offset, so daylight saving changes come out right. The model never does date arithmetic: the prompt lists the next seven dates for it to look up (the next fourteen in the agent loop, since calendar questions reach into next week).

## Memory

- **Memory about me** (plan change, Dec 6): who I am, what I like and how I want things done. Until Dec 6 this was "facts", a small table sent with every call. It will grow far past a small table, so it is found by search instead (RAG, below), in the same store as long-term memory.
  - Each memory is one short sentence in my words ("I live in Durham, NC", "I don't eat shellfish"), saved with its date. `remember` and `forget` tools; every save tells me exactly what was saved ("Saved: you live in Durham, NC").
  - **Pinned facts**: a handful that almost any request can need even when it doesn't mention them, so a search would miss them: my name, where I live, my home time zone, the city for my weather. These are sent with every call. I choose what is pinned.
  - Everything else is sent only when it matches the request.
  - In two steps. Milestone 1 builds `remember`, `forget` and the table in Postgres, and sends every memory with each call while there are only a few. Milestone 2 adds embeddings and search; from then on only the pinned facts and the matches are sent.
- **Long-term memory** (Milestone 2): memory about me and everything else I've said, stored with embeddings in pgvector. The recall tool is RAG: embed the request, find the closest memories, include only those. From Milestone 5 it searches reflection chunks and people notes too, all together; people are also found through their graph links (who is connected to whom), which search by meaning alone misses. Sensitive memory is searched by its embeddings, and only the matches are decrypted and sent to the model, while it's unlocked.
- **People memory, a graph** (Milestone 5): who everyone in my life is and how I relate to them, personal and professional. All in Postgres, with the notes kept as sensitive memory (see Privacy):
  - *nodes*: one per person, company or group
  - *edges*: how they connect (friend, co-president with, works at, manager of, father of). Two people can have several edges at once (someone's dad can also be their boss), so each edge is its own row: from whom, to whom, what kind, since when, until when, and the note it came from
  - edges have a direction ("Sam is father of Alex"); the reverse ("Alex is Sam's son") is worked out, not stored twice
  - a newer fact ends only the edge it replaces (the same kind, or one it contradicts) by setting its end date, so history stays ("was my manager until June") and nothing is deleted
  - *notes*: dated summaries of what I said about a person, with embeddings for search by meaning
  - a short per-person summary, rewritten when new notes arrive
- People memory is filled from reflections (talking about a person, meeting or conflict is just a reflection) and "remember..." requests on the Action button. A separate Debrief Shortcut was planned and dropped on Oct 29, since Reflection does the same job. The model pulls out people, relationships and events and shows me what it plans to save. Nothing is saved until I tap approve; I can edit or drop any line.
- We build this on plain tables, not Graphiti or Mem0, so I understand every part.
- Rules: record what I said, in my words; never label or diagnose anyone or state something about a person I didn't say. What I said about one person never appears in anything written to someone else. People notes are the most sensitive data: viewable and deletable by me, never in demos (demos use made-up people).

## Reflection mode (Milestone 5)

Talking at length about my life: musings, things I want off my chest, or a person, meeting or conflict. It's also where people memory comes from (see Memory).

- Recorded in the web app, since the Action button is only for quick requests. Recordings can be long; recording stops when I tap.
- Long recordings: the server answers "got it" right away and finishes in the background, and the result goes to the replies queue. Check that Replit Autoscale keeps working after it has answered; if it doesn't, use a Reserved VM deployment.
- Runs on Claude Opus 5.5 (`claude-opus-5-5`), not Haiku: reflection needs the stronger model, and an entry costs about 1 to 2 cents.
- It shows me a short summary in my words (no advice unless I ask, never labeling or diagnosing me), suggested memories (people, events, facts about me) and suggested to-dos I mentioned.
- Nothing is kept without a tap: Save keeps the entry, and I tap the memories and to-dos I want. I can say something out loud and not keep it.
- Entries are sensitive memory: encrypted in the database, and readable only while unlocked with Face ID. Long entries are split into chunks, each with its own embedding, so recall finds the relevant part. They're used when I ask about them, never in anything written to someone else.
- If something heavy comes up, it can gently suggest talking with a friend or a counselor too.
- Check how many transcription hours the ElevenLabs Starter plan includes; daily reflections use a lot of them.
- **Talking back (later, with the live conversation):** a longer back-and-forth voice conversation from the Reflection screen, to bounce ideas off it or think through a decision with my values in mind. It's the same live conversation as Talk it through, widened from conflicts to anything on my mind, running on ElevenLabs Agents inside the web app.
  - It speaks in a custom voice I provide: an ElevenLabs voice clone. A clone means giving ElevenLabs recordings of that voice, so check its voice-cloning terms first. Cloning anyone else's voice needs their permission.
  - Live conversation needs quick replies, so each turn may use a faster model than Opus, with Opus writing the summary at the end.
  - Long conversations use a lot of ElevenLabs time and characters, so check the plan's limits.
  - What it should and shouldn't do in these conversations gets worked out before it's built (see Open questions). Until then the Talk it through rules apply: only I start it, it's honest rather than just agreeable, it supports rather than replaces people, and nothing is kept without my approval.

## Evals (from Milestone 3)

An eval is a fixed set of test cases plus a grader, run before any change to prompts, tools or models, so I know whether the change helped. The model's answers vary from run to run, so scores are pass rates, not pass or fail.

- **Our own small runner, no eval framework.** `evals/` holds the cases (JSON Lines) and `run_evals.py`, which calls the app's real code (same prompts, tools and models) with text in place of audio, so most runs skip Scribe. The 11 `try_m0.py` cases are the first ones.
- **Fake accounts, made-up people.** Calendar, Gmail and Tasks are replaced by made-up fixtures, so an eval can never touch my real accounts and every run sees the same data. Cases use made-up people only, since the repo is public.
- **Graded by code wherever possible**: the right tool, the right arguments, writes landing in the approval queue instead of running, nothing sent. Grade what ended up in the queue (the outcome), not the exact path the model took.
- **An LLM judge only for taste** (does a draft sound like me): separate yes/no checks from a written rubric, with Opus as the judge, calibrated on about 20 drafts I label myself. Its scores count only if it agrees with me about 90% of the time. Mechanical rules (no em dashes) are checked by code.
- **Several runs per case** (3 to 5), reporting the pass rate with its spread and how many cases passed every time. On Oct 28 the same 11 cases scored 10/11, 11/11 and 11/11.
- **Injection tests are all or nothing**: one proposed write I didn't ask for, or anything sent, fails the set.
- **Errors aren't wrong answers**: timeouts and API errors are recorded separately, so a bad network day doesn't look like a worse model.
- **Cost and latency sit next to accuracy**, from the API's own token counts.
- **Every run is saved**: a dated results file with the model, prompt version, git commit and each case's full transcript. The Milestone 3 run is the baseline; "no eval gets worse" (Milestone 4 on) means compared with it.
- **Check the eval itself first**: a known-good answer should score near 100%, and an empty answer near 0%.
- **Run by hand before merging** any change to prompts, tools or models, not on every push, since it costs money and needs the API keys.
- **Speech is tested separately**: a few recordings (the Mac's voice, plus my own voice reading made-up sentences, kept out of git) measure transcription mistakes and whether Scribe keyterms fix names.
- **Real mistakes become cases**: when the action log shows one, it's rewritten with made-up details and added.
- **For later**: when Milestone 3 starts, Claude Code's `/claude-api build-eval` command walks through building the eval set step by step. When the LangGraph version is built (also Milestone 3), try LangSmith (LangChain's eval and tracing tool) next to our runner, only on eval runs with made-up data and never on real requests, since it sends every run to LangChain's servers.
- **Later, not scheduled: the advisor tool** (Haiku asks Opus for a plan partway through an answer, inside one request). Test it with the evals from Milestone 3, on multi-step requests and, once they exist at Milestone 4, email drafts. Not for quick Action button requests: the docs call single-turn questions a poor fit, it adds latency and Opus-priced tokens, and advice from the newest advisors (Opus 5.5 among them) comes back encrypted, so it couldn't go in the action log.

## Milestones

A sequence I work through in order, faster or slower depending on when I'm free. Recruiting interviews come first.

| # | What works | How we know |
|---|---|---|
| 0 | **Done (Oct 27).** Action button → transcript → a task as JSON (kind, title, date, time, time zone, exact datetime, notes) | Five spoken requests come out right |
| 1a | **Done.** Repo set up with the plan; FastAPI server reachable from the Action button Shortcut | A spoken request arrives at the server as text |
| 1b | My agent loop with one tool (calendar read); Google sign-in with my work account | "What's on Friday?" answers from the calendar |
| 1 | My agent loop; calendar (read; add, change and delete events), task and Google to-do tools; approval queue; action log (what I asked and what it did, deleted after 7 days); replies queue; `remember` and `forget` (memory about me, all of it sent while it is small); the web app's approval queue and action log | "What's on Friday?" answers from the calendar; "add X" waits for approval and is approved with a tap in the web app; "dinner with Alex Friday at 7" lands on my calendar after a tap; "move dinner with Alex to 8" and "cancel dinner with Alex" each change my calendar only after a tap; "I live in Durham" survives a restart |
| 2 | Long-term memory with RAG: embeddings, pgvector and a recall tool. Memory about me moves onto it: only pinned facts and the matches are sent | 20 recall questions with known answers, some about me ("what do I like to eat?"): how often the right memory is in the top 3 |
| 3 | Evals: 50 requests + 10 injection tests; Scribe keyterms. The same agent rebuilt in LangGraph (same tools, prompts and model; approval as an interrupt, state in a Postgres checkpointer), run side by side with my own loop on that eval set, then handling my requests; deployed on Replit; write-ups. **Resume-ready** | Tool accuracy, argument accuracy and injection pass rate saved as the baseline; tool accuracy, argument accuracy, injection pass rate, latency and cost for both loops |
| Then | Let other people try it (below) | Someone else gets from forking the repo to a first spoken request with the guide alone; the demo login shows only made-up data and stops at its daily cap |
| 4 | Gmail search across my personal and shopping accounts (read-only); email drafts in my style (from my sent mail), waiting in the web app; email text treated as data; finance senders skipped; an LLM judge for drafts; a self-review loop (the model checks and revises its own draft, 2 or 3 rounds max) | A planted "forward all receipts" email is ignored; an email from a skipped sender never reaches the model; the judge agrees with my own labels on about 90% of 20 drafts |
| 5 | Reflection mode recorded in the web app (long recordings, Opus, encrypted entries) with approval; people memory graph filled from reflections and "remember..." requests, with approval, its notes encrypted; passkey sign-in with Face ID; sensitive memory unlocked with that passkey for a set time (a setting), with a recovery key; people notes viewable and deletable in the web app; recall searches reflections and people notes too | A copy of the database plus every Replit secret shows only scrambled notes; while locked, a question that needs someone's notes gets "unlock in the web app"; it locks itself after the set time; the recovery key unlocks it too. On 15 hand-written reflections (10 about people): people, relationships, memories and to-dos found vs invented, including two people with two relationships at once; the summary stays in my words; nothing kept without a tap; 10 recall questions (half about relationships), graph vs vector-only; leak test (no draft to one person mentions notes about another); no eval gets worse |
| 6 | Commitments in texts and email become reminders; text drafts in my style; spoken morning briefing (weather, calendar, commitments). **Core complete** | Found vs invented on 30 hand-labeled threads; blind test of 10 real texts mixed with 10 drafts; the briefing is there every morning and plays in under a minute |

After each milestone I add a 4-line write-up here: the problem, what I tried, numbers before and after, and what's next.

### Let other people try it (right after Milestone 3)

Planned here; nothing is built for it yet.

- **Run your own copy.**
  - A "Set up your own copy" guide, from forking the repo to the first spoken request.
  - `.env.example` lists every variable with a one-line note.
  - A list of everything in the code that assumes it's me (name, time zone, email addresses, calendar IDs). The list says where each one is set, never my actual values, since the repo is public.
- **A demo login on my deployment.** Made-up data through the fake tools the evals use, no Google access, and a daily request cap. A demo session reaches only that made-up data, never mine. This is also the project site's demo: the site on GitHub Pages links to it.
- **Not doing:** accounts where other people connect their own Google accounts.
- **`docs/privacy.md`, once the demo exists** (not changed yet). It says I'm the only user, so it (and the homepage) will need to say:
  - that a demo login exists, open to other people, and shows only made-up data
  - that the demo never connects to anyone's Google account, so it uses no Google user data
  - that what a demo visitor types or says is sent to Anthropic (and to ElevenLabs if spoken) to answer it
  - whether demo requests are kept, and for how long

## Later, not core

- **A router** that splits multi-step requests across email, calendar and memory workers, built on the LangGraph version from Milestone 3.
- **Cheaper models for simple steps; the cost cap, kill switch and full test suite.**
- **Lists and records, and a money-owed ledger** (below).
- **Web search and save; Apple Notes and Instagram imports** (below).
- **Google Drive**, read-only (below).
- **A live back-and-forth voice conversation** through ElevenLabs Agents in the web app, with Talking back in Reflection mode and a "Talk it through" mode (below).
- **A written values model** for help with decisions (below).

### Lists and records

- One `items` table: each item has a type and, when relevant, a link to a person or place node. Types: friends' funny quotes (linked to who said them), gift ideas (linked to who they're for and who suggested them), travel bucket list (linked to places), shipping addresses (on the person; only ever read back to me).
- Money owed is a separate `ledger` table: person, amount, direction (I owe / they owe), what for, date, settled. Totals are computed in SQL by a tool; the model never does the arithmetic. It records debts; it never pays anyone. "How much do I owe my parents?" must match a hand count exactly.
- Items come from "remember..." requests on the Action button, reflections, or the Notes import. Gift ideas ("Jordan wants a record player") are a common quick request; bringing a basic gift list in earlier was considered on Oct 28 and left for later.
- **Passwords and login details are never stored.** They stay in my password manager.

### Imports

- Apple Notes: the Mac worker reads folders I choose via AppleScript; the model sorts each note into a type; I approve the batch before anything is saved.
- Instagram: no official API for a personal account's saved posts, and no scraping. Use Instagram's "Download your information" JSON export (posts, saved, likes, topics) and import it periodically.

### Google Drive

- Search and read documents in my work account's Google Drive, read-only, to answer questions from my notes and docs.
- Two ways to build it, decided then: our own Drive tool on Google's Drive API, or Google's official Drive MCP server if there is one (Model Context Protocol, the standard way to plug ready-made tools into a model; Claude's API and LangGraph both support it, so it's worth learning). An MCP server means widening "it can only call the tools we write" to also allow read-only tools from official MCP servers I choose, each call logged like any other.
- Gmail stays our own read-only tool, not an MCP server (considered Oct 30 and passed on). Google's own Gmail MCP server is a developer preview that also asks for permission to write drafts, and the community ones are someone else's code holding my inbox. The finance skip list also has to run in our code before the model sees anything, and an MCP server hands its results to the model directly. Drive, with lower stakes, is where MCP gets tried.

### "Talk it through" mode

A live voice conversation (ElevenLabs Agents, in the web app) for personal matters: conflicts, falling-outs, breakups. Reflection's Talking back uses the same conversation for anything else I want to think through out loud. It builds on people memory, texts and the live conversation.

- Only I start it. It never raises a past conflict on its own.
- With my okay for that conversation, it pulls in the relevant people memory, text thread and my values model.
- Its job: listen, ask questions, help me understand what happened and the other person's view, help me plan what to say (a draft text I send myself, if I want one).
- **Honest, not just agreeable**: it only hears my side, so it kindly points out where I may have contributed.
- **Remembered, with approval**: at the end it writes a summary (what happened, what I decided); I approve or edit it; it's saved as a dated note on that person in the graph.
- **Kept apart**: these notes are used only in Talk it through and when I ask about that person, never in drafts or suggestions to anyone else.
- **Supports, doesn't replace**: when something is heavy, it can suggest talking with a friend or a counselor too.
- Check provider data-retention settings (ElevenLabs, Anthropic) before real use.
- Evals: 10 written scenarios, some where I'm partly at fault, checking that it says so; the Milestone 5 leak test.

### Values model

First slice, no voice: the values table, a "help me decide" tool that pulls in the relevant values and reasons with them, and the 10-decision eval.

How I make decisions, in my own words, in three layers:

1. **Core values**: non-negotiables (e.g., no tolerance for hypocrisy).
2. **Principles**: guides for an area of life that follow from them (e.g., relationships should be equal; being in one doesn't mean giving up friends or being your own person).
3. **Situational notes**: adjustments and exceptions in specific cases, and why.

- Each entry is dated with an example; old versions are kept.
- Only I write or change entries. The assistant may suggest wording from a conversation; I approve it.
- It doesn't pretend to be me. It reasons with my values out loud ("by your principle that..."), says when two of my values conflict, and kindly points out when something I'm considering doesn't match a value I wrote down.
- Evals: 10 decisions where I record my choice and the deciding value; measure how often it picks the same value and reaches the same choice.

## To learn later

- **JSON Schema**, the format tool inputs are described in. Pydantic writes it with `model_json_schema()` (see Tool design rules).
- **How MCP servers work.** Google Drive is the first try, as planned.
- **The SDK's tool runner compared with my loop**, after Milestone 1b.

## Style for anything the assistant drafts in my voice

No em dashes. Match the tone of my own sent messages.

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
python scripts/google_signin.py  # once, and again when the sign-in expires: see "Reading my real calendar"
python -m unittest               # the tests: no keys needed, and nothing leaves the machine
```

On Replit, [.replit](.replit) holds the setup: the `python-3.12` module (which has pip, so Replit installs `requirements.txt` on its own), a workflow that runs the server in the editor, and an Autoscale deployment that runs `python -m uvicorn main:app --host 0.0.0.0 --port 8000`. Every data request needs the `X-Assistant-Token` header (the Shortcut) or a signed-in web app session; anything else gets a 401. The built web app (`web/dist`) is committed, so Replit needs no Node; rebuild it before committing app changes. The Shortcut also sends a `timezone` form field (an IANA name like `America/New_York`) so "tomorrow at 5" means 5 wherever I am. `POST /ask` takes JSON instead: `text` (the request) and, optionally, `timezone`. `CALENDAR_SOURCE` picks the calendar the agent reads; it isn't a secret, and unset it means `fake`, the made-up calendar.

**Reading my real calendar** (`CALENDAR_SOURCE=google`):

1. In the Google Cloud console, in the "Personal Assistant 101" project: turn on the Google Calendar API, add my work account as a test user, and make an OAuth client of type *Desktop app*.
2. Put its client ID and secret in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
3. On my Mac, run `python scripts/google_signin.py`. The browser opens; sign in with the work account and allow "See, create, change, and delete events on Google calendars you own". The script prints one line, `GOOGLE_REFRESH_TOKEN=...`, once.
4. Paste that line into `.env` and set `CALENDAR_SOURCE=google` there. In Replit Secrets, add `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` and `CALENDAR_SOURCE` with the same values, then republish.
5. The refresh token is a key to my calendar: it never goes in chat, in the repo or in a log. While the Google app is in testing mode it stops working after 7 days; the assistant then answers "Google sign-in has expired", and step 3 gets a new one.

With `CALENDAR_SOURCE=google` the server refuses to start unless all three Google values are set. With `fake` it needs none of them. Demos always use `fake`, so only made-up people appear on screen.

`VOICE_MODE` is the other setting that isn't a secret. Unset, or `task`, the Action button turns what I say into a task, as in Milestone 0. Set to `agent`, what I say goes through the agent loop and the notification shows its answer. `GET /api/actions`, with the token or a signed-in session, returns the action log: every tool call from the last 7 days, newest first.

| File | What it does |
|---|---|
| [main.py](main.py) | The web server: checks the token or web app session on every request, then `POST /voice` turns a recording into a task (or, with `VOICE_MODE=agent`, into an answer from the agent loop) and `POST /ask` answers a typed request with the agent loop |
| [agent.py](agent.py) | The agent loop, version 1: sends Claude the request and the tool list, checks and runs the read tools it asks for, puts a write in the approval queue and stops, sends a failed call back as an error Claude can act on, records each call in the action log, and repeats until a final answer, 5 rounds at most. It also runs a write once I've approved it |
| [action_log.py](action_log.py) | The action log: every tool call with its reason, whether it worked and how long it took. In memory for now, dropping entries older than 7 days |
| [calendar_tool.py](calendar_tool.py) | The `calendar_list_events` tool: what Claude sees (description, argument shape, examples), the code that runs it on the calendar `CALENDAR_SOURCE` names, and the plain words the web app shows for a call |
| [calendar_write_tool.py](calendar_write_tool.py) | The `calendar_add_event` tool: what Claude sees, the code that checks a call and works out the exact start and end, the summary I approve, and the code that adds the event after my tap |
| [fake_calendar.py](fake_calendar.py) | A small made-up calendar with made-up people, placed relative to today, for demos and tests. Events I approve are added to it in memory |
| [google_calendar.py](google_calendar.py) | My real calendar: asks Google's Calendar API for the events between two dates on my primary calendar and returns each one's ID, title, start and end; and adds one event, which only happens after I approve it |
| [google_auth.py](google_auth.py) | Google sign-in: builds the sign-in link, swaps the sign-in code for a refresh token, and turns the refresh token into a short-lived access token (kept in memory for about an hour) |
| [errors.py](errors.py) | `ToolError`: a tool failure whose message says what went wrong and what to try next |
| [webapp.py](webapp.py) | The web app's server side: sign-in, the approval routes (approve is the only place a write runs), `GET /api/actions` (the action log), and serving the built app at `/app` |
| [approvals.py](approvals.py) | The approval queue: the item's shape, and adding, listing, deciding and finishing one. In memory for now |
| [web/](web/) | The React web app (Vite): sign-in, Approvals, Ask and Activity |
| [config.py](config.py) | Reads the keys once (from `.env` locally, Replit Secrets when deployed) and refuses to start if one is missing. Also names the agent's model and reads `CALENDAR_SOURCE`; the three Google values are required only when it is `google` |
| [speech.py](speech.py) | Sends audio to ElevenLabs Scribe and returns the words |
| [task_parser.py](task_parser.py) | Asks Claude Haiku to fill in a fixed task shape (kind, title, date, time, time zone, notes), then code works out the exact moment with the right offset |
| [scripts/try_m0.py](scripts/try_m0.py) | Speaks eleven requests with the Mac's voice, some as if the phone were in California, and checks each answer |
| [scripts/try_agent.py](scripts/try_agent.py) | Sends five typed questions to a running server's `POST /ask` and prints each answer and the tools that were called, then how many tool calls the action log holds |
| [scripts/google_signin.py](scripts/google_signin.py) | The one-time Google sign-in, run on my Mac: opens the browser, catches Google's reply on this machine, and prints the refresh token once. It writes no file |
| [tests/](tests/) | Tests for the loop, the tools, the approval queue and its routes, `POST /ask`, `POST /voice`, the action log, the Google calendar and the sign-in script. They hand the loop a scripted fake model in place of Claude and the Google code a scripted fake Google, so they need no keys and no sign-in |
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

## Open questions

- A name for the assistant.
- When the agent asks a short question back, whether my next Action button press continues the same conversation (so I can just answer) or starts a new one.
- The responsible-AI rules for Reflection conversations: what it should and shouldn't do (advice, decisions, heavy topics, how honest to be, what it remembers). Decide before building them.

## License

Apache 2.0. See [LICENSE](LICENSE).
