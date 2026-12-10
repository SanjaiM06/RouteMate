"""TEST ONLY: runs the UI on in-memory data (nothing is saved) so you can look around without Firebase.
python tests/preview_server.py  then open /preview/customer or /preview/admin"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT.parent)]
from flask import redirect, session
from app import create_app
from memory import CONFIG, FakeAuth, MemoryStore

store = MemoryStore()
app = create_app(CONFIG, store, FakeAuth())
for uid, role, name in [("demo", "customer", "Demo Customer"), ("boss", "admin", "Demo Admin")]:
    store.set("users", uid, {"name": name, "email": f"{uid}@example.com", "phone": "+919876543210", "role": role, "disabled": False})
store.set("buses", "b1", {"name": "Kaveri Express", "number": "TN45A1234", "ac": True, "seat_type": "seater", "total_seats": 32, "ladies_seats": ["1", "2"], "amenities": ["WiFi", "Charging", "Water"]})
store.set("routes", "r1", {"source": "Trichy", "destination": "Chennai", "distance_km": 330, "boarding_points": ["Central Bus Stand", "Chatram"], "dropping_points": ["Koyambedu", "Tambaram"]})
store.set("schedules", "s1", {"bus_id": "b1", "route_id": "r1", "departure": "22:30", "arrival": "05:00", "arrival_day_offset": 1, "fare": 450, "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], "active": True})


@app.get("/preview/<role>")
def preview_login(role):
    session["fb"] = "test:boss" if role == "admin" else "test:demo"
    return redirect("/admin/" if role == "admin" else "/")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050)
