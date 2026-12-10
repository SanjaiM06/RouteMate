"""Thin Firestore layer. Services only use these methods, so tests can swap the backend."""


class FirestoreStore:
    def __init__(self, client):
        self.db = client

    def _ref(self, col, key):
        return self.db.collection(col).document(key)

    def new_id(self, col):
        return self.db.collection(col).document().id

    def get(self, col, key):
        snap = self._ref(col, key).get()
        return {**snap.to_dict(), "id": snap.id} if snap.exists else None

    def set(self, col, key, data):
        self._ref(col, key).set(data)

    def update(self, col, key, data):
        self._ref(col, key).update(data)

    def delete(self, col, key):
        self._ref(col, key).delete()

    def query(self, col, **equals):
        from google.cloud.firestore_v1.base_query import FieldFilter
        q = self.db.collection(col)
        for field, value in equals.items():
            q = q.where(filter=FieldFilter(field, "==", value))
        return [{**s.to_dict(), "id": s.id} for s in q.stream()]

    def run(self, fn):
        """Run fn(tx) atomically. All tx.get calls must come before any tx write."""
        from firebase_admin import firestore
        store = self

        class Tx:
            def __init__(self, t):
                self.t = t

            def get(self, col, key):
                snap = store._ref(col, key).get(transaction=self.t)
                return {**snap.to_dict(), "id": snap.id} if snap.exists else None

            def set(self, col, key, data):
                self.t.set(store._ref(col, key), data)

            def update(self, col, key, data):
                self.t.update(store._ref(col, key), data)

        @firestore.transactional
        def wrapped(t):
            return fn(Tx(t))

        return wrapped(self.db.transaction())
