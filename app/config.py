import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def load_config():
    # a relative key path works no matter which folder the app is started from
    key = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")
    if key and not os.path.isabs(key):
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(Path(__file__).resolve().parent.parent / key)
    env = os.getenv("FLASK_ENV", "production")
    secret = os.getenv("SECRET_KEY", "")
    if len(secret) < 16 or secret.startswith("change-me"):
        raise RuntimeError("Set SECRET_KEY in .env (at least 16 random characters).")
    keys = ["BASE_URL", "FIREBASE_API_KEY", "FIREBASE_AUTH_DOMAIN", "FIREBASE_PROJECT_ID",
            "FIREBASE_APP_ID", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD",
            "MAIL_FROM", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER",
            "GEMINI_API_KEY", "GEMINI_MODEL"]
    cfg = {k: os.getenv(k, "") for k in keys}
    cfg.update(SECRET_KEY=secret, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
               SESSION_COOKIE_SECURE=env != "development", MAX_CONTENT_LENGTH=64 * 1024)
    return cfg
