# Running on Replit

This is the existing Python 3.12 / FastAPI backend for an iPhone Shortcut, plus the small React web app it serves at `/app` (built into `frontend/dist`, which is committed, so no Node is needed). The server's code is in `backend/`: `core/` holds the agent loop, the approval queue, the action log and the settings, `tools/` holds what the model can call, and `services/` holds the code that talks to Google, ElevenLabs and Claude. The web app is in `frontend/`, the tests in `tests/` and one-off scripts in `scripts/`. Keep this structure and stack; see RULES.md for the trust and privacy rules, and CLAUDE.md for how changes are made.

## Required configuration

- `ANTHROPIC_KEY` (the one used when both are set) or `ANTHROPIC_API_KEY`: Anthropic API access for the agent loop and task extraction.
- `ELEVENLABS_API_KEY`: ElevenLabs speech-to-text access.
- `ASSISTANT_TOKEN`: a strong shared secret, also entered in the Shortcut's `X-Assistant-Token` header.

Optional: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REFRESH_TOKEN`, which connect the owner's real Google calendar and work inbox, and `GOOGLE_SHOPPING_REFRESH_TOKEN`, which connects the shopping inbox (email is read-only). Without them the server still starts, and a calendar or email question is answered with "isn't connected". For design work or a demo, run `python scripts/demo_server.py` instead of the usual server: it uses a made-up calendar and a made-up inbox and never touches the real ones.

Optional: `DATABASE_URL`, which Replit's Database tool sets on its own. With it, the approval queue and the action log are kept in Postgres, in two tables (`approvals`, `actions`) that the server creates when it starts; without it they are kept in memory. The workspace's `DATABASE_URL` is the development database. The production database holds the owner's real data: never read, query, change or copy it. Never set `TEST_DATABASE_URL` to either one: the tests that use it delete those tables.

Use Replit Secrets or a supported integration to supply credentials. Never put their values in code, logs, or documentation. The server intentionally refuses to start if any required value is missing.

## Run

The `Assistant API` workflow runs:

```sh
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Dependencies are listed in `requirements.txt`. The existing `scripts/post-merge.sh` restores them after task merges.

`GET /` is intentionally public: it serves the web app's static shell (`frontend/dist/index.html`) to browsers and returns `{"status":"ok"}` to non-HTML health checks (such as Replit Autoscale). It does not read data or call tools. The web app's own files under `/app` and `POST /api/login` are public too and hold no data. All other routes and methods require a valid assistant token or a signed-in web app session and receive HTTP 401 without one; framework documentation routes are disabled.

Send a multipart `POST /voice` with an audio `file`, an optional IANA `timezone` (defaults to `America/New_York`), and the `X-Assistant-Token` header. A successful response contains `transcript` and `task`. End-to-end verification requires working credentials for both external services and an audio sample.

Send a JSON `POST /ask` with `text`, an optional IANA `timezone`, and the `X-Assistant-Token` header to run the agent loop on a typed request. A successful response contains `message` (the answer) and `tool_calls`. With the server running, `python scripts/try_agent.py` sends five such questions; it needs a working Anthropic credential but no audio.

`python -m unittest` runs the tests. They need no credentials and call no outside service: they replace the three required values with random ones for the test run, and use a scripted fake model and a made-up calendar (`tests/fake_calendar.py`).

`scripts/try_m0.py` uses macOS speech tools and is not a Linux/Replit test runner. Publishing is a separate step; this workflow runs the development server only.

## Restyling the web app

The web app's source is `frontend/src` (React, built by Vite), and its look is `frontend/src/styles.css`. Design work is welcome there. Keep these as they are:

- The calls in `frontend/src/api.js` and the server routes they use. The server is the source of truth for what is waiting.
- Each approval's `summary`, shown word for word. Code writes it from the exact arguments, so what is approved is exactly what runs.
- Plain words on every screen, written for someone who has never seen the code: no tool names, no raw arguments, no JSON. An approval card shows three things: what I asked (`request`), what is proposed (`summary`) and what it affects (`service`). The Activity screen shows `what`, `service` and `problem` the same way.
- Approve and Reject as buttons a person taps. Nothing approves on its own, on a timer or in bulk.
- `frontend/public/sw.js` caching only the app's own files under `/app/`, never `/api` or `/ask`, so no personal data is stored on the phone.
- Dependencies: React and Vite only. Ask before adding a UI kit or any other package.

After a change, run `npm run build` in `frontend/` and commit `frontend/dist` with it, because the server serves the built files. Never add real names, events or other personal data to the code or to screenshots: the repository is public.
