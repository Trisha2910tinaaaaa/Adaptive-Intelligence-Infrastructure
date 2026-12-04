from urllib.parse import urlsplit

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User, log_activity
from ..utils.errors import ValidationError
from ..utils.validation import validate_email_address, validate_registration

bp = Blueprint("auth", __name__)


def _safe_next(target: str | None) -> str:
    if target and not urlsplit(target).netloc and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("dashboard.index")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    errors, form = {}, {"email": ""}
    if request.method == "POST":
        form["email"] = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        try:
            email = validate_email_address(form["email"])
            user = User.query.filter_by(email=email).first()
            if not user or not user.check_password(password):
                raise ValidationError("Incorrect email or password.", field="password")
            if not user.is_active_account:
                raise ValidationError("This account has been deactivated by an administrator.", field="email")
        except ValidationError as err:
            errors[err.field or "form"] = err.message
        else:
            login_user(user, remember=bool(request.form.get("remember")))
            log_activity(user.id, "auth", f"{user.name} signed in")
            db.session.commit()
            return redirect(_safe_next(request.args.get("next")))
    return render_template("pages/auth/login.html", errors=errors, form=form), 400 if errors else 200


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    errors, form = {}, {"name": "", "email": ""}
    if request.method == "POST":
        form = {"name": request.form.get("name", "").strip(), "email": request.form.get("email", "").strip()}
        password, confirm = request.form.get("password", ""), request.form.get("confirm", "")
        try:
            clean = validate_registration(form["name"], form["email"], password)
            if password != confirm:
                raise ValidationError("Passwords do not match.", field="confirm")
            if User.query.filter_by(email=clean["email"]).first():
                raise ValidationError("An account with this email already exists.", field="email")
        except ValidationError as err:
            errors[err.field or "form"] = err.message
        else:
            # The first account on a fresh installation becomes the administrator.
            role = "admin" if User.query.count() == 0 else "researcher"
            user = User(name=clean["name"], email=clean["email"], role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
            log_activity(user.id, "auth", f"{user.name} created an account ({role})")
            db.session.commit()
            login_user(user)
            flash(f"Welcome, {user.name.split()[0]}! " + ("You are the administrator of this installation." if role == "admin" else ""), "success")
            return redirect(url_for("dashboard.index"))
    return render_template("pages/auth/register.html", errors=errors, form=form), 400 if errors else 200


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
