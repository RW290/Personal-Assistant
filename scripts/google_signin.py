"""One-time Google sign-in, run on my Mac. Prints a refresh token once; saves nothing.

python scripts/google_signin.py                     the work account: calendar, and Gmail read-only
python scripts/google_signin.py --account shopping  the shopping account: Gmail read-only
python scripts/google_signin.py --mcp               for Google's MCP servers (GOOGLE_MCP=on), with the AI-agent client
"""
import argparse
import http.server
import os
import secrets
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.services import google_auth

WAIT_SECONDS = 300


class CatchTheReply(http.server.BaseHTTPRequestHandler):
    reply = {}

    def do_GET(self):
        query = parse_qs(urlparse(self.path).query)
        if "code" in query or "error" in query:
            CatchTheReply.reply = {name: values[0] for name, values in query.items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Done. You can close this tab and go back to the terminal.")

    def log_message(self, *args):
        pass  # the default prints the request line, which holds the sign-in code


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Sign in to one Google account and print its refresh token once.")
    parser.add_argument("--account", choices=sorted(google_auth.ACCOUNTS), default="work")
    parser.add_argument("--with-drive", action="store_true", help="also ask to read Google Drive (work account only)")
    parser.add_argument("--mcp", action="store_true", help="sign in for Google's MCP servers (GOOGLE_MCP=on)")
    args = parser.parse_args(argv)
    account = args.account
    scopes = google_auth.scopes(account, with_drive=args.with_drive, for_mcp=args.mcp)
    if args.with_drive and account != "work":
        sys.exit("Drive is read from the work account only.")
    env_name = google_auth.ACCOUNTS[account]["env_name"]

    load_dotenv()
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "")
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "")
    if not (client_id and client_secret):
        sys.exit("Put GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env first (from the Desktop app client).")

    server = http.server.HTTPServer(("127.0.0.1", 0), CatchTheReply)
    server.timeout = 1
    redirect_uri = f"http://127.0.0.1:{server.server_port}"
    state = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(64)
    url = google_auth.signin_url(client_id, redirect_uri, state, verifier, scopes)

    asks_for = {
        "work": ("see and change your calendar events" if args.mcp else "see and change events on calendars you own")
        + ", read your email and keep your to-do lists",
        "shopping": "read your email",
    }[account]
    if args.mcp:
        print("Google's MCP servers only accept an OAuth client with \"Use this client for an AI-powered agent\" "
              "ticked, so GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be that client's.")
    print(f"Opening the browser. Sign in with the {account} account and allow it to {asks_for}. Tick every box.")
    print(f"If the browser doesn't open, open this link yourself:\n{url}\n")
    webbrowser.open(url)

    give_up_at = time.monotonic() + WAIT_SECONDS
    while not CatchTheReply.reply and time.monotonic() < give_up_at:
        server.handle_request()
    server.server_close()

    reply = CatchTheReply.reply
    if not reply:
        sys.exit("No sign-in arrived within 5 minutes. Run the script again.")
    if reply.get("state") != state:
        sys.exit("The reply didn't belong to this sign-in. Run the script again.")
    if "error" in reply:
        sys.exit(f"Google didn't sign you in: {reply['error']}")

    try:
        tokens = google_auth.exchange_code(client_id, client_secret, reply["code"], redirect_uri, verifier)
    except httpx.HTTPError as error:
        sys.exit(f"Couldn't reach Google to finish signing in: {type(error).__name__}")
    if not tokens.get("refresh_token"):
        sys.exit(f"Google gave no refresh token ({tokens.get('error', 'no reason given')}). Run the script again.")

    granted = set(tokens.get("scope", " ".join(scopes)).split())
    missing = [scope.rsplit("/", 1)[-1] for scope in scopes if scope not in granted]
    if missing:
        sys.exit(f"Google signed you in without {', '.join(missing)}: a box was left unticked. Run the script again.")

    print("Signed in. This is the refresh token. It is shown once and saved nowhere:\n")
    print(f"{env_name}={tokens['refresh_token']}\n")
    print("Paste that line into .env, and the value into Replit Secrets under the same name.")
    print("Then restart the server.")
    print("Treat it like a password: never put it in chat or in the repo, and clear this terminal after.")
    print("While the Google app is in testing mode it stops working after 7 days. Then run this script again.")


if __name__ == "__main__":
    main()
