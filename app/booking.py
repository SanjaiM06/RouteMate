"""Seat locks, confirmation and cancellation. Every seat change is one transaction on trips/{id}."""
import secrets
from . import validators as v
from .catalog import active_seats, load_trip, neighbour, now, trip_id, trip_times
from .validators import AppError

LOCK_SECONDS = 8 * 60
MAX_SEATS = 6


def _check_free(seats, wanted, uid):
    for n in wanted:
        s = seats.get(n)
        if s and not (s["status"] == "locked" and s["uid"] == uid):
            raise AppError(f"Seat {n} was just taken. Please pick another.", 409)


def lock_seats(store, uid, schedule_id, date_str, wanted):
    trip = load_trip(store, schedule_id, date_str)
    wanted = [str(n) for n in wanted]
    valid = {str(i) for i in range(1, trip["bus"]["total_seats"] + 1)}
    if not wanted or len(wanted) > MAX_SEATS or len(set(wanted)) != len(wanted) or not set(wanted) <= valid:
        raise AppError(f"Select 1 to {MAX_SEATS} valid seats.")
    key = trip_id(schedule_id, date_str)
    until = now().timestamp() + LOCK_SECONDS

    def txn(tx):
        doc = tx.get("trips", key)
        seats = active_seats(doc)
        _check_free(seats, wanted, uid)
        # one lock set per user per trip
        seats = {k: s for k, s in seats.items() if not (s["status"] == "locked" and s["uid"] == uid)}
        for n in wanted:
            seats[n] = {"status": "locked", "uid": uid, "until": until}
        tx.set("trips", key, {"seats": seats})
        return until

    return store.run(txn)


def check_gender(bus, seats, passengers, uid):
    mine = {p["seat"]: p["gender"] for p in passengers}
    for seat, g in mine.items():
        if g != "male":
            continue
        if seat in bus["ladies_seats"]:
            raise AppError(f"Seat {seat} is reserved for women.")
        other = seats.get(neighbour(bus, seat))
        if other and other["status"] == "booked" and other["uid"] != uid and other.get("gender") == "female":
            raise AppError(f"Seat {seat} is next to a woman passenger and can only be booked by a woman.")


def new_pnr():
    return "RM" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))


def build(store, user, schedule_id, date_str, form):
    """Validate the passenger form and price it, without saving anything."""
    trip = load_trip(store, schedule_id, date_str)
    bus, route, s = trip["bus"], trip["route"], trip["schedule"]
    seat_nos = form.getlist("seat")
    names, ages, genders = form.getlist("name"), form.getlist("age"), form.getlist("gender")
    if not seat_nos or not len(seat_nos) == len(names) == len(ages) == len(genders) or len(set(seat_nos)) != len(seat_nos):
        raise AppError("Passenger details are incomplete.")
    passengers = [{"seat": n, "name": v.text(nm, "Passenger name"), "age": v.number(a, "Age", 1, 110),
                   "gender": v.gender(g)} for n, nm, a, g in zip(seat_nos, names, ages, genders)]
    boarding, dropping = form.get("boarding"), form.get("dropping")
    if boarding not in route["boarding_points"] or dropping not in route["dropping_points"]:
        raise AppError("Choose boarding and dropping points.")
    key = trip_id(schedule_id, date_str)
    booking = {
        "uid": user["id"], "schedule_id": schedule_id, "trip_id": key, "date": date_str,
        "bus_name": bus["name"], "bus_number": bus["number"], "bus_type": f"{'AC' if bus['ac'] else 'Non-AC'} {bus['seat_type']}",
        "source": route["source"], "destination": route["destination"], "boarding": boarding, "dropping": dropping,
        "departs": trip["departs"].isoformat(), "arrives": trip["arrives"].isoformat(),
        "passengers": passengers, "seats": seat_nos, "total": s["fare"] * len(passengers),
        "contact_phone": v.phone(form.get("phone")), "contact_email": v.email(form.get("email")),
        "voice_opt_in": form.get("voice_opt_in") == "yes", "status": "confirmed",
        "payment": "pay_at_boarding", "created_at": now().isoformat(), "email_status": "pending",
        "demo": bool(s.get("demo")), "notices": {},
    }

    return bus, booking


def confirm(store, user, schedule_id, date_str, form):
    bus, booking = build(store, user, schedule_id, date_str, form)
    pnr, key, passengers = new_pnr(), booking["trip_id"], booking["passengers"]

    def txn(tx):
        if tx.get("bookings", pnr):
            raise AppError("Please try again.", 409)
        seats = active_seats(tx.get("trips", key))
        for p in passengers:
            held = seats.get(p["seat"])
            if not held or held["status"] != "locked" or held["uid"] != user["id"]:
                raise AppError("Your seat hold expired. Please select seats again.", 409)
        check_gender(bus, seats, passengers, user["id"])
        for p in passengers:
            seats[p["seat"]] = {"status": "booked", "uid": user["id"], "gender": p["gender"], "pnr": pnr}
        tx.set("trips", key, {"seats": seats})
        tx.set("bookings", pnr, booking)

    store.run(txn)
    return {**booking, "id": pnr}


def set_status(store, pnr, status, actor):
    """cancelled: owner (before departure) or admin. completed: owner or admin, after departure."""
    def txn(tx):
        b = tx.get("bookings", pnr)
        if not b or (actor["role"] != "admin" and b["uid"] != actor["id"]):
            raise AppError("Booking not found.", 404)
        if b["status"] != "confirmed":
            raise AppError(f"Booking is already {b['status']}.")
        departed = b["departs"] <= now().isoformat()
        if status == "cancelled":
            if departed and actor["role"] != "admin":
                raise AppError("The bus has departed; this booking cannot be cancelled.")
            trip = tx.get("trips", b["trip_id"])
            seats = {k: s for k, s in (trip or {}).get("seats", {}).items() if s.get("pnr") != pnr}
            tx.set("trips", b["trip_id"], {"seats": seats})
        elif status == "completed":
            if not departed:
                raise AppError("Only departed journeys can be marked completed.")
        else:
            raise AppError("Unknown status.")
        tx.update("bookings", pnr, {"status": status, "updated_at": now().isoformat()})

    store.run(txn)
