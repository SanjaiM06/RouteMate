"""Journey notifications. All state lives on the booking, so restarts and several workers are safe."""
import logging
import threading
from datetime import datetime, timedelta
from . import notify, tickets
from .catalog import now

log = logging.getLogger("routemate.reminders")
MAX_ATTEMPTS = 3
STALE = timedelta(minutes=10)
CALL_TEXT = "Hello! Your destination is approaching. Please get ready to get down."


def due(b, current):
    """Notification kinds that should go out now for this booking."""
    dep, arr = datetime.fromisoformat(b["departs"]), datetime.fromisoformat(b["arrives"])
    until_dep, until_arr = dep - current, arr - current
    kinds = []
    if timedelta(hours=1) < until_dep <= timedelta(hours=24):
        kinds.append("day_before")
    if timedelta(0) < until_dep <= timedelta(hours=1):
        kinds.append("hour_before")
    if b.get("voice_opt_in") and timedelta(0) < until_arr <= timedelta(minutes=30):
        kinds.append("arrival_call")
    if timedelta(0) <= -until_arr <= timedelta(days=2):
        kinds.append("thank_you")
    return kinds


def claim(store, booking_id, kind, current):
    def txn(tx):
        b = tx.get("bookings", booking_id)
        if not b or b["status"] == "cancelled":
            return False
        log_ = dict(b.get("notices", {}))
        entry = log_.get(kind, {})
        status = entry.get("status")
        fresh = status == "sending" and current - datetime.fromisoformat(entry["at"]) < STALE
        if status == "sent" or fresh or (status != "not_configured" and entry.get("attempts", 0) >= MAX_ATTEMPTS):
            return False
        log_[kind] = {"status": "sending", "at": current.isoformat(), "attempts": entry.get("attempts", 0) + 1}
        tx.update("bookings", booking_id, {"notices": log_})
        return True

    return store.run(txn)


def record(store, booking_id, kind, result):
    def txn(tx):
        b = tx.get("bookings", booking_id)
        notices = dict(b.get("notices", {}))
        entry = {**notices[kind], "status": result}
        if result == "not_configured":
            entry["attempts"] = 0
        notices[kind] = entry
        tx.update("bookings", booking_id, {"notices": notices})

    store.run(txn)


def deliver(cfg, b, kind):
    if kind == "arrival_call":
        return notify.voice_call(cfg, b["contact_phone"], CALL_TEXT)
    if kind == "thank_you":
        subject, body = "Thank you for travelling with RouteMate", (
            f"We hope you enjoyed your trip to {b['destination']}.\n"
            f"Confirm you reached: {cfg['BASE_URL'].rstrip('/')}/ticket/{b['id']}")
    else:
        lead = "tomorrow" if kind == "day_before" else "within an hour"
        subject, body = f"Journey reminder {b['id']}", (
            f"Your bus to {b['destination']} departs {lead}: {tickets.when(b['departs'])} from {b['boarding']}.\n"
            f"Seats: {', '.join(b['seats'])}")
    return notify.send_email(cfg, b["contact_email"], subject, body)


def run(store, cfg, current=None):
    current = current or now()
    sent = {}
    for b in store.query("bookings"):
        if b["status"] == "cancelled" or b.get("seeded"):
            continue
        for kind in due(b, current):
            if kind != "thank_you" and b["status"] != "confirmed":
                continue
            try:
                if not claim(store, b["id"], kind, current):
                    continue
                result = deliver(cfg, b, kind)
                record(store, b["id"], kind, result)
                sent[kind] = sent.get(kind, 0) + (result == "sent")
            except Exception:
                log.exception("Notification %s failed for %s", kind, b["id"])
    return sent


def start_scheduler(app, interval=120):
    def loop():
        stop = threading.Event()
        while True:
            try:
                run(app.extensions["store"], app.config)
            except Exception:
                log.exception("Scheduler pass failed")
            stop.wait(interval)

    threading.Thread(target=loop, name="routemate-reminders", daemon=True).start()
    log.info("Reminder scheduler started (every %ss)", interval)
