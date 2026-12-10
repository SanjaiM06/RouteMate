# RouteMate
Bus ticket booking app: Flask, Firebase Authentication, Cloud Firestore, vanilla JS.

## Setup (Windows)
1. `python -m venv venv` then `venv\Scripts\activate` (Linux/Mac: `source venv/bin/activate`)
2. `pip install -r requirements.txt`
3. Firebase console (console.firebase.google.com):
   - Create a project. Authentication > Sign-in method > enable Email/Password.
   - Firestore Database > Create database. Rules tab: paste `firestore.rules`, Publish.
   - Project settings > Service accounts > Generate new private key. Save as `secrets/firebase-service-account.json`.
   - Project settings > Your apps > Web app. Copy apiKey, authDomain, projectId, appId.
4. Open `.env` (copy `.env.example` if missing) and fill `FIREBASE_API_KEY`. Secret key: `python -c "import secrets;print(secrets.token_hex(32))"`
5. `python run.py`, open http://127.0.0.1:5000
6. Register your account, then `python scripts/make_admin.py you@example.com`, log out and in.
7. As admin add: bus, then route, then schedule. Now customers can search.

## Optional
- Chatbot AI answers: set GEMINI_API_KEY (the chatbot answers searches and booking questions without it).
- Email: set SMTP_* (Gmail needs an App Password).
- Voice call: set TWILIO_* (trial accounts can call only verified numbers).
- Reminders (24h and 1h before), arrival call (30 min before) and thank-you run inside `python run.py`,
  so the app must stay running. Arrival time is the scheduled time, not GPS. Failed sends are tried 3 times.
  On a host with a WSGI server, run `flask --app run send-reminders` every 2 minutes from cron instead.

## Demo data
Admin dashboard > Add demo data. It is marked DEMO and excluded from real totals. Remove it from the same page.

## Tests
`python -m pytest -q` uses in-memory stand-ins, not real Firebase.
UI preview without Firebase (nothing saved): `python tests/preview_server.py`, open
http://127.0.0.1:5050/preview/customer or /preview/admin

## Rules built in
Seat hold 8 minutes, max 6 seats. Men cannot book women-only seats or sit beside a woman from another booking.
Payment is "pay at boarding"; there is no payment gateway.

## Production
Set FLASK_ENV=production, BASE_URL to your HTTPS address, and run behind a WSGI server (gunicorn / waitress).
Add rate limiting at the host or proxy; the app has none of its own.
