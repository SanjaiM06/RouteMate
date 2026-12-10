"""Email and voice. Returns 'sent', 'not_configured' or 'failed'; never pretends to succeed."""
import logging
import smtplib
from email.message import EmailMessage
from xml.sax.saxutils import escape
import requests
from . import tickets

log = logging.getLogger("routemate.notify")


def send_email(cfg, to, subject, body, attachment=None):
    if not (cfg["SMTP_HOST"] and cfg["SMTP_USER"] and cfg["SMTP_PASSWORD"]):
        return "not_configured"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["MAIL_FROM"] or cfg["SMTP_USER"], to, subject
    msg.set_content(body)
    if attachment:
        msg.add_attachment(attachment[1], maintype="application", subtype="pdf", filename=attachment[0])
    try:
        with smtplib.SMTP(cfg["SMTP_HOST"], int(cfg["SMTP_PORT"] or 587), timeout=15) as s:
            s.starttls()
            s.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
            s.send_message(msg)
        return "sent"
    except Exception:
        log.exception("Email failed")
        return "failed"


def send_ticket(cfg, b):
    body = (f"Your RouteMate booking is confirmed.\nPNR: {b['id']}\n{b['source']} to {b['destination']}\n"
            f"Departs: {tickets.when(b['departs'])}\nSeats: {', '.join(b['seats'])}")
    return send_email(cfg, b["contact_email"], f"RouteMate ticket {b['id']}", body,
                      (f"{b['id']}.pdf", tickets.pdf(cfg, b)))


def voice_call(cfg, to, message):
    if not (cfg["TWILIO_ACCOUNT_SID"] and cfg["TWILIO_AUTH_TOKEN"] and cfg["TWILIO_FROM_NUMBER"]):
        return "not_configured"
    try:
        r = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{cfg['TWILIO_ACCOUNT_SID']}/Calls.json",
            auth=(cfg["TWILIO_ACCOUNT_SID"], cfg["TWILIO_AUTH_TOKEN"]), timeout=15,
            data={"To": to, "From": cfg["TWILIO_FROM_NUMBER"],
                  "Twiml": f"<Response><Say>{escape(message)}</Say></Response>"})
        r.raise_for_status()
        return "sent"
    except requests.RequestException:
        log.exception("Voice call failed")
        return "failed"
