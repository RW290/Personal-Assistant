"""Makes the key pair for notifications, once. Prints it; saves nothing.

python scripts/make_push_keys.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.services.web_push import new_keys

public, private = new_keys()
print("Add these to .env and to Replit Secrets (the published app too). Keep the private one secret.\n")
print(f"VAPID_PUBLIC_KEY={public}")
print(f"VAPID_PRIVATE_KEY={private}")
