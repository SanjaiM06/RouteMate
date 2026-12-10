"""Sample data for demonstrations. Everything is flagged demo=True and can be removed in one click."""
from datetime import timedelta
from . import catalog

BUSES = [("demo-b1", "Demo Kaveri Express", "TN45DM0001", True, "seater", 32, ["1", "2"]),
         ("demo-b2", "Demo Pandian Sleeper", "TN58DM0002", True, "sleeper", 30, ["1"]),
         ("demo-b3", "Demo Kongu Travels", "TN38DM0003", False, "seater", 40, ["1", "2"])]
ROUTES = [("demo-r1", "Trichy", "Chennai", 330, ["Central Bus Stand", "Chatram"], ["Koyambedu", "Tambaram"]),
          ("demo-r2", "Madurai", "Bengaluru", 435, ["Mattuthavani"], ["Silk Board", "Majestic"]),
          ("demo-r3", "Coimbatore", "Trichy", 215, ["Gandhipuram"], ["Central Bus Stand"])]
TIMES = [("22:30", "05:00", 1, 450), ("21:00", "05:30", 1, 900), ("07:00", "12:00", 0, 280)]
NAMES = [("Arun", "male"), ("Divya", "female"), ("Karthik", "male"), ("Meena", "female"), ("Vijay", "male"),
         ("Priya", "female"), ("Suresh", "male"), ("Lakshmi", "female"), ("Ravi", "male"), ("Anitha", "female")]


def exists(store):
    return bool(store.query("buses", demo=True))


def seed(store):
    for key, name, number, ac, kind, total, ladies in BUSES:
        store.set("buses", key, {"name": name, "number": number, "ac": ac, "seat_type": kind, "total_seats": total,
                                 "ladies_seats": ladies, "amenities": ["Water", "Charging"], "demo": True})
    for key, src, dst, km, board, drop in ROUTES:
        store.set("routes", key, {"source": src, "destination": dst, "distance_km": km,
                                  "boarding_points": board, "dropping_points": drop, "demo": True})
    for i, (dep, arr, offset, fare) in enumerate(TIMES, 1):
        store.set("schedules", f"demo-s{i}", {"bus_id": f"demo-b{i}", "route_id": f"demo-r{i}", "departure": dep,
                                              "arrival": arr, "arrival_day_offset": offset, "fare": fare,
                                              "days": catalog.DAYS, "date": "", "active": True, "demo": True})
    today = catalog.now().date()
    for n, (name, sex) in enumerate(NAMES):
        i, seat = n % 3, str(5 + n * 2)
        day = today + timedelta(days=(-2 if n >= 8 else 1 + n % 3))
        status = "completed" if n >= 8 else "cancelled" if n == 4 else "confirmed"
        sid, pnr = f"demo-s{i + 1}", f"DEMO{n + 1:06d}"
        dep, arr = catalog.trip_times(store.get("schedules", sid), day.isoformat())
        bus, route = BUSES[i], ROUTES[i]
        store.set("bookings", pnr, {
            "uid": "demo-sample", "schedule_id": sid, "trip_id": catalog.trip_id(sid, day.isoformat()),
            "date": day.isoformat(), "bus_name": bus[1], "bus_number": bus[2],
            "bus_type": f"{'AC' if bus[3] else 'Non-AC'} {bus[4]}", "source": route[1], "destination": route[2],
            "boarding": route[4][0], "dropping": route[5][0], "departs": dep.isoformat(), "arrives": arr.isoformat(),
            "passengers": [{"seat": seat, "name": name, "age": 21 + n, "gender": sex}], "seats": [seat],
            "total": TIMES[i][3], "contact_phone": "+910000000000", "contact_email": f"{name.lower()}@example.com",
            "voice_opt_in": False, "status": status, "payment": "pay_at_boarding", "email_status": "not_sent",
            "created_at": (catalog.now() - timedelta(days=n % 7)).isoformat(), "demo": True, "seeded": True, "notices": {}})
        if status == "confirmed":
            key = catalog.trip_id(sid, day.isoformat())
            seats = (store.get("trips", key) or {}).get("seats", {})
            seats[seat] = {"status": "booked", "uid": "demo-sample", "gender": sex, "pnr": pnr}
            store.set("trips", key, {"seats": seats})


def remove(store):
    today = catalog.now().date()
    for s in store.query("schedules", demo=True):
        for offset in range(-7, catalog.MAX_DAYS_AHEAD + 1):
            store.delete("trips", catalog.trip_id(s["id"], (today + timedelta(days=offset)).isoformat()))
    for col in ("bookings", "schedules", "routes", "buses"):
        for doc in store.query(col, demo=True):
            store.delete(col, doc["id"])
