"""Customer-facing routes."""
import hmac
import logging
from functools import wraps
from io import BytesIO
from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from . import booking, catalog, chat, cities, notify, tickets, validators as v
from .validators import AppError

bp = Blueprint("web", __name__)
log = logging.getLogger("routemate.web")
SESSION_SECONDS = 5 * 24 * 3600


def db():
    return current_app.extensions["store"]


def load_user():
    g.user = None
    cookie = session.get("fb")
    if not cookie or request.endpoint == "static":
        return
    try:
        claims = current_app.extensions["auth"].verify_cookie(cookie)
    except Exception:
        log.info("Session rejected")
        session.pop("fb", None)
        return
    user = db().get("users", claims["uid"])
    if user and not user.get("disabled"):
        g.user = user
    else:
        session.pop("fb", None)


def login_required(view):
    @wraps(view)
    def inner(*a, **kw):
        if not g.user:
            if request.is_json:
                raise AppError("Please log in to continue.", 401)
            return redirect(url_for("web.login", next=request.full_path))
        return view(*a, **kw)
    return inner


@bp.get("/")
def home():
    return render_template("home.html", today=catalog.now().date().isoformat())


@bp.get("/api/cities")
def city_suggestions():
    used = [r[k] for r in db().query("routes") for k in ("source", "destination")]
    return jsonify(cities.suggest(request.args.get("q", "")[:40], used))


@bp.post("/chat")
def chat_message():
    # simple per-session limit: 20 messages a minute
    stamp = catalog.now().timestamp()
    recent = [t for t in session.get("chat_times", []) if stamp - t < 60]
    if len(recent) >= 20:
        raise AppError("Too many messages. Please wait a minute.", 429)
    session["chat_times"] = recent + [stamp]
    data = request.get_json(silent=True) or {}
    return jsonify(reply=chat.reply(db(), current_app.config, g.user, data.get("message")))


@bp.get("/search")
def search():
    src, dst, date = (request.args.get(k, "") for k in ("source", "destination", "date"))
    trips = catalog.search(db(), src, dst, date)
    ac, kind = request.args.get("ac", ""), request.args.get("type", "")
    trips = [t for t in trips if (not ac or t["bus"]["ac"] == (ac == "yes")) and (not kind or t["bus"]["seat_type"] == kind)]
    return render_template("results.html", trips=trips, src=src, dst=dst, date=date, ac=ac, kind=kind)


def firebase_config():
    c = current_app.config
    return {"apiKey": c["FIREBASE_API_KEY"], "authDomain": c["FIREBASE_AUTH_DOMAIN"],
            "projectId": c["FIREBASE_PROJECT_ID"], "appId": c["FIREBASE_APP_ID"]}


@bp.get("/login")
def login():
    return render_template("login.html", fb=firebase_config())


@bp.post("/auth/session")
def create_session():
    data = request.get_json(silent=True) or {}
    try:
        claims, cookie = current_app.extensions["auth"].create_cookie(data.get("idToken", ""), SESSION_SECONDS)
    except Exception:
        log.info("Login rejected", exc_info=True)
        raise AppError("Login failed. Please try again.", 401)
    uid = claims["uid"]
    user = db().get("users", uid)
    if not user:
        name = str(data.get("name") or claims.get("name") or claims.get("email", "").split("@")[0])
        user = {"name": v.text(name.replace("<", "").replace(">", ""), "Name"), "email": claims.get("email", ""),
                "phone": "", "role": "customer", "disabled": False, "created_at": catalog.now().isoformat()}
        db().set("users", uid, user)
    if user.get("disabled"):
        raise AppError("This account is disabled. Contact support.", 403)
    session.clear()
    session["fb"] = cookie
    return jsonify(redirect=url_for("admin.dashboard") if user["role"] == "admin" else url_for("web.home"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("web.home"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        data = {"name": v.text(request.form.get("name"), "Name"), "phone": v.phone(request.form.get("phone"))}
        db().update("users", g.user["id"], data)
        flash("Profile saved.")
        return redirect(url_for("web.profile"))
    return render_template("profile.html")


@bp.get("/trip/<sid>/<date>")
@login_required
def seats(sid, date):
    trip = catalog.load_trip(db(), sid, date)
    return render_template("seats.html", trip=trip, rows=catalog.seat_layout(trip["bus"]), sid=sid, uid=g.user["id"])


@bp.get("/trip/<sid>/<date>/status")
@login_required
def seat_status(sid, date):
    taken = catalog.load_trip(db(), sid, date)["taken"]
    return jsonify({n: ("mine" if s["status"] == "locked" and s["uid"] == g.user["id"] else
                        "female" if s.get("gender") == "female" else "taken") for n, s in taken.items()})


@bp.post("/trip/<sid>/<date>/lock")
@login_required
def lock(sid, date):
    seats_wanted = (request.get_json(silent=True) or {}).get("seats")
    if not isinstance(seats_wanted, list):
        raise AppError("Select at least one seat.")
    booking.lock_seats(db(), g.user["id"], sid, date, seats_wanted)
    return jsonify(redirect=url_for("web.passengers", sid=sid, date=date))


@bp.route("/trip/<sid>/<date>/passengers", methods=["GET", "POST"])
@login_required
def passengers(sid, date):
    if request.method == "POST":
        try:
            if request.form.get("step") != "confirm":
                _, summary = booking.build(db(), g.user, sid, date, request.form)
                return render_template("review.html", b=summary, form=request.form, sid=sid, date=date)
            b = booking.confirm(db(), g.user, sid, date, request.form)
        except AppError as e:
            flash(e.message)
            return redirect(url_for("web.passengers", sid=sid, date=date))
        try:
            db().update("bookings", b["id"], {"email_status": notify.send_ticket(current_app.config, b)})
        except Exception:
            log.exception("Ticket email step failed for %s", b["id"])
        return redirect(url_for("web.ticket", pnr=b["id"]))
    trip = catalog.load_trip(db(), sid, date)
    mine = sorted((n for n, s in trip["taken"].items() if s["status"] == "locked" and s["uid"] == g.user["id"]), key=int)
    if not mine:
        return redirect(url_for("web.seats", sid=sid, date=date))
    expires = int(min(trip["taken"][n]["until"] for n in mine))
    return render_template("passengers.html", trip=trip, seats=mine, expires=expires, sid=sid)


def own_booking(pnr):
    b = db().get("bookings", pnr)
    if not b or (b["uid"] != g.user["id"] and g.user["role"] != "admin"):
        abort(404)
    return b


@bp.get("/bookings")
@login_required
def bookings():
    items = sorted(db().query("bookings", uid=g.user["id"]), key=lambda b: b["departs"], reverse=True)
    cut = catalog.now().isoformat()
    upcoming = [b for b in items if b["status"] == "confirmed" and b["departs"] > cut][::-1]
    return render_template("bookings.html", upcoming=upcoming, past=[b for b in items if b not in upcoming])


@bp.get("/ticket/<pnr>")
@login_required
def ticket(pnr):
    b = own_booking(pnr)
    return render_template("ticket.html", b=b, can_cancel=b["status"] == "confirmed" and b["departs"] > catalog.now().isoformat(),
                           can_complete=b["status"] == "confirmed" and b["departs"] <= catalog.now().isoformat())


@bp.get("/ticket/<pnr>/qr.png")
@login_required
def ticket_qr(pnr):
    own_booking(pnr)
    return send_file(BytesIO(tickets.qr_png(current_app.config, pnr)), mimetype="image/png")


@bp.get("/ticket/<pnr>/pdf")
@login_required
def ticket_pdf(pnr):
    b = own_booking(pnr)
    return send_file(BytesIO(tickets.pdf(current_app.config, b)), mimetype="application/pdf",
                     as_attachment=True, download_name=f"{pnr}.pdf")


@bp.post("/ticket/<pnr>/cancel")
@login_required
def cancel(pnr):
    booking.set_status(db(), pnr, "cancelled", g.user)
    flash("Booking cancelled and seats released.")
    return redirect(url_for("web.bookings"))


@bp.post("/ticket/<pnr>/complete")
@login_required
def complete(pnr):
    booking.set_status(db(), pnr, "completed", g.user)
    flash("Journey marked as completed. Thank you for travelling with RouteMate!")
    return redirect(url_for("web.ticket", pnr=pnr))


@bp.post("/ticket/<pnr>/email")
@login_required
def resend_email(pnr):
    b = own_booking(pnr)
    if b["status"] != "confirmed" or b.get("email_status") == "sent":
        raise AppError("This ticket does not need to be sent again.")
    result = notify.send_ticket(current_app.config, b)
    db().update("bookings", pnr, {"email_status": result})
    flash(f"Ticket email: {result.replace('_', ' ')}.")
    return redirect(url_for("web.ticket", pnr=pnr))


@bp.get("/verify/<pnr>")
def verify(pnr):
    if not hmac.compare_digest(request.args.get("sig", "").encode(),
                               tickets.signature(current_app.config["SECRET_KEY"], pnr).encode()):
        abort(404)
    b = db().get("bookings", pnr)
    if not b:
        abort(404)
    return render_template("verify.html", b=b, sig=request.args.get("sig", ""))


@bp.post("/ticket/<pnr>/board")
@login_required
def board(pnr):
    """Staff scans the ticket QR and marks the passenger as boarded."""
    if g.user["role"] != "admin":
        abort(403)
    b = db().get("bookings", pnr)
    if not b or b["status"] != "confirmed":
        raise AppError("Only confirmed tickets can be boarded.")
    db().update("bookings", pnr, {"boarded_at": catalog.now().isoformat()})
    flash("Passenger marked as boarded.")
    return redirect(url_for("web.verify", pnr=pnr, sig=tickets.signature(current_app.config["SECRET_KEY"], pnr)))
