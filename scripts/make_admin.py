"""Usage: python scripts/make_admin.py you@example.com  (register that account in the app first)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
from firebase_admin import auth
from app.firebase import connect

load_dotenv()
if len(sys.argv) != 2:
    sys.exit(__doc__)
store, _ = connect()
uid = auth.get_user_by_email(sys.argv[1]).uid
if not store.get("users", uid):
    sys.exit("Log in to the app once with this email, then run this again.")
store.update("users", uid, {"role": "admin"})
print("Admin role granted. Log out and log in again.")
