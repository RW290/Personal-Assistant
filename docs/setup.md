# Set up your own copy

This guide takes you from forking the repo to your first spoken request. Your copy is entirely yours: your own keys, your own Google project, your own database. Nothing passes through mine.

It takes about an hour. You need a Mac or Linux machine with Python 3.12 or later, an iPhone with an Action button (or any iPhone, using a home-screen shortcut), and accounts with Anthropic and ElevenLabs.

## 1. Get the code running with made-up data

```bash
git clone https://github.com/<you>/Personal-Assistant.git
cd Personal-Assistant
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m unittest                  # no keys needed; everything is made up
```

Then try the demo server, which uses a made-up calendar, inbox and to-do lists and never touches a real account:

```bash
cp .env.example .env                # fill in ANTHROPIC_KEY and ASSISTANT_TOKEN first (step 2)
python scripts/demo_server.py       # http://localhost:8000/app/
```

## 2. Keys

Copy `.env.example` to `.env`. Every variable has a one-line note there. The ones you need first:

| Variable | Where it comes from |
|---|---|
| `ANTHROPIC_KEY` | [console.anthropic.com](https://console.anthropic.com). Give the key its own workspace with a monthly spend limit. |
| `ELEVENLABS_API_KEY` | [elevenlabs.io](https://elevenlabs.io), for speech to text. Opt out of training under Terms and Privacy. |
| `ELEVENLABS_VOICE_ID` | Optional. The ID of any voice in your ElevenLabs library (pick one, or make your own with Voice Design). Read aloud and Talk mode speak in it. |
| `ASSISTANT_TOKEN` | Make one: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. Your Shortcut sends it with every request. |

`.env` is in `.gitignore`. Never commit it.

## 3. Your own Google project

The assistant reads your calendar, two inboxes (read-only) and your to-do lists through Google's own APIs, under a Google Cloud project that you own.

1. In the [Google Cloud console](https://console.cloud.google.com), create a project.
2. Under APIs & Services > Library, enable the **Google Calendar API**, the **Gmail API** and the **Google Tasks API**.
3. Under Google Auth Platform:
   - **Branding:** an app name, your email, and links to your own homepage and privacy policy. You can publish `docs/` with GitHub Pages and edit `docs/privacy.md` and `docs/index.md` to be about you.
   - **Audience:** External, Testing, and add your own Google accounts as test users.
   - **Data Access:** add `.../auth/calendar.events.owned`, `.../auth/gmail.readonly` and `.../auth/tasks`.
   - **Clients:** create an OAuth client of type **Desktop app**. Copy its ID and secret into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. The secret is shown only once.
4. Sign in once on your machine. Each command opens a browser and prints a refresh token once:

   ```bash
   python scripts/google_signin.py                      # "work": calendar, Gmail read-only, Tasks
   python scripts/google_signin.py --account shopping   # optional second inbox, Gmail read-only
   ```

   Put them in `GOOGLE_REFRESH_TOKEN` and `GOOGLE_SHOPPING_REFRESH_TOKEN`. While the project is in Testing, the tokens stop working after 7 days, so run the sign-in again then.

Never connect an account you don't want it to read. Mine reads a work and a shopping inbox, and never my personal one.

## 4. Run it

```bash
uvicorn backend.main:app --reload   # http://localhost:8000, web app at /app/
```

Sign in to the web app with your `ASSISTANT_TOKEN`. Without `DATABASE_URL`, the approval queue, the action log and memory are kept in memory and lost on a restart. That's fine for trying it out.

## 5. Host it (Replit)

1. Import your fork into [Replit](https://replit.com) as a Python app. `replit.md` describes the run command and the rules for Replit's own agent.
2. Add every key from `.env` to **Secrets**. The published app keeps its own copy of the secrets, so add them there too.
3. Create a database under Tools > Database. Replit sets `DATABASE_URL`, and the server creates its tables when it starts.
4. Publish with Autoscale. The server refuses to start if a required key is missing.

## 6. The iPhone Shortcut

Make a Shortcut and put it on the Action button (Settings > Action Button > Shortcut):

1. **Record Audio** (start right away, stop on tap).
2. **Get Current Location** (optional, for the weather; the server rounds it to about 7 miles).
3. **Get Contents of URL**: `POST https://<your-app>/voice`, Request Body **Form**, with:
   - `file`: the recording;
   - `timezone`: your time zone, like `America/Los_Angeles`;
   - `latitude` and `longitude`: from the location (optional);
   - header `X-Assistant-Token`: your token.
4. **Get Dictionary Value** `pushed`. **If** it isn't `true`: **Get Dictionary Value** `title` and `message`, then **Show Notification** with them. When it is `true`, the server has already sent the answer to the web app as a notification, so the Shortcut shows nothing: tapping the web app's notification opens the app itself, where a tap on a Shortcuts alert can only open Shortcuts.

Spoken requests go through the agent (`AGENT_RUNTIME`, LangGraph by default). Add the web app to your home screen from Safari (Share > Add to Home Screen) to approve changes with a tap.

## 7. Notifications from the web app

1. Run `python scripts/make_push_keys.py` once and put the two lines it prints, `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY`, in `.env` and in Replit Secrets (the published app too). Optionally set `VAPID_SUBJECT` to a `mailto:` address of yours.
2. Open the web app **from the home screen icon** (notifications need iOS 16.4 or later and only work there, not in a Safari tab), open the menu and tap **Turn on notifications**, then Allow. A "Notifications are on" notification confirms it.
3. Change step 4 of the Shortcut as above, so it only shows its own alert when `pushed` isn't `true`.

## 8. Web search (optional)

1. In the Anthropic Console, an admin turns web search on for the organization. Until it is on, Anthropic refuses requests that offer the tool.
2. Set `WEB_SEARCH=on` in `.env` and in Replit Secrets (the published app too), and restart.
3. Ask something only the web knows, like "when does the library open today?". The Activity screen shows each search as "Searched the web for ...". Each search costs a little on top of the tokens.

## 9. Save from the web (optional)

1. In the Anthropic Console, an admin turns web fetch on for the organization, as for web search.
2. Set `WEB_FETCH=on` in `.env` and in Replit Secrets (the published app too), and restart.
3. Make a second Shortcut that shows in the Share Sheet and accepts URLs. Its one step is **Get Contents of URL**: `POST https://<your-app>/ask`, Request Body **JSON**, with `text` set to `Save this page: ` followed by the Shortcut Input, `timezone` set to your time zone, and header `X-Assistant-Token`: your token. Then **Show Notification** with the `message` it returns.
4. In Safari, tap Share and pick the Shortcut, or type "save this page" with a link on the Ask screen. The proposal waits on Approvals. "What pages did I save?" lists them.

## 10. Google Drive, read-only (optional)

1. In the Google Cloud console, enable the **Google Drive API**, and under Google Auth Platform > Data Access add the `drive.readonly` scope.
2. Run `python scripts/google_signin.py --with-drive`, sign in with the work account and tick every box. Put the new refresh token in `.env` and Replit Secrets as `GOOGLE_REFRESH_TOKEN` (the published app too); it replaces the old one and keeps Calendar, Gmail and Tasks.
3. Set `GOOGLE_DRIVE=on` in both places and restart. Ask "what do my notes say about the Q3 plan?". Activity shows each search's words.

## 11. Imports (optional)

- **Apple Notes**, on your Mac: `python scripts/import_notes.py "Folder name" --server https://<your-app>`. macOS asks once to let Terminal control Notes. It reads only the folders you name, 50 notes at a time, and each thing found waits in Approvals.
- **Instagram saved posts**: in Instagram, request "Download your information" in **JSON** format, unzip it, then run `python scripts/import_instagram.py path/to/your_instagram_activity/saved/saved_posts.json --server https://<your-app>`. Each saved post waits in Approvals as a saved page.
- **Promises in your texts**, on your Mac: give Terminal Full Disk Access (System Settings > Privacy & Security), then run `python scripts/read_imessages.py --server https://<your-app>` (`--dry-run` only counts). It reads the texts you sent in the last 7 days, read-only, and each promise it finds waits in Approvals as a to-do.

## 12. Talk it through (optional)

A live spoken conversation for personal things, run on ElevenLabs Agents with this server as its brain. Read ElevenLabs' current terms for Agents first, since the whole conversation passes through it.

1. Make a long random secret (`python -c "import secrets; print(secrets.token_urlsafe(32))"`) and put it in `.env` and Replit Secrets as `TALK_LLM_TOKEN`. It only opens the Talk it through route, so it's never the main token.
2. In ElevenLabs, create an agent, pick your voice, and under LLM choose **Custom LLM**. Server URL: `https://<your-app>/v1`; model ID: anything (it's ignored). Add a secret named `OPENAI_API_KEY` holding the same `TALK_LLM_TOKEN`; ElevenLabs sends it as a Bearer token. The agent's own system prompt is ignored: the server always uses its own.
3. To bring in a person or your values, start the conversation with extra body `{"person_id": "<id from the Memory screen>", "share_values": true}`. Their notes and your values are read only while the Face ID lock is open.
4. Afterwards, `POST /api/talk/summary` with `{"person_id": ..., "transcript": [{"role": "user", "text": ...}, ...]}` proposes a two-to-four sentence summary as a sealed note on that person, waiting in Approvals.

## 13. Google's MCP servers (optional)

From February 1, 2027 Google requires AI agents to reach Workspace data through its own MCP servers instead of the REST APIs. `GOOGLE_MCP=on` moves Calendar, Tasks, Gmail and Drive onto them. Your tools, their descriptions and the approval queue stay the same: only the calls behind them change. Deleting a calendar event still uses the REST API for now, because Google's MCP server asks for its own confirmation form before a delete, which this client can't show yet.

1. In the Google Cloud console, enable the **Calendar MCP API**, **Tasks MCP API**, **Gmail MCP API** and, if you use Drive, **Drive MCP API** (`calendarmcp.googleapis.com`, `tasksmcp.googleapis.com`, `gmailmcp.googleapis.com`, `drivemcp.googleapis.com`), next to the APIs already on.
2. Under Google Auth Platform > Data Access, add `.../auth/calendar.events`. The Calendar MCP server doesn't accept the narrower `calendar.events.owned`.
3. Under Clients, create a new **Desktop app** OAuth client and tick **Use this client for an AI-powered agent**. An existing client can't be switched, and the MCP servers refuse clients without it. Put its id and secret in `.env` and Replit Secrets as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
4. Sign in again with that client: `python scripts/google_signin.py --mcp` (add `--with-drive` for Drive), then `python scripts/google_signin.py --mcp --account shopping`. Save both refresh tokens as before.
5. Set `GOOGLE_MCP=on` in both places and restart. Ask "what's on Friday?", "what's on my to-do list?" and "any email from the made-up shop this week?". `GOOGLE_MCP=off` goes back to the REST APIs, with a sign-in from the old client.

Google doesn't say whether its MCP servers serve personal Gmail accounts, so try it before relying on it.

## What assumes it's me

Nothing in the code holds my real details, but a few defaults are mine. Change them for yourself:

| What | Where it's set |
|---|---|
| The default time zone when a request sends none (`America/New_York`) | `DEFAULT_TIMEZONE` in `backend/services/task_parser.py`, also used by `/voice` and `/ask` |
| The two inboxes are called "work" and "shopping" | `ACCOUNTS` in `backend/services/google_auth.py`, and the `account` values in `backend/tools/gmail_tool.py` |
| The homepage and privacy policy Google's sign-in screen links to | `docs/index.md` and `docs/privacy.md` |
| The made-up examples in test scripts (a trip to Durham, for example) | `scripts/try_m0.py`, `scripts/try_agent.py` |
| How the assistant is allowed to act, and what it may read | `RULES.md`. The trust and privacy rules there are the point of the project: keep them. |
