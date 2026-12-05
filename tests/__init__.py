"""Tests that run without any real key and never reach an outside service.

Run them from the repo's top folder:  python -m unittest

config.py refuses to start unless its three keys are set, so before any test imports it
they are set here to random values, made fresh on every run. Nothing real is used: a real
key in the environment (Replit Secrets, a local .env) is replaced for this test run only,
so a test can't call a paid API by accident. Only this Python process is affected.
"""
import os
import secrets

for name in ("ASSISTANT_TOKEN", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
    os.environ[name] = secrets.token_urlsafe(32)
os.environ["CALENDAR_SOURCE"] = "fake"
