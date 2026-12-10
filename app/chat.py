"""Chat assistant. Account facts come only from the signed-in user's own bookings."""
import logging
import re
from datetime import timedelta
import requests
from . import catalog, cities, tickets
from .validators import AppError

log = logging.getLogger("routemate.chat")
POLICY = ("Seats are held for 8 minutes, up to 6 per booking. Payment is at boarding. "
          "You can cancel before departure from My bookings; seats are released immediately. "
          "Men cannot book women-only seats or sit beside a woman from another booking. "
          "Email reminders go out one day and one hour before departure.")
HELP = ("I can help with: bus search (try 'Trichy to Chennai tomorrow'), 'my bookings', "
        "your PNR status (type the PNR), cancellation and routes.")


def describe(b):
    return (f"PNR {b['id']}: {b['source']} to {b['destination']}, {tickets.when(b['departs'])}, "
            f"seats {', '.join(b['seats'])}, Rs.{b['total']}, {b['status']}.")


def own_bookings(store, user):
    return sorted(store.query("bookings", uid=user["id"]), key=lambda b: b["departs"], reverse=True)


def find_cities(store, text):
    names = {c["name"] for c in cities.CITIES} | {r[k] for r in store.query("routes") for k in ("source", "destination")}
    forms = {**cities.ALIASES, **{n.lower(): n for n in names}}
    hits = [(m.start(), forms[f]) for f in forms for m in re.finditer(rf"\b{re.escape(f)}\b", text)]
    return [name for _, name in sorted(hits)]


def search_reply(store, src, dst, text):
    today = catalog.now().date()
    match = re.search(r"\d{4}-\d{2}-\d{2}", text)
    date = match.group() if match else (today + timedelta(days=1 if "tomorrow" in text else 0)).isoformat()
    trips = catalog.search(store, src, dst, date)
    if not trips:
        return f"No buses found from {src} to {dst} on {date}."
    return f"Buses from {src} to {dst} on {date}:\n" + "\n".join(
        f"- {t['bus']['name']}{' (DEMO)' if t['bus'].get('demo') else ''} {t['departs']:%H:%M}, "
        f"Rs.{t['schedule']['fare']}, {t['available']} seats" for t in trips[:5])


def ask_ai(cfg, message, context):
    """Optional Gemini fallback. Returns None when not configured or unavailable."""
    if not cfg.get("GEMINI_API_KEY"):
        return None
    prompt = ("You are RouteMate's bus travel assistant. Answer briefly. Use only the facts below for anything "
              "about RouteMate or bookings; if a fact is missing, say you do not have it. Never claim to have "
              f"booked, cancelled or changed anything.\nFacts:\n{context}\n")
    try:
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{cfg.get('GEMINI_MODEL') or 'gemini-3.8-flash'}:generateContent",
            headers={"x-goog-api-key": cfg["GEMINI_API_KEY"]}, timeout=20,
            json={"systemInstruction": {"parts": [{"text": prompt}]},
                  "contents": [{"role": "user", "parts": [{"text": message}]}]})
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (requests.RequestException, KeyError, IndexError, ValueError):
        log.warning("AI reply failed", exc_info=True)
        return None


def reply(store, cfg, user, message):
    message = str(message or "").strip()[:500]
    if not message:
        return HELP
    low = message.lower()
    pnr = re.search(r"\brm[a-z2-9]{8}\b", low)
    personal = pnr or re.search(r"\b(my|ticket|booking|bookings|pnr|status)\b", low)
    if pnr or re.search(r"\b(my (bookings?|tickets?|trips?|journeys?)|status|pnr)\b", low):
        if not user:
            return "Please log in first to see booking details."
        mine = own_bookings(store, user)
        if pnr:
            b = next((b for b in mine if b["id"] == pnr.group().upper()), None)
            if not b:
                return "I couldn't find that PNR in your account."
            return describe(b) + f"\nBoard at {b['boarding']}. Ticket: /ticket/{b['id']}"
        return "\n".join(describe(b) for b in mine[:5]) if mine else "You have no bookings yet."
    if "cancel" in low:
        return "To cancel, open My bookings, choose the ticket and press 'Cancel booking' before departure."
    found = find_cities(store, low)
    if len(found) >= 2:
        try:
            return search_reply(store, found[0], found[1], low)
        except AppError as e:
            return e.message
    if re.search(r"\broutes?\b", low):
        routes = sorted({f"{r['source']} to {r['destination']}" for r in store.query("routes")})
        return "Available routes:\n" + "\n".join(routes[:15]) if routes else "No routes are available yet."
    context = POLICY
    if user and personal:
        context += "\nThis user's bookings:\n" + "\n".join(describe(b) for b in own_bookings(store, user)[:5])
    answer = ask_ai(cfg, message, context)
    if answer:
        return answer
    if re.search(r"\b(pay|payment|seat|hold|women|ladies|reminder|refund|policy)\b", low):
        return POLICY
    return HELP
