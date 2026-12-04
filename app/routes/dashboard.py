from flask import Blueprint, render_template
from flask_login import current_user, login_required

from ..services.dashboard_service import dashboard_metrics
from ..services.runtime import get_optimizer, llm_status
from ..utils.http import ok

bp = Blueprint("dashboard", __name__)


@bp.get("/dashboard")
@login_required
def index():
    return render_template("pages/dashboard.html", metrics=dashboard_metrics(current_user),
                           llm=llm_status(), optimizer=get_optimizer().status)


@bp.get("/api/dashboard")
@login_required
def api_metrics():
    return ok(dashboard_metrics(current_user))
