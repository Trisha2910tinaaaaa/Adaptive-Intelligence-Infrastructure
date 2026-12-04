from itertools import groupby

from flask import Blueprint, render_template
from flask_login import current_user, login_required, logout_user

from ..extensions import db
from ..models import ROLES, Setting, User, log_activity
from ..services.runtime import get_optimizer, llm_status
from ..services.settings_service import update_settings
from ..utils.errors import ValidationError
from ..utils.http import admin_required, json_body, ok
from ..utils.validation import validate_email_address, validate_name, validate_password

bp = Blueprint("settings", __name__)


@bp.get("/settings")
@login_required
def index():
    groups = []
    if current_user.is_admin:
        rows = Setting.query.order_by(Setting.group, Setting.id).all()
        groups = [(g, list(items)) for g, items in groupby(rows, key=lambda s: s.group)]
    users = User.query.order_by(User.created_at).all() if current_user.is_admin else []
    return render_template("pages/settings.html", groups=groups, users=users, roles=ROLES, llm=llm_status(),
                           optimizer=get_optimizer().status)


@bp.put("/api/settings")
@login_required
@admin_required
def api_update_settings():
    data = json_body()
    try:
        keys = update_settings(data)
    except ValueError as exc:
        raise ValidationError(str(exc)) from None
    log_activity(current_user.id, "settings", f"Updated {len(keys)} router/evaluator setting(s)", "/settings")
    db.session.commit()
    return ok({s.key: s.value for s in Setting.query.filter(Setting.key.in_(keys)).all()})


@bp.patch("/api/profile")
@login_required
def api_profile():
    data = json_body()
    if "name" in data:
        current_user.name = validate_name(data["name"])
    if "email" in data:
        email = validate_email_address(data["email"])
        clash = User.query.filter(User.email == email, User.id != current_user.id).first()
        if clash:
            raise ValidationError("That email is already in use.", field="email", status=409)
        current_user.email = email
    db.session.commit()
    return ok(current_user.to_dict())


@bp.put("/api/profile/password")
@login_required
def api_password():
    data = json_body()
    if not current_user.check_password(data.get("current", "")):
        raise ValidationError("Current password is incorrect.", field="current")
    validate_password(data.get("new", ""), field="new")
    if data.get("new") != data.get("confirm"):
        raise ValidationError("Passwords do not match.", field="confirm")
    current_user.set_password(data["new"])
    log_activity(current_user.id, "auth", "Changed password")
    db.session.commit()
    return ok({"changed": True})


def _target_user(user_id) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        raise ValidationError("User not found.", status=404)
    if user.id == current_user.id:
        raise ValidationError("You cannot change your own role or status here.", status=409)
    return user


@bp.patch("/api/users/<int:user_id>")
@login_required
@admin_required
def api_update_user(user_id):
    user = _target_user(user_id)
    data = json_body()
    if "role" in data:
        if data["role"] not in ROLES:
            raise ValidationError("Unknown role.", field="role")
        user.role = data["role"]
    if "active" in data:
        user.is_active_account = bool(data["active"])
    log_activity(current_user.id, "settings", f"Updated user {user.email}")
    db.session.commit()
    return ok(user.to_dict())


@bp.delete("/api/users/<int:user_id>")
@login_required
@admin_required
def api_delete_user(user_id):
    user = _target_user(user_id)
    log_activity(current_user.id, "settings", f"Deleted user {user.email}")
    db.session.delete(user)
    db.session.commit()
    return ok({"deleted": user_id})


@bp.delete("/api/profile")
@login_required
def api_delete_self():
    data = json_body()
    if not current_user.check_password(data.get("password", "")):
        raise ValidationError("Password is incorrect.", field="password")
    if current_user.is_admin and User.query.filter_by(role="admin").count() == 1 and User.query.count() > 1:
        raise ValidationError("Promote another administrator before deleting the only admin account.", status=409)
    user = db.session.get(User, current_user.id)
    logout_user()
    db.session.delete(user)
    db.session.commit()
    return ok({"deleted": True})
