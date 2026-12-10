import re
from datetime import datetime


class AppError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def text(value, label, max_len=80, required=True):
    value = str(value or "").strip()
    if required and not value:
        raise AppError(f"{label} is required.")
    if len(value) > max_len or any(c in value for c in "<>\r\n"):
        raise AppError(f"{label} is invalid.")
    return value


def number(value, label, low, high):
    try:
        n = int(str(value).strip())
    except ValueError:
        raise AppError(f"{label} must be a whole number.")
    if not low <= n <= high:
        raise AppError(f"{label} must be between {low} and {high}.")
    return n


def phone(value):
    value = re.sub(r"[\s-]", "", str(value or ""))
    if re.fullmatch(r"[6-9]\d{9}", value):
        value = "+91" + value
    if not re.fullmatch(r"\+[1-9]\d{9,14}", value):
        raise AppError("Enter a valid phone number.")
    return value


def email(value):
    value = text(value, "Email", 120)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise AppError("Enter a valid email address.")
    return value


def gender(value):
    if value not in ("male", "female"):
        raise AppError("Select male or female for every passenger.")
    return value


def date(value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        raise AppError("Choose a valid journey date.")


def hhmm(value, label):
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(value or "")):
        raise AppError(f"{label} must be a time like 21:30.")
    return value


def lines(value, label):
    items = [text(x, label) for x in str(value or "").split(",") if x.strip()]
    if not items:
        raise AppError(f"Add at least one {label.lower()}.")
    return items[:15]
