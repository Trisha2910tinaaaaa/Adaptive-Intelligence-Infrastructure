"""Adaptive Intelligence Infrastructure - Flask application factory."""
from __future__ import annotations

import logging
import os
import secrets
from logging.handlers import RotatingFileHandler
from pathlib import Path

import click
from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.exceptions import HTTPException

from config import CONFIGS
from .extensions import csrf, db, login_manager
from .utils.errors import ValidationError


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_connection, _record):
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


def _secret_key(app: Flask) -> str:
    """Use SECRET_KEY from the environment; in development, persist a generated key in instance/."""
    if app.config.get("SECRET_KEY"):
        return app.config["SECRET_KEY"]
    if not app.debug and not app.testing:
        raise RuntimeError("SECRET_KEY must be set in the environment for production.")
    key_file = Path(app.instance_path) / ".dev_secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="utf-8")
    return key_file.read_text(encoding="utf-8").strip()


def _configure_logging(app: Flask) -> None:
    level = getattr(logging, app.config.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    root = logging.getLogger("app")
    root.setLevel(level)
    if not app.testing and not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        try:
            log_dir = Path(app.instance_path) / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(log_dir / "aii.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        except OSError:
            handler = logging.StreamHandler()
        handler.setFormatter(fmt)
        root.addHandler(handler)


def _wants_json() -> bool:
    return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"


@login_manager.unauthorized_handler
def _unauthorized():
    from flask import redirect, url_for
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    return redirect(url_for("auth.login", next=request.full_path))


def _register_errors(app: Flask) -> None:
    @app.errorhandler(ValidationError)
    def _validation(err: ValidationError):
        if _wants_json():
            return jsonify({"ok": False, "error": err.message, "field": err.field}), err.status
        return render_template("pages/errors/error.html", code=err.status, title="Something needs fixing",
                               message=err.message), err.status

    @app.errorhandler(CSRFError)
    def _csrf(err):
        msg = "Your session form token expired. Refresh the page and try again."
        if _wants_json():
            return jsonify({"ok": False, "error": msg}), 400
        return render_template("pages/errors/error.html", code=400, title="Session expired", message=msg), 400

    @app.errorhandler(HTTPException)
    def _http(err: HTTPException):
        messages = {401: ("Sign in required", "Please sign in to continue."),
                    403: ("Access denied", "You do not have permission to view this page."),
                    404: ("Page not found", "The page or record you requested does not exist."),
                    405: ("Method not allowed", "This action is not supported here."),
                    413: ("File too large", "The upload exceeds the maximum allowed size.")}
        title, message = messages.get(err.code, (err.name, err.description))
        if _wants_json():
            return jsonify({"ok": False, "error": message}), err.code
        if err.code == 401:
            from flask import redirect, url_for
            return redirect(url_for("auth.login", next=request.full_path))
        return render_template("pages/errors/error.html", code=err.code, title=title, message=message), err.code

    @app.errorhandler(Exception)
    def _unhandled(err: Exception):
        logging.getLogger("app").exception("Unhandled error on %s %s", request.method, request.path)
        db.session.rollback()
        msg = "An unexpected error occurred. It has been logged."
        if _wants_json():
            return jsonify({"ok": False, "error": msg}), 500
        return render_template("pages/errors/error.html", code=500, title="Server error", message=msg), 500


def _register_security_headers(app: Flask) -> None:
    csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
           "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; "
           "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("Content-Security-Policy", csp)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp


def _register_cli(app: Flask) -> None:
    @app.cli.command("create-admin")
    @click.option("--name", prompt=True)
    @click.option("--email", prompt=True)
    @click.password_option()
    def create_admin(name, email, password):
        """Create an administrator account."""
        from .models import User
        from .utils.validation import validate_registration
        clean = validate_registration(name, email, password)
        if User.query.filter_by(email=clean["email"]).first():
            raise click.ClickException("A user with that email already exists.")
        user = User(name=clean["name"], email=clean["email"], role="admin")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Admin {clean['email']} created.")

    @app.cli.command("seed")
    def seed():
        """(Re)seed reference data: plugins, capabilities, settings and intent examples."""
        from .services.seed import seed_reference_data
        seed_reference_data()
        click.echo("Reference data seeded.")


def create_app(config_name: str = "development") -> Flask:
    app = Flask(__name__, instance_path=str(Path(__file__).resolve().parent.parent / "instance"))
    app.config.from_object(CONFIGS[config_name])
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    app.config["SECRET_KEY"] = _secret_key(app)
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
        app.config.setdefault("SQLALCHEMY_ENGINE_OPTIONS", {"connect_args": {"timeout": 30}})

    _configure_logging(app)
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from .routes import register_blueprints
    register_blueprints(app)
    _register_errors(app)
    _register_security_headers(app)
    _register_cli(app)

    from .utils.template_helpers import register_template_helpers
    register_template_helpers(app)

    with app.app_context():
        from . import models  # noqa: F401  (register tables)
        db.create_all()
        from .services.experiment_service import mark_interrupted
        from .services.seed import seed_reference_data
        seed_reference_data()
        if not app.testing:
            mark_interrupted()

    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    return app
