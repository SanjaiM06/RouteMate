import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import pytest
from werkzeug.datastructures import MultiDict
from app import create_app, booking, catalog, chat, cities, demo, notify, reminders
from app.validators import AppError
from memory import CONFIG, FakeAuth, MemoryStore

DATE = (catalog.now().date() + timedelta(days=2)).isoformat()
BUS = {"name": "Kaveri Express", "number": "TN45A1234", "ac": "yes", "seat_type": "seater",
       "total_seats": "20", "ladies_seats": "1", "amenities": "WiFi, Water"}
ROUTE = {"source": "trichy", "destination": "chennai", "distance_km": "330",
         "boarding_points": "Central Bus Stand", "dropping_points": "Koyambedu"}


@pytest.fixture
def ctx():
    store = MemoryStore()
    app = create_app(CONFIG, store, FakeAuth())
    return app, store


def client(app, store, uid=None, role="customer"):
    c = app.test_client()
    page = c.get("/").get_data(as_text=True)
    c.token = re.search(r'name="csrf" content="(\w+)"', page).group(1)
    if uid:
        if role == "admin":
            store.set("users", uid, {"name": "Admin", "email": "a@x.in", "phone": "", "role": "admin", "disabled": False})
        r = c.post("/auth/session", json={"idToken": f"test:{uid}"}, headers={"X-CSRF-Token": c.token})
        assert r.status_code == 200
        c.token = re.search(r'name="csrf" content="(\w+)"', c.get("/").get_data(as_text=True)).group(1)
    return c


def post(c, url, data=None, **kw):
    if "json" in kw:
        return c.post(url, headers={"X-CSRF-Token": c.token}, **kw)
    return c.post(url, data={**(data or {}), "csrf": c.token})


def seed(app, store):
    admin = client(app, store, "boss", "admin")
    assert post(admin, "/admin/manage/buses", BUS).status_code == 302
    assert post(admin, "/admin/manage/routes", ROUTE).status_code == 302
    bus, route = store.query("buses")[0], store.query("routes")[0]
    sched = {"bus_id": bus["id"], "route_id": route["id"], "departure": "21:00", "arrival": "05:00",
             "arrival_day_offset": "1", "fare": "450", "active": "yes", "days": catalog.DAYS}
    assert post(admin, "/admin/manage/schedules", sched).status_code == 302
    return admin, store.query("schedules")[0]["id"]


def form(seats, gender="male", **extra):
    d = MultiDict({"boarding": "Central Bus Stand", "dropping": "Koyambedu", "phone": "9876543210",
                   "email": "s@example.com", **extra})
    for s in seats:
        d.add("seat", s), d.add("name", "Test"), d.add("age", "22"), d.add("gender", gender)
    return d


def book(c, sid, seats, gender="male"):
    r = post(c, f"/trip/{sid}/{DATE}/lock", json={"seats": seats})
    assert r.status_code == 200, r.json
    return c.post(f"/trip/{sid}/{DATE}/passengers", data={**form(seats, gender).to_dict(flat=False), "step": "confirm", "csrf": c.token})


def test_full_customer_flow(ctx):
    app, store = ctx
    admin, sid = seed(app, store)
    c = client(app, store, "ravi")
    page = c.get(f"/search?source=trichy&destination=chennai&date={DATE}").get_data(as_text=True)
    assert "Kaveri Express" in page and "20 seats left" in page and "8h 00m" in page
    assert c.get(f"/trip/{sid}/{DATE}").status_code == 200
    r = book(c, sid, ["3", "4"])
    assert r.status_code == 302
    pnr = r.location.rsplit("/", 1)[1]
    b = store.get("bookings", pnr)
    assert b["total"] == 900 and b["email_status"] == "not_configured" and b["contact_phone"] == "+919876543210"
    assert "not configured" in c.get(f"/ticket/{pnr}").get_data(as_text=True)
    assert c.get(f"/ticket/{pnr}/qr.png").data.startswith(b"\x89PNG")
    assert c.get(f"/ticket/{pnr}/pdf").data.startswith(b"%PDF")
    assert pnr in c.get("/bookings").get_data(as_text=True)
    assert post(c, f"/ticket/{pnr}/cancel").status_code == 302
    assert store.get("bookings", pnr)["status"] == "cancelled"
    assert catalog.load_trip(store, sid, DATE)["available"] == 20
    assert post(c, f"/ticket/{pnr}/cancel").status_code == 400


def test_concurrent_locks_only_one_wins(ctx):
    app, store = ctx
    _, sid = seed(app, store)

    def attempt(i):
        try:
            booking.lock_seats(store, f"u{i}", sid, DATE, ["5"])
            return True
        except AppError:
            return False

    with ThreadPoolExecutor(10) as pool:
        assert sum(pool.map(attempt, range(10))) == 1


def test_expired_lock_cannot_confirm_and_frees_seat(ctx):
    app, store = ctx
    _, sid = seed(app, store)
    booking.lock_seats(store, "a", sid, DATE, ["5"])
    key = catalog.trip_id(sid, DATE)
    doc = store.get("trips", key)
    doc["seats"]["5"]["until"] = 0
    store.set("trips", key, {"seats": doc["seats"]})
    with pytest.raises(AppError, match="expired"):
        booking.confirm(store, {"id": "a"}, sid, DATE, form(["5"]))
    booking.lock_seats(store, "b", sid, DATE, ["5"])


def test_gender_rules(ctx):
    app, store = ctx
    _, sid = seed(app, store)
    booking.lock_seats(store, "m", sid, DATE, ["1"])
    with pytest.raises(AppError, match="women"):
        booking.confirm(store, {"id": "m"}, sid, DATE, form(["1"]))
    booking.lock_seats(store, "f", sid, DATE, ["5"])
    booking.confirm(store, {"id": "f"}, sid, DATE, form(["5"], "female"))
    booking.lock_seats(store, "m", sid, DATE, ["6"])
    with pytest.raises(AppError, match="next to a woman"):
        booking.confirm(store, {"id": "m"}, sid, DATE, form(["6"]))


def test_roles_csrf_and_privacy(ctx):
    app, store = ctx
    admin, sid = seed(app, store)
    a, other = client(app, store, "a"), client(app, store, "b")
    anon = client(app, store)
    assert anon.get("/admin/").status_code == 302
    assert a.get("/admin/").status_code == 403
    assert a.post("/profile", data={"name": "x"}).status_code == 400
    assert anon.post("/auth/session", json={"idToken": "forged"}, headers={"X-CSRF-Token": anon.token}).status_code == 401
    pnr = book(a, sid, ["3"]).location.rsplit("/", 1)[1]
    assert other.get(f"/ticket/{pnr}").status_code == 404
    assert other.get(f"/ticket/{pnr}/pdf").status_code == 404
    assert post(other, f"/ticket/{pnr}/cancel").status_code == 404
    assert anon.get(f"/verify/{pnr}?sig=wrong").status_code == 404
    assert post(admin, "/admin/customers/a/toggle").status_code == 302
    assert a.get("/bookings").status_code == 302


def test_login_page_explains_missing_firebase_config(ctx):
    app, _ = ctx
    page = app.test_client().get("/login").get_data(as_text=True)
    assert "Login is not configured yet" in page
    assert 'id="submit" disabled' in page


def test_profile_and_validation(ctx):
    app, store = ctx
    c = client(app, store, "a")
    assert post(c, "/profile", {"name": "Sanjai", "phone": "123"}).status_code == 400
    assert post(c, "/profile", {"name": "Sanjai", "phone": "9876543210"}).status_code == 302
    assert c.get("/search?source=a&destination=b&date=bad").status_code == 400
    assert post(c, "/logout").status_code == 302
    assert c.get("/bookings").status_code == 302


def test_admin_crud_and_guards(ctx):
    app, store = ctx
    admin, sid = seed(app, store)
    for url in ["/admin/", "/admin/bookings", "/admin/customers", "/admin/manage/buses",
                "/admin/manage/routes", "/admin/manage/schedules", f"/admin/manage/schedules?edit={sid}"]:
        assert admin.get(url).status_code == 200, url
    bus_id = store.query("buses")[0]["id"]
    assert post(admin, "/admin/manage/buses", {**BUS, "id": bus_id, "name": "Renamed"}).status_code == 302
    assert store.get("buses", bus_id)["name"] == "Renamed"
    assert post(admin, f"/admin/manage/buses/{bus_id}/delete").status_code == 409
    c = client(app, store, "a")
    pnr = book(c, sid, ["3"]).location.rsplit("/", 1)[1]
    assert post(admin, f"/admin/manage/schedules/{sid}/delete").status_code == 409
    assert post(admin, f"/admin/bookings/{pnr}/status", {"status": "completed"}).status_code == 400
    assert post(admin, f"/admin/bookings/{pnr}/status", {"status": "cancelled"}).status_code == 302
    assert post(admin, f"/admin/manage/schedules/{sid}/delete").status_code == 302
    assert post(admin, f"/admin/manage/buses/{bus_id}/delete").status_code == 302
    route_id = store.query("routes")[0]["id"]
    assert post(admin, f"/admin/manage/routes/{route_id}/delete").status_code == 302


def sample(**extra):
    now = catalog.now()
    return {"status": "confirmed", "departs": (now + timedelta(hours=3)).isoformat(),
            "arrives": (now + timedelta(hours=9)).isoformat(), "voice_opt_in": True, "uid": "a", "seats": ["3"],
            "contact_email": "a@x.in", "contact_phone": "+919876543210", "destination": "Chennai",
            "boarding": "CBS", **extra}


def test_reminder_timeline_no_duplicates(ctx, monkeypatch):
    app, store = ctx
    store.set("bookings", "P1", sample())
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda cfg, to, subject, *a: sent.append(subject) or "sent")
    monkeypatch.setattr(notify, "voice_call", lambda cfg, to, msg: sent.append(msg) or "sent")
    start = catalog.now()
    for hours in (0, 0, 2.5, 2.5, 8.75, 8.75, 10, 10):
        reminders.run(store, CONFIG, start + timedelta(hours=hours))
    assert len(sent) == 4 and sent[2] == reminders.CALL_TEXT and "Thank you" in sent[3]


def test_reminders_retry_limit_not_configured_and_stale_claim(ctx, monkeypatch):
    app, store = ctx
    store.set("bookings", "P1", sample())
    assert reminders.run(store, CONFIG) == {"day_before": 0}
    assert store.get("bookings", "P1")["notices"]["day_before"]["status"] == "not_configured"
    monkeypatch.setattr(notify, "send_email", lambda *a: "failed")
    for _ in range(6):
        reminders.run(store, CONFIG)
    assert store.get("bookings", "P1")["notices"]["day_before"]["attempts"] == 3
    old = (catalog.now() - timedelta(minutes=30)).isoformat()
    store.set("bookings", "P2", sample(notices={"day_before": {"status": "sending", "at": old, "attempts": 1}}))
    monkeypatch.setattr(notify, "send_email", lambda *a: "sent")
    reminders.run(store, CONFIG)
    assert store.get("bookings", "P2")["notices"]["day_before"]["status"] == "sent"


def test_cancelled_and_seeded_bookings_get_nothing(ctx):
    app, store = ctx
    store.set("bookings", "P1", sample(status="cancelled"))
    store.set("bookings", "P2", sample(seeded=True))
    assert reminders.run(store, CONFIG) == {}


def test_city_suggestions(ctx):
    app, store = ctx
    assert cities.suggest("T")[:2] == ["Trichy", "Thanjavur"]
    assert set(cities.suggest("Tiruch")[:2]) == {"Tiruchendur", "Trichy"}
    assert cities.suggest("") == [] and cities.suggest("zzzz") == []
    assert client(app, store).get("/api/cities?q=than").json[0] == "Thanjavur"
    assert cities.canonical("tiruchirappalli") == "Trichy"


def test_review_step_saves_nothing(ctx):
    app, store = ctx
    _, sid = seed(app, store)
    c = client(app, store, "a")
    post(c, f"/trip/{sid}/{DATE}/lock", json={"seats": ["3", "4"]})
    r = c.post(f"/trip/{sid}/{DATE}/passengers", data={**form(["3", "4"]).to_dict(flat=False), "csrf": c.token})
    assert "Booking summary" in r.get_data(as_text=True) and "900" in r.get_data(as_text=True)
    assert store.query("bookings") == []


def test_chat_keeps_data_private(ctx, monkeypatch):
    app, store = ctx
    _, sid = seed(app, store)
    a, b, anon = client(app, store, "a"), client(app, store, "b"), client(app, store)
    pnr = book(a, sid, ["3"]).location.rsplit("/", 1)[1]

    def ask(c, text):
        return post(c, "/chat", json={"message": text}).json["reply"]

    assert pnr in ask(a, "my bookings") and pnr in ask(a, f"status of {pnr}")
    assert "couldn't find" in ask(b, f"status of {pnr}") and "log in" in ask(anon, f"status of {pnr}")
    assert "Kaveri Express" in ask(anon, "bus from Tiruchirappalli to chennai tomorrow") or "No buses" in ask(anon, "trichy to chennai tomorrow")
    seen = []
    monkeypatch.setattr(chat, "ask_ai", lambda cfg, msg, context: seen.append(context) or "ok")
    ask(b, "tell me about my luggage")
    assert pnr not in seen[0]


def test_demo_data_stays_separate_and_removable(ctx):
    app, store = ctx
    admin, sid = seed(app, store)
    assert post(admin, "/admin/demo/add").status_code == 302
    assert len([b for b in store.query("bookings") if b.get("demo")]) == 10
    page = admin.get("/admin/").get_data(as_text=True)
    assert "No real bookings yet" in page and "Demo: Bookings" in page
    c = client(app, store, "a")
    pnr = book(c, "demo-s1", ["3"], "female").location.rsplit("/", 1)[1]
    assert store.get("bookings", pnr)["demo"] is True
    assert pnr not in admin.get("/admin/bookings").get_data(as_text=True)
    assert post(admin, "/admin/demo/remove").status_code == 302
    assert not demo.exists(store) and store.query("bookings") == [] and len(store.query("buses")) == 1


def test_seat_blocking_dated_trip_and_completion(ctx):
    app, store = ctx
    admin, sid = seed(app, store)
    assert post(admin, f"/admin/trip/{sid}", {"date": DATE, "seat": "7"}).status_code == 302
    assert catalog.load_trip(store, sid, DATE)["available"] == 19
    with pytest.raises(AppError):
        booking.lock_seats(store, "a", sid, DATE, ["7"])
    assert post(admin, f"/admin/trip/{sid}", {"date": DATE, "seat": "7"}).status_code == 302
    assert catalog.load_trip(store, sid, DATE)["available"] == 20
    bus, route = store.query("buses")[0], store.query("routes")[0]
    one = {"bus_id": bus["id"], "route_id": route["id"], "departure": "06:00", "arrival": "11:00",
           "fare": "300", "active": "yes", "date": DATE}
    assert post(admin, "/admin/manage/schedules", one).status_code == 302
    other_day = (catalog.now().date() + timedelta(days=3)).isoformat()
    assert len(catalog.search(store, "Trichy", "Chennai", DATE)) == 2
    assert len(catalog.search(store, "Trichy", "Chennai", other_day)) == 1
    c = client(app, store, "a")
    store.set("bookings", "RMPAST", sample(departs=(catalog.now() - timedelta(hours=5)).isoformat()))
    assert post(c, "/ticket/RMPAST/complete").status_code == 302
    assert store.get("bookings", "RMPAST")["status"] == "completed"
