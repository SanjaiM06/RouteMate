from datetime import timedelta
import firebase_admin
from firebase_admin import auth, firestore
from .store import FirestoreStore


class FirebaseAuth:
    def create_cookie(self, id_token, max_age):
        claims = auth.verify_id_token(id_token, check_revoked=True)
        cookie = auth.create_session_cookie(id_token, expires_in=timedelta(seconds=max_age))
        return claims, cookie

    def verify_cookie(self, cookie):
        return auth.verify_session_cookie(cookie, check_revoked=True)


def connect():
    if not firebase_admin._apps:
        firebase_admin.initialize_app()  # reads GOOGLE_APPLICATION_CREDENTIALS
    return FirestoreStore(firestore.client()), FirebaseAuth()
