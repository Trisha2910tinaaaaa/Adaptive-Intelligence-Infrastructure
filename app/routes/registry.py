from flask import Blueprint, render_template
from flask_login import current_user, login_required

from ..engine.plugins import EXECUTORS
from ..extensions import db
from ..models import CacheEntry, Capability, IntentExample, Plugin, RoutingStat, log_activity
from ..services.runtime import get_optimizer, llm_status
from ..utils.errors import ValidationError
from ..utils.http import admin_required, json_body, ok

bp = Blueprint("registry", __name__)


@bp.get("/registry")
@login_required
def index():
    capabilities = Capability.query.order_by(Capability.tier, Capability.name).all()
    stats = RoutingStat.query.join(Capability).order_by(RoutingStat.runs.desc()).limit(60).all()
    intent_counts = (db.session.query(IntentExample.intent, IntentExample.source, db.func.count(IntentExample.id))
                     .group_by(IntentExample.intent, IntentExample.source).all())
    intents = {}
    for intent, source, n in intent_counts:
        intents.setdefault(intent, {"seed": 0, "feedback": 0})[source] = n
    return render_template("pages/registry.html", capabilities=capabilities,
                           meta={k: e.meta() for k, e in EXECUTORS.items()}, plugins=Plugin.query.order_by(Plugin.name).all(),
                           stats=stats, intents=dict(sorted(intents.items())), cache_count=CacheEntry.query.count(),
                           llm=llm_status(), optimizer=get_optimizer().status)


def _number(data, key, lo, hi):
    try:
        v = float(data[key])
    except (TypeError, ValueError):
        raise ValidationError(f"{key.replace('_', ' ')} must be a number.", field=key) from None
    if not lo <= v <= hi:
        raise ValidationError(f"{key.replace('_', ' ')} must be between {lo:g} and {hi:g}.", field=key)
    return v


@bp.patch("/api/capabilities/<int:cap_id>")
@login_required
@admin_required
def api_update_capability(cap_id):
    cap = db.session.get(Capability, cap_id)
    if cap is None:
        raise ValidationError("Capability not found.", status=404)
    data = json_body()
    if "enabled" in data:
        cap.enabled = bool(data["enabled"])
    for key, hi in (("cost_per_call", 100.0), ("cost_per_1k_input", 100.0), ("cost_per_1k_output", 100.0),
                    ("est_latency_ms", 600000.0)):
        if key in data:
            setattr(cap, key, _number(data, key, 0, hi))
    log_activity(current_user.id, "settings", f"Updated capability '{cap.name}'", "/registry")
    db.session.commit()
    return ok(cap.to_dict())


@bp.patch("/api/plugins/<int:plugin_id>")
@login_required
@admin_required
def api_update_plugin(plugin_id):
    plugin = db.session.get(Plugin, plugin_id)
    if plugin is None:
        raise ValidationError("Plugin not found.", status=404)
    data = json_body()
    if "enabled" in data:
        plugin.enabled = bool(data["enabled"])
    if "keywords" in data:
        raw = data["keywords"] if isinstance(data["keywords"], list) else str(data["keywords"]).split(",")
        plugin.keywords = sorted({str(k).strip().lower()[:40] for k in raw if str(k).strip()})[:200]
    log_activity(current_user.id, "settings", f"Updated plugin '{plugin.name}'", "/registry")
    db.session.commit()
    return ok(plugin.to_dict())


@bp.delete("/api/routing-stats")
@login_required
@admin_required
def api_reset_stats():
    n = RoutingStat.query.delete()
    log_activity(current_user.id, "settings", f"Reset feedback store ({n} statistics)", "/registry")
    db.session.commit()
    return ok({"deleted": n})


@bp.delete("/api/cache")
@login_required
@admin_required
def api_clear_cache():
    n = CacheEntry.query.delete()
    log_activity(current_user.id, "settings", f"Cleared result cache ({n} entries)", "/registry")
    db.session.commit()
    return ok({"deleted": n})
