from flask import Blueprint, Response, render_template
from flask_login import current_user, login_required

from ..extensions import db
from ..models import VARIANTS, Dataset, Experiment, Task, log_activity
from ..services import report_service
from ..services.experiment_service import create_experiment, start_experiment, update_experiment
from ..services.runtime import llm_status
from ..utils.errors import ValidationError
from ..utils.http import get_owned, json_body, ok

bp = Blueprint("experiments", __name__)


def _scope():
    q = Experiment.query
    return q if current_user.is_admin else q.filter(Experiment.user_id == current_user.id)


@bp.get("/experiments")
@login_required
def index():
    return render_template("pages/experiments/list.html",
                           experiments=_scope().order_by(Experiment.created_at.desc()).all(), variants=VARIANTS)


def _form(exp=None):
    datasets = Dataset.query.filter_by(user_id=current_user.id).order_by(Dataset.name).all()
    return render_template("pages/experiments/form.html", exp=exp, variants=VARIANTS, llm=llm_status(),
                           datasets=[{"id": d.id, "name": d.name} for d in datasets],
                           initial=exp.to_dict() if exp else None)


@bp.get("/experiments/new")
@login_required
def new():
    return _form()


@bp.get("/experiments/<int:exp_id>/edit")
@login_required
def edit(exp_id):
    return _form(get_owned(Experiment, exp_id))


@bp.get("/experiments/<int:exp_id>")
@login_required
def detail(exp_id):
    exp = get_owned(Experiment, exp_id)
    run_task_ids = {r.id: (r.metrics or {}).get("task_id") for r in exp.runs}
    return render_template("pages/experiments/detail.html", exp=exp, variants=VARIANTS, exp_json=exp.to_dict(),
                           runs=exp.runs, run_task_ids=run_task_ids)


@bp.get("/experiments/<int:exp_id>/report.pdf")
@login_required
def report(exp_id):
    exp = get_owned(Experiment, exp_id)
    return Response(report_service.experiment_report_pdf(exp), mimetype="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=aii-experiment-{exp.id}.pdf"})


@bp.get("/experiments/<int:exp_id>/runs.csv")
@login_required
def runs_csv(exp_id):
    exp = get_owned(Experiment, exp_id)
    return Response(report_service.experiment_runs_csv(exp), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=aii-experiment-{exp.id}-runs.csv"})


@bp.post("/api/experiments")
@login_required
def api_create():
    exp = create_experiment(current_user, json_body())
    return ok(exp.to_dict(), status=201)


@bp.put("/api/experiments/<int:exp_id>")
@login_required
def api_update(exp_id):
    exp = update_experiment(get_owned(Experiment, exp_id), current_user, json_body())
    return ok(exp.to_dict())


@bp.get("/api/experiments/<int:exp_id>")
@login_required
def api_get(exp_id):
    return ok(get_owned(Experiment, exp_id).to_dict())


@bp.post("/api/experiments/<int:exp_id>/run")
@login_required
def api_run(exp_id):
    exp = get_owned(Experiment, exp_id)
    start_experiment(exp)
    exp = db.session.get(Experiment, exp_id)
    return ok(exp.to_dict(), status=202)


@bp.delete("/api/experiments/<int:exp_id>")
@login_required
def api_delete(exp_id):
    exp = get_owned(Experiment, exp_id)
    if exp.status == "running":
        raise ValidationError("Wait for the experiment to finish before deleting it.", status=409)
    run_ids = [r.id for r in exp.runs]
    if run_ids:
        for t in Task.query.filter(Task.experiment_run_id.in_(run_ids)).all():
            db.session.delete(t)
    log_activity(current_user.id, "experiment", f"Deleted experiment '{exp.name}'")
    db.session.delete(exp)
    db.session.commit()
    return ok({"deleted": exp_id})
