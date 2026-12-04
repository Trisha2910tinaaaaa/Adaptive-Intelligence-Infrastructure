"""Jinja filters and global context (navigation, system status)."""
from __future__ import annotations

from datetime import datetime

from flask import request, url_for
from flask_login import current_user

from ..models import TIER_NAMES, ApprovalRequest

NAV = [
    ("Workspace", [("dashboard.index", "Dashboard", "grid"), ("tasks.console", "Run a task", "play"),
                   ("tasks.index", "Task history", "list")]),
    ("Research", [("optimizer.index", "Prompt optimizer", "spark"), ("experiments.index", "Experiments", "flask"),
                  ("datasets.index", "Datasets", "database")]),
    ("System", [("registry.index", "Capability registry", "layers"), ("approvals.index", "Approvals", "shield"),
                ("settings.index", "Settings", "sliders")]),
]


def register_template_helpers(app):
    @app.template_filter("tier_name")
    def tier_name(tier):
        return TIER_NAMES.get(tier, "-") if tier is not None else "-"

    @app.template_filter("ago")
    def ago(dt: datetime | None):
        if dt is None:
            return "-"
        secs = int((datetime.utcnow() - dt).total_seconds())
        for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
            if secs >= size:
                return f"{secs // size}{unit} ago"
        return "just now"

    @app.template_filter("num")
    def num(value, digits: int = 0):
        if value is None:
            return "-"
        return f"{value:,.{digits}f}"

    @app.template_filter("pct")
    def pct(value, digits: int = 0):
        return "-" if value is None else f"{value * 100:.{digits}f}%"

    @app.template_filter("bytes")
    def human_bytes(n):
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024:
                return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
            n /= 1024
        return f"{n:.1f} TB"

    @app.context_processor
    def inject_globals():
        ctx = {"nav_sections": NAV, "endpoint": request.endpoint or "", "tier_names": TIER_NAMES}
        if current_user.is_authenticated and current_user.is_admin:
            ctx["pending_approvals"] = ApprovalRequest.query.filter_by(status="pending").count()
        else:
            ctx["pending_approvals"] = 0
        ctx["static_v"] = app.config.get("ASSET_VERSION", "1")
        ctx["asset"] = lambda path: url_for("static", filename=path, v=ctx["static_v"])
        return ctx
