"""TEST ONLY: in-memory stand-ins for Firestore and Firebase Auth. Never imported by the app."""
import copy
import threading
import uuid


class MemoryStore:
    def __init__(self):
        self.data, self.lock = {}, threading.RLock()

    def new_id(self, col):
        return uuid.uuid4().hex[:12]

    def get(self, col, key):
        doc = self.data.get(col, {}).get(key)
        return None if doc is None else {**copy.deepcopy(doc), "id": key}

    def set(self, col, key, data):
        self.data.setdefault(col, {})[key] = copy.deepcopy(data)

    def update(self, col, key, data):
        self.data[col][key].update(copy.deepcopy(data))

    def delete(self, col, key):
        self.data.get(col, {}).pop(key, None)

    def query(self, col, **eq):
        return [self.get(col, k) for k, d in list(self.data.get(col, {}).items())
                if all(d.get(f) == v for f, v in eq.items())]

    def run(self, fn):
        with self.lock:
            return fn(self)


class FakeAuth:
    def create_cookie(self, token, max_age):
        if not token.startswith("test:"):
            raise ValueError("bad token")
        uid = token[5:]
        return {"uid": uid, "email": f"{uid}@example.com"}, token

    def verify_cookie(self, cookie):
        return self.create_cookie(cookie, 0)[0]


CONFIG = {k: "" for k in ["FIREBASE_API_KEY", "FIREBASE_AUTH_DOMAIN", "FIREBASE_PROJECT_ID", "FIREBASE_APP_ID",
                          "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM",
                          "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER",
                          "GEMINI_API_KEY", "GEMINI_MODEL"]}
CONFIG.update(SECRET_KEY="test-secret-key-123456", BASE_URL="http://127.0.0.1:5000", TESTING=True)
