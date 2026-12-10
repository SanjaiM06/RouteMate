"""Buses, routes, schedules, seat layout and search."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from . import cities, validators as v
from .validators import AppError

IST = ZoneInfo("Asia/Kolkata")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MAX_DAYS_AHEAD = 90


def now():
    return datetime.now(IST)


def seat_layout(bus):
    """Rows of seat numbers; None marks the aisle. Seater is 2+2, sleeper is 2+1."""
    left, right = (2, 2) if bus["seat_type"] == "seater" else (1, 2)
    rows, n = [], 1
    while n <= bus["total_seats"]:
        row = []
        for i in range(left + right):
            if i == left:
                row.append(None)
            if n <= bus["total_seats"]:
                row.append(str(n))
                n += 1
        rows.append(row)
    return rows


def neighbour(bus, seat):
    """The seat directly beside this one (same side of the aisle)."""
    for row in seat_layout(bus):
        group = []
        for cell in row + [None]:
            if cell is None:
                if seat in group:
                    others = [s for s in group if s != seat]
                    return others[0] if others else None
                group = []
            else:
                group.append(cell)


def parse_bus(f):
    total = v.number(f.get("total_seats"), "Total seats", 4, 60)
    ladies = [s.strip() for s in f.get("ladies_seats", "").split(",") if s.strip()]
    if any(not s.isdigit() or not 1 <= int(s) <= total for s in ladies):
        raise AppError("Ladies seats must be seat numbers within the bus.")
    if f.get("seat_type") not in ("seater", "sleeper"):
        raise AppError("Choose seater or sleeper.")
    return {"name": v.text(f.get("name"), "Bus name"), "number": v.text(f.get("number"), "Bus number", 20).upper(),
            "ac": f.get("ac") == "yes", "seat_type": f.get("seat_type"), "total_seats": total,
            "ladies_seats": ladies,
            "amenities": [v.text(a, "Amenity", 30) for a in f.get("amenities", "").split(",") if a.strip()][:10]}


def parse_route(f):
    source = cities.canonical(v.text(f.get("source"), "Source", 40))
    dest = cities.canonical(v.text(f.get("destination"), "Destination", 40))
    if source == dest:
        raise AppError("Source and destination must differ.")
    return {"source": source, "destination": dest,
            "distance_km": v.number(f.get("distance_km"), "Distance", 1, 5000),
            "boarding_points": v.lines(f.get("boarding_points"), "Boarding point"),
            "dropping_points": v.lines(f.get("dropping_points"), "Dropping point")}


def parse_schedule(store, f):
    if not store.get("buses", f.get("bus_id") or "-") or not store.get("routes", f.get("route_id") or "-"):
        raise AppError("Select an existing bus and route.")
    one_date = str(f.get("date", "")).strip()
    days = [DAYS[v.date(one_date).weekday()]] if one_date else [d for d in f.getlist("days") if d in DAYS]
    if not days:
        raise AppError("Pick a date or at least one running day.")
    bus, route = store.get("buses", f["bus_id"]), store.get("routes", f["route_id"])
    if bus.get("demo") or route.get("demo"):
        raise AppError("Demo buses and routes cannot be used in real schedules.")
    data = {"bus_id": f["bus_id"], "route_id": f["route_id"], "departure": v.hhmm(f.get("departure"), "Departure"),
            "arrival": v.hhmm(f.get("arrival"), "Arrival"),
            "arrival_day_offset": v.number(f.get("arrival_day_offset", 0), "Arrival day", 0, 3),
            "fare": v.number(f.get("fare"), "Fare", 1, 20000), "days": days, "date": one_date, "active": f.get("active") == "yes"}
    if data["arrival_day_offset"] == 0 and data["arrival"] <= data["departure"]:
        raise AppError("Arrival is before departure. Set arrival day to 1 for overnight trips.")
    return data


def trip_times(schedule, date_str):
    day = v.date(date_str)
    dep = datetime.combine(day, datetime.strptime(schedule["departure"], "%H:%M").time(), IST)
    arr = datetime.combine(day + timedelta(days=schedule["arrival_day_offset"]),
                           datetime.strptime(schedule["arrival"], "%H:%M").time(), IST)
    return dep, arr


def trip_id(schedule_id, date_str):
    return f"{schedule_id}_{date_str}"


def active_seats(trip):
    """Booked seats plus unexpired locks."""
    ts = now().timestamp()
    return {k: s for k, s in (trip or {}).get("seats", {}).items()
            if s["status"] == "booked" or s.get("until", 0) > ts}


def load_trip(store, schedule_id, date_str):
    day = v.date(date_str)
    if not 0 <= (day - now().date()).days <= MAX_DAYS_AHEAD:
        raise AppError(f"Choose a date within the next {MAX_DAYS_AHEAD} days.")
    s = store.get("schedules", schedule_id)
    if not s or not s["active"] or DAYS[day.weekday()] not in s["days"] \
            or (s.get("date") and s["date"] != date_str):
        raise AppError("This bus does not run on that date.", 404)
    bus, route = store.get("buses", s["bus_id"]), store.get("routes", s["route_id"])
    if not bus or not route:
        raise AppError("This trip is no longer available.", 404)
    dep, arr = trip_times(s, date_str)
    if dep <= now():
        raise AppError("This bus has already departed.")
    taken = active_seats(store.get("trips", trip_id(schedule_id, date_str)))
    minutes = int((arr - dep).total_seconds() // 60)
    return {"schedule": s, "bus": bus, "route": route, "date": date_str, "departs": dep, "arrives": arr,
            "duration": f"{minutes // 60}h {minutes % 60:02d}m", "taken": taken,
            "available": bus["total_seats"] - len(taken)}


def search(store, source, destination, date_str):
    source = cities.canonical(v.text(source, "Source"))
    destination = cities.canonical(v.text(destination, "Destination"))
    v.date(date_str)
    trips = []
    for route in store.query("routes", source=source, destination=destination):
        for s in store.query("schedules", route_id=route["id"]):
            try:
                trips.append(load_trip(store, s["id"], date_str))
            except AppError as e:
                if "date within" in e.message:
                    raise
    return sorted(trips, key=lambda t: t["departs"])
