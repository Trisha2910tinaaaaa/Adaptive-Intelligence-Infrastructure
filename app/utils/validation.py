"""Server-side validation for account forms (mirrored client-side in static/js/forms.js)."""
from __future__ import annotations

import re

from email_validator import EmailNotValidError, validate_email

from .errors import ValidationError

NAME_RE = re.compile(r"^[\w .'\-]{2,120}$", re.UNICODE)


def validate_email_address(email: str) -> str:
    try:
        return validate_email((email or "").strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise ValidationError("Enter a valid email address.", field="email") from None


def validate_password(password: str, field: str = "password") -> None:
    if len(password or "") < 8:
        raise ValidationError("Password must be at least 8 characters.", field=field)
    if len(password) > 128:
        raise ValidationError("Password must be at most 128 characters.", field=field)
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ValidationError("Password must contain at least one letter and one number.", field=field)


def validate_name(name: str) -> str:
    name = (name or "").strip()
    if not NAME_RE.match(name):
        raise ValidationError("Enter your name (2-120 letters).", field="name")
    return name


def validate_registration(name: str, email: str, password: str) -> dict:
    clean = {"name": validate_name(name), "email": validate_email_address(email)}
    validate_password(password)
    return clean
