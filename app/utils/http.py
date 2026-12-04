"""JSON response helpers, ownership checks and request parsing."""
from __future__ import annotations

from functools import wraps

from flask import abort, jsonify, request
from flask_login import current_user

from ..extensions import db
from .errors import ValidationError


def ok(data=None, status: int = 200, **extra):
    payload = {"ok": True, "data": data}
    payload.update(extra)
    return jsonify(payload), status


def fail(message: str, status: int = 400, field: str | None = None):
    return jsonify({"ok": False, "error": message, "field": field}), status


def json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Expected a JSON object body.")
    return data


def get_owned(model, obj_id: int, owner_attr: str = "user_id"):
    """Fetch by primary key; 404 if missing, 404 (not 403) if owned by someone else to avoid ID probing."""
    obj = db.session.get(model, obj_id)
    if obj is None:
        abort(404)
    if getattr(obj, owner_attr) != current_user.id and not current_user.is_admin:
        abort(404)
    return obj


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(401)
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def int_arg(name: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(request.args.get(name, default))))
    except (TypeError, ValueError):
        return default
