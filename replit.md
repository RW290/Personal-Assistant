# Running on Replit

This is the existing Python 3.12 / FastAPI backend for an iPhone Shortcut, plus the small React web app it serves at `/app` (built into `web/dist`, which is committed, so no Node is needed). Keep its structure and stack; see README.md for the plan and trust rules, and CLAUDE.md for how changes are made.

## Required configuration

- `ANTHROPIC_API_KEY`: Anthropic API access for task extraction.
- `ELEVENLABS_API_KEY`: ElevenLabs speech-to-text access.
- `ASSISTANT_TOKEN`: a strong shared secret, also entered in the Shortcut's `X-Assistant-Token` header.

Optional, and not a secret: `CALENDAR_SOURCE` picks the calendar the agent reads. Unset, it is `fake`, a small made-up calendar; no other value is supported yet.

Use Replit Secrets or a supported integration to supply credentials. Never put their values in code, logs, or documentation. The server intentionally refuses to start if any required value is missing.

## Run

The `Assistant API` workflow runs:

```sh
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Dependencies are listed in `requirements.txt`. The existing `scripts/post-merge.sh` restores them after task merges.

`GET /` is intentionally public and returns only `{"status":"ok"}` for Replit Autoscale's health check. It does not read data or call tools. The web app's own files under `/app` and `POST /api/login` are public too and hold no data. All other routes and methods require a valid assistant token or a signed-in web app session and receive HTTP 401 without one; framework documentation routes are disabled. A browser preview is not a functional test of this API.

Send a multipart `POST /voice` with an audio `file`, an optional IANA `timezone` (defaults to `America/New_York`), and the `X-Assistant-Token` header. A successful response contains `transcript` and `task`. End-to-end verification requires working credentials for both external services and an audio sample.

Send a JSON `POST /ask` with `text`, an optional IANA `timezone`, and the `X-Assistant-Token` header to run the agent loop on a typed request. A successful response contains `message` (the answer) and `tool_calls`. With the server running, `python scripts/try_agent.py` sends five such questions; it needs a working Anthropic credential but no audio.

`python -m unittest` runs the tests. They need no credentials and call no outside service: they replace the three required values with random ones for the test run and use a scripted fake model.

`scripts/try_m0.py` uses macOS speech tools and is not a Linux/Replit test runner. Publishing is a separate step; this workflow runs the development server only.
