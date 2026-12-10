import hashlib
import hmac
from datetime import datetime
from io import BytesIO
import qrcode
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


def signature(secret, pnr):
    return hmac.new(secret.encode(), pnr.encode(), hashlib.sha256).hexdigest()[:20]


def qr_png(cfg, pnr):
    url = f"{cfg['BASE_URL'].rstrip('/')}/verify/{pnr}?sig={signature(cfg['SECRET_KEY'], pnr)}"
    buf = BytesIO()
    qrcode.make(url).save(buf, format="PNG")
    return buf.getvalue()


def when(iso):
    return datetime.fromisoformat(iso).strftime("%d %b %Y, %I:%M %p")


def pdf(cfg, b):
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFillColorRGB(0.80, 0.13, 0.25)
    c.rect(0, h - 90, w, 90, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 26)
    c.drawString(40, h - 55, "RouteMate")
    c.setFont("Helvetica", 12)
    c.drawRightString(w - 40, h - 52, f"PNR {b['id']}  |  {b['status'].upper()}")
    c.setFillColorRGB(0.1, 0.1, 0.1)
    y = h - 130
    rows = [("Journey", f"{b['source']} to {b['destination']}"), ("Bus", f"{b['bus_name']} ({b['bus_number']}), {b['bus_type']}"),
            ("Departure", when(b["departs"])), ("Arrival", when(b["arrives"])),
            ("Boarding", b["boarding"]), ("Dropping", b["dropping"]),
            ("Fare", f"Rs. {b['total']} (pay at boarding)")]
    rows += [(f"Seat {p['seat']}", f"{p['name']}, {p['age']}, {p['gender']}") for p in b["passengers"]]
    for label, value in rows:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(40, y, label)
        c.setFont("Helvetica", 11)
        c.drawString(140, y, value[:75])
        y -= 22
    c.drawImage(ImageReader(BytesIO(qr_png(cfg, b["id"]))), 40, y - 150, 140, 140)
    c.setFont("Helvetica", 9)
    c.drawString(40, y - 165, "Show this QR code while boarding.")
    c.save()
    return buf.getvalue()
