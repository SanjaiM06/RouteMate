from datetime import timedelta
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from . import booking, catalog, demo
from .validators import AppError
from .web import db

bp = Blueprint("admin", __name__)
KINDS = ("buses", "routes", "schedules")


@bp.before_request
def require_admin():
    if not g.user:
        return redirect(url_for("web.login"))
    if g.user["role"] != "admin":
        abort(403, "Admins only.")


def week_chart(items):
    """Bookings made and value per day for the last 7 days, cancelled excluded."""
    today = catalog.now().date()
    rows = []
    for back in range(6, -1, -1):
        day = today - timedelta(days=back)
        mine = [x for x in items if x["created_at"][:10] == day.isoformat() and x["status"] != "cancelled"]
        rows.append({"label": day.strftime("%d %b"), "count": len(mine), "value": sum(x["total"] for x in mine)})
    return rows


def totals(items):
    return {"Bookings": len(items), "Confirmed": sum(x["status"] == "confirmed" for x in items),
            "Cancelled": sum(x["status"] == "cancelled" for x in items),
            "Booked value (Rs.)": sum(x["total"] for x in items if x["status"] != "cancelled")}


@bp.get("/")
def dashboard():
    everything = db().query("bookings")
    real = [x for x in everything if not x.get("demo")]
    sample = [x for x in everything if x.get("demo")]
    count = lambda col: sum(not x.get("demo") for x in db().query(col))
    stats = {"Buses": count("buses"), "Routes": count("routes"), "Schedules": count("schedules"),
             "Customers": len(db().query("users", role="customer")), **totals(real)}
    recent = sorted(real, key=lambda x: x["created_at"], reverse=True)[:8]
    return render_template("admin/dashboard.html", stats=stats, recent=recent, week=week_chart(real),
                           has_demo=demo.exists(db()), demo_stats=totals(sample), demo_week=week_chart(sample))


@bp.post("/demo/<action>")
def demo_data(action):
    if action == "add":
        demo.seed(db())
        flash("Demo data added. It is marked DEMO and kept out of real totals.")
    elif action == "remove":
        demo.remove(db())
        flash("Demo data removed.")
    else:
        abort(404)
    return redirect(url_for("admin.dashboard"))


@bp.route("/trip/<sid>", methods=["GET", "POST"])
def trip_seats(sid):
    """Block or unblock seats for one dated trip."""
    date = request.values.get("date") or catalog.now().date().isoformat()
    schedule = db().get("schedules", sid)
    if not schedule:
        abort(404)
    bus = db().get("buses", schedule["bus_id"])
    key = catalog.trip_id(sid, date)
    if request.method == "POST":
        catalog.load_trip(db(), sid, date)
        seat = request.form.get("seat", "")
        if not seat.isdigit() or not 1 <= int(seat) <= bus["total_seats"]:
            raise AppError("Unknown seat.")

        def txn(tx):
            seats = catalog.active_seats(tx.get("trips", key))
            current = seats.get(seat)
            if current and current.get("blocked"):
                del seats[seat]
            elif current:
                raise AppError("That seat is already booked or held.", 409)
            else:
                seats[seat] = {"status": "booked", "uid": "admin", "blocked": True}
            tx.set("trips", key, {"seats": seats})

        db().run(txn)
        return redirect(url_for("admin.trip_seats", sid=sid, date=date))
    trip = catalog.load_trip(db(), sid, date)
    return render_template("admin/trip.html", trip=trip, rows=catalog.seat_layout(bus), sid=sid, date=date)


def upcoming(**match):
    cut = catalog.now().isoformat()
    return [b for b in db().query("bookings", status="confirmed", **match) if b["departs"] > cut]


def guard_in_use(kind, key):
    """Protect schedules, buses and routes that customers have tickets for."""
    if kind == "schedules":
        if upcoming(schedule_id=key):
            raise AppError("Upcoming bookings exist. Cancel them first, or set the schedule inactive.", 409)
        return
    field = "bus_id" if kind == "buses" else "route_id"
    if db().query("schedules", **{field: key}):
        raise AppError("Delete the schedules that use it first.", 409)


def labels():
    buses = {b["id"]: f"{b['name']} ({b['number']})" for b in db().query("buses")}
    routes = {r["id"]: f"{r['source']} to {r['destination']}" for r in db().query("routes")}
    return buses, routes


@bp.get("/manage/<kind>")
def manage(kind):
    if kind not in KINDS:
        abort(404)
    edit = db().get(kind, request.args.get("edit", "-"))
    buses, routes = labels()
    return render_template("admin/manage.html", kind=kind, items=db().query(kind), edit=edit,
                           buses=buses, routes=routes, days=catalog.DAYS)


@bp.post("/manage/<kind>")
def save(kind):
    if kind not in KINDS:
        abort(404)
    key = request.form.get("id")
    old = db().get(kind, key) if key else None
    if key and not old:
        abort(404)
    if old and old.get("demo"):
        raise AppError("Demo records are read-only. Remove demo data from the dashboard.")
    if kind == "buses":
        data = catalog.parse_bus(request.form)
        if old and any(old[f] != data[f] for f in ("total_seats", "seat_type")):
            ids = [s["id"] for s in db().query("schedules", bus_id=key)]
            if any(upcoming(schedule_id=i) for i in ids):
                raise AppError("Seat layout cannot change while upcoming bookings exist.", 409)
    elif kind == "routes":
        data = catalog.parse_route(request.form)
    else:
        data = catalog.parse_schedule(db(), request.form)
        moved = old and (old.get("date", "") != data["date"] or any(
            old[f] != data[f] for f in ("bus_id", "route_id", "departure", "arrival", "arrival_day_offset", "days")))
        if moved and upcoming(schedule_id=key):
            raise AppError("Bus, route and timings cannot change while upcoming bookings exist.", 409)
    db().set(kind, key or db().new_id(kind), data)
    flash("Saved.")
    return redirect(url_for("admin.manage", kind=kind))


@bp.post("/manage/<kind>/<key>/delete")
def delete(kind, key):
    if kind not in KINDS:
        abort(404)
    guard_in_use(kind, key)
    db().delete(kind, key)
    flash("Deleted.")
    return redirect(url_for("admin.manage", kind=kind))


@bp.get("/bookings")
def bookings():
    q = request.args.get("q", "").strip().lower()
    view = request.args.get("view", "real")
    items = sorted((b for b in db().query("bookings") if bool(b.get("demo")) == (view == "demo")),
                   key=lambda b: b["created_at"], reverse=True)
    if q:
        items = [b for b in items if q in f"{b['id']} {b['contact_email']} {b['contact_phone']}".lower()]
    return render_template("admin/bookings.html", items=items, q=q, view=view)


@bp.post("/bookings/<pnr>/status")
def booking_status(pnr):
    booking.set_status(db(), pnr, request.form.get("status"), g.user)
    flash("Booking updated.")
    return redirect(url_for("admin.bookings"))


@bp.get("/customers")
def customers():
    return render_template("admin/customers.html", users=db().query("users", role="customer"))


@bp.post("/customers/<uid>/toggle")
def toggle_customer(uid):
    user = db().get("users", uid)
    if not user or user["role"] != "customer":
        abort(404)
    db().update("users", uid, {"disabled": not user.get("disabled")})
    flash("Customer updated.")
    return redirect(url_for("admin.customers"))
