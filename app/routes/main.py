from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user

from ..engine.plugins import EXECUTORS
from ..models import TIER_NAMES
from ..services.runtime import get_optimizer

bp = Blueprint("main", __name__)


LANDING_EXAMPLE = ("Hi! I hope you're doing well. I'm preparing for an interview next week and I was wondering "
                   "if you could please help me understand how a hash map handles collisions? Thanks so much!")


@bp.get("/")
def landing():
    tiers = {t: [e.meta() for e in EXECUTORS.values() if e.tier == t] for t in TIER_NAMES}
    example = get_optimizer().optimize(LANDING_EXAMPLE)   # computed live by this installation
    return render_template("pages/landing.html", tiers=tiers, example=example,
                           capability_count=len(EXECUTORS))


@bp.get("/architecture")
def architecture():
    return render_template("pages/architecture.html")


@bp.get("/app")
def app_home():
    return redirect(url_for("dashboard.index" if current_user.is_authenticated else "auth.login"))
