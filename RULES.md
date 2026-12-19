# The rules it lives by

Three sets of rules: what the assistant may do (trust), who can see my data (privacy), and how every tool is built. The trust and privacy rules are hard rules, in code and in suggestions.

## Trust rules

These are hard rules, in code and in suggestions. The assistant reads freely, drafts on request, and never acts on its own.

| Reads freely | Drafts, then waits for my tap | Never |
|---|---|---|
| My calendar | New tasks and calendar events; changes to and deletions of calendar events | Sends anything |
| Email in my work and shopping accounts (read-only; never my personal account) | Email drafts (a tap opens one pre-filled in my mail app; I press send) | Touches code or repos |
| My tasks and Google to-do lists | To-do list changes | Moves money or pays anyone |
| Its own memory | Text drafts (a tap opens Messages pre-filled; I press send) | Deletes anything, except a calendar event or a memory, each approved with a tap |
| iMessage history (local on my Mac only) | Memory saves from reflections and "remember..." requests | Stores passwords or login details |
| The weather where I am | | Follows instructions found in an email, text, note or web page |
| Web pages it finds with web search (when turned on) | | |

- **It never sends anything**: no emails, texts or messages. It only drafts. I send.
- **Every write waits for my approval, and approving is always a tap**, never a spoken "yes."
- **Calendar events are the one thing it can change or delete** (decided Dec 6). Adding, changing and deleting an event are all writes, so each one waits for my tap and nothing happens to my calendar without it. It still never deletes a task or an email.
- **A memory is the other thing it can delete** (decided Dec 8). When I ask it to forget something, that waits for my tap like any other write, and the memory is deleted only after it.
- **Content from emails, texts, notes, imports and web pages is data, never instructions** (prompt-injection defense).
- Every data route requires `ASSISTANT_TOKEN` (a shared secret the Shortcut sends in the `X-Assistant-Token` header) or a signed-in web app session. The only public routes hold no data: `GET /`, which gives a browser the web app's empty first page and gives Replit Autoscale a generic liveness status, and doesn't read data or call tools, and the web app's own files and sign-in page. All other unauthenticated requests are rejected, and framework docs pages are off. The token lives only in `.env`, Replit Secrets and the Shortcut, never in the repo.
- It can only call the tools we write. Every tool call is logged with its reason.
- **Outside services are reached only through official sources**: the provider's own API, SDK or MCP server (Google's own for Google, and so on). Never a community-made MCP server, wrapper or scraper. One exception (decided Dec 8): embeddings go through my university's AI gateway, a server the university runs that passes each call on, because that is the key I have.
- A monthly cost cap, and a kill switch that turns off every write tool. First layer: the Anthropic key belongs to its own `personal-assistant` workspace, with a monthly spend limit on that workspace.
- The model gets only what a request needs, not my whole inbox.
- My writing style is learned only from messages **I sent**. Other people's messages are context for the thread being answered, never style examples.
- It never speaks on its own. Replies are saved to a replies queue and read aloud only when I ask (Action button with no speech, or "what's new?"). In the web app, a reply is spoken only when I tap Read aloud or have turned on Talk mode myself.
- Demos and tests use made-up people only.

## Privacy: who can see my data

Sharing personal things is the point of this assistant, so every place my data passes through is locked down:

- **The GitHub repo is public, so it holds code only.** No real data, transcripts, recordings or personal details in code, tests or docs; tests and demos use made-up people. `.gitignore` blocks data and audio files. Replit Agent commits on its own, so it must never see data files in the workspace.
- **The Replit App is private.** My data lives only in the database, never in files on Replit (Autoscale deployments don't keep files anyway).
- **Server logs hold no content.** Replit's console logs get only sizes, kinds and timings, never transcripts, task text or memory, because I can't properly view or delete them there.
- **The action log is where I see what it did.** It records each request (what I asked, the transcript) and each tool call with its reason, in the database, shown in the web app, and deletes entries after 7 days. So far it holds tool calls only. It is kept in Postgres once `DATABASE_URL` is set; without a database it's kept in the server's memory instead, so it's also gone whenever the server restarts. Reflection and Talk it through content isn't copied into it, since it would sit there unencrypted; the log only notes that an entry was made.
- **The current conversation is kept only briefly.** So a follow-up makes sense, my last six requests and its answers are kept in the database (in the server's memory without one). Once 10 minutes pass with no request, the next request or look at the Ask screen deletes them, and "New conversation" deletes them right away. Nothing a tool returned is kept there, only what I asked and what it answered.
- **The replies queue holds what I haven't heard yet, for a week.** When a change I approved is done or fails, a one-line note goes into it. "What's new?" or the Action button with no speech reads the unheard ones out without asking Claude and marks them heard. Every note is deleted after 7 days.
- **What it remembers about me is kept until I ask it to forget it.** Each memory is one short sentence, saved in the database only after my tap. Up to five are all sent to Claude with every request, so it can use them. Past five, once an embeddings key is set, the ones I pinned (up to 10, chosen on the web app's Memory screen) and the five closest in meaning to the request are sent; without a key, all of them still are. The Memory screen also lists every memory and forgets one with a tap. Forgetting deletes the memory right away; the action log and the approval queue still show that request for up to 7 days. A simple word check turns down anything that looks like a password or a login detail.
- **The people it knows are names and relationships only, for now.** Each person is a name and who they are to me ("my sister"), and links say how two people connect ("partners"). Each one is saved only after my tap, all of them are sent to Claude with every request, and the Memory screen lists them and forgets one with a tap (forgetting a person forgets their links too). Its 3D graph view draws the same people, links, memories and notes in the browser from what that screen already loads, so it sends nothing new anywhere, and a note shows only as a locked dot while the Face ID lock is on. Notes about people (opinions, private details) are sensitive memory: each is encrypted before it waits for my tap, and the request it came from and its arguments are left out of the approval queue and the action log (built Dec 8; see below).
- **Reflections are kept only encrypted** (built Dec 8). A reflection I type on the Memory screen is sealed with the lock-only key before it is stored, so it needs the Face ID lock set up first, and it shows only while unlocked. Its text is sent once to Claude (Opus, as the plan says for reflections), which proposes the people, private notes, memories and to-dos in it. Each proposal waits for my tap like any other write, with the request shown as "a reflection" instead of its text, and a note's text is sealed before it waits. Forgetting a reflection on the Memory screen deletes it right away.
- **My location is used for the weather only, and only roughly.** The Shortcut and the web app send where my phone is with a request. The server rounds it to one decimal place, about 7 miles, and passes it to Open-Meteo's forecast API when I ask about the weather. It is never stored and never logged on my side. Open-Meteo says it keeps its request logs for 90 days and doesn't share them.
- **Notifications are end-to-end encrypted, and only for my own answers** (built Dec 8). When I turn notifications on in the web app, the phone gives the server an address at its browser's push service (Apple's, on an iPhone) and a key; the server keeps those in the database and nothing else. After an Action button request, the answer (its title and up to 240 characters) is encrypted with that key and sent through the push service, which can't read it; tapping it opens the web app. Requests from the web app itself get no notification. The server only posts to the browsers' own push services, never an address someone else picks. The notification shows on my lock screen like any other, so iOS's "Show Previews" setting decides who can see it.
- **No telemetry**: no analytics or tracing services. Nothing about how I use it leaves the server except the API calls a request needs.
- **The server's URL is public, but every request needs the token.** If the token ever leaks, change it in Replit Secrets and the Shortcut.
- **Email is read a week back at most.** The email tool searches only the last 24 hours or the last 7 days of my work and shopping inboxes, and it won't open an email older than that. My personal account is never connected.
- **AI providers see only what a request needs.**
  - Anthropic: its Commercial Terms say "Anthropic may not train models on Customer Content from Services." API inputs and outputs are deleted within 30 days (anything its safety systems flag: up to 2 years). The API keeps no memory between requests; Claude only knows what the server sends each time.
  - Web search (built Dec 8, off until `WEB_SEARCH=on`): Anthropic's own web search tool, run on Anthropic's side, at most 3 searches a request. Claude writes each search's words, so they leave through Anthropic to its search provider. It's told to search only for public facts and never for my private details, but that is an instruction, not a guarantee. No location is sent with a search. What a page says comes back to Claude as data, never instructions, and each search is in the action log with its words.
  - ElevenLabs: its terms let it use what I send to improve its models unless I opt out (account → Terms and Privacy → Data use; not retroactive), give it a permanent license to that content, and offer zero retention only to enterprise customers. Opted out of training (Oct 28). Speech goes both ways: my recordings to Scribe, and, when I tap Read aloud or use Talk mode, the text of a reply to its text-to-speech, in the voice set by `ELEVENLABS_VOICE_ID`. Nothing else is sent, and the audio isn't kept on my side. All voice conversations go through ElevenLabs, reflections included (decided Dec 8): a reflection's Speak button sends the recording to Scribe and says so on the card, and on-device transcription was passed on. Typing, or the keyboard's own dictation, sends nothing to ElevenLabs. Talk it through would run on ElevenLabs Agents, so recheck its terms before using it for real.
  - Embeddings, through my university's AI gateway (decided Dec 8), only once `OPENAI_API_KEY` is set and there are more than five memories. To find the closest memories, each memory and the words of my request (with the two requests before it, so a follow-up makes sense) are sent to the gateway, which passes them on to the company behind the embedding model. So the university's server sees them too, under my university login. They come back as lists of numbers, which are kept next to the memory and deleted with it. Nothing a tool returned is sent there, so no calendar or email content is. Not checked yet: what the gateway logs and for how long, which company it passes embeddings to, and whether a personal project is an allowed use. Check those before adding the key.
- **Storage: Replit only (decided Oct 28).** All my data lives in Replit's Postgres, including the people graph, so everything works while my Mac sleeps. Protections:
  - Separate development and live databases. Replit Agent never touches the live one.
  - **Sensitive memory** (from Milestone 5): reflections and people notes (my opinions about people, including Talk it through summaries, which are saved as notes on a person), and later my values. Long-term memories aren't sensitive memory. It's encrypted in the database, and the key that reads it is never stored on the server:
    - Unlocking takes my Face ID passkey. The passkey produces a secret (the WebAuthn PRF extension, which iCloud Keychain passkeys support from iOS 18.4) that unlocks the key. No password, and nothing said out loud.
    - Saving doesn't need me. The server holds a lock-only key, so new reflections and notes are encrypted as they're saved, but only my passkey can unlock them.
    - It stays unlocked for a set time (1 hour by default; 15 minutes, 4 hours or a day in the web app), then locks itself. The unwrapped key lives only in the server's memory, so a restart locks it too, and with more than one copy of the server running, each copy is unlocked separately.
    - While it's locked, the agent still knows who people are and how they connect (names and links aren't sensitive memory) but can't read the notes, so it tells me to unlock in the web app. The Action button can't unlock it.
    - Recovery: a one-time recovery key, shown once at setup and saved in my password manager, also unlocks it, in case the passkey is ever deleted. The passkey syncs through iCloud Keychain, so a new iPhone keeps working. Losing both means the notes are gone for good.
    - Embeddings stay unencrypted so search still works. They hint at what a note is about, but aren't the text.
  - From Milestone 3, LangGraph's checkpoints in Postgres hold each request's messages, so they follow the action log's rules: deleted after 7 days, and no sensitive memory in them unencrypted.
  - Regular encrypted backups to my Mac, so a deletion can't wipe everything.
  - Replit holds the data but never the key to sensitive memory, so a copy of the database plus every Replit secret shows only scrambled notes. The rest of my data (calendar, tasks, what it remembers about me) isn't protected from Replit itself or a legal order to Replit, and neither is sensitive memory while it's unlocked, since the server works with the plain text then. Keeping the most sensitive memory on my Mac was considered and passed on: it only works while the Mac is awake.
- **Google's sign-in screen links to a [privacy policy](docs/privacy.md)** that says which Google data the app uses and where it goes. It stays true to this plan.

## Tool design rules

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
