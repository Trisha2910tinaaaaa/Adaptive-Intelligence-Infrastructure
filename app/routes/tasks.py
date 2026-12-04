import json

from flask import Blueprint, Response, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..engine.decomposer import Decomposer
from ..engine.dag import WorkflowDAG
from ..extensions import db
from ..models import POLICIES, Dataset, IntentExample, Subtask, Task, log_activity
from ..services import report_service
from ..services.pipeline import correct_intent, run_task, submit_feedback
from ..services.runtime import get_analyzer, llm_status
from ..services.settings_service import get_settings
from ..utils.errors import ValidationError
from ..utils.http import get_owned, int_arg, json_body, ok

bp = Blueprint("tasks", __name__)
STATUSES = ("pending", "running", "awaiting_approval", "completed", "failed")


def _scope():
    q = Task.query
    return q if current_user.is_admin else q.filter(Task.user_id == current_user.id)


def _filtered():
    q = _scope()
    args = request.args
    if not args.get("include_experiments"):
        q = q.filter(Task.experiment_run_id.is_(None))
    term = (args.get("q") or "").strip()
    if term:
        like = f"%{term[:100]}%"
        q = q.filter(or_(Task.title.ilike(like), Task.input_text.ilike(like), Task.intent.ilike(like)))
    if args.get("status") in STATUSES:
        q = q.filter(Task.status == args["status"])
    if args.get("policy") in POLICIES:
        q = q.filter(Task.policy == args["policy"])
    if args.get("domain"):
        q = q.filter(Task.domain == args["domain"][:60])
    sort = args.get("sort", "newest")
    order = {"oldest": Task.created_at.asc(), "slowest": Task.total_latency_ms.desc(),
             "costliest": Task.total_cost.desc()}.get(sort, Task.created_at.desc())
    return q.order_by(order)


def _dataset_for(dataset_id):
    if not dataset_id:
        return None
    try:
        return get_owned(Dataset, int(dataset_id))
    except (TypeError, ValueError):
        raise ValidationError("Invalid dataset.", field="dataset_id") from None


def _intents() -> list[str]:
    return sorted({r.intent for r in IntentExample.query.with_entities(IntentExample.intent).distinct()})


# ------------------------------------------------------------------------------------------- pages
@bp.get("/run")
@login_required
def console():
    datasets = Dataset.query.filter_by(user_id=current_user.id).order_by(Dataset.created_at.desc()).all()
    return render_template("pages/run.html", datasets=datasets, llm=llm_status(),
                           preselect=request.args.get("dataset", type=int), prefill=request.args.get("q", "")[:2000])


@bp.get("/tasks")
@login_required
def index():
    page = int_arg("page", 1, 1, 10_000)
    pagination = _filtered().paginate(page=page, per_page=15, error_out=False)
    domains = [d for (d,) in _scope().with_entities(Task.domain).distinct() if d]
    return render_template("pages/tasks/list.html", pagination=pagination, tasks=pagination.items,
                           domains=sorted(domains), statuses=STATUSES, policies=POLICIES, args=request.args)


@bp.get("/tasks/export.csv")
@login_required
def export_csv():
    data = report_service.tasks_csv(_filtered().limit(5000).all())
    return Response(data, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=aii-tasks.csv"})


@bp.get("/tasks/<int:task_id>")
@login_required
def detail(task_id):
    task = get_owned(Task, task_id)
    return render_template("pages/tasks/detail.html", task=task, task_json=task.to_dict(detail=True),
                           dag=_dag_dict(task), intents=_intents())


def _dag_dict(task):
    from ..engine.types import SubtaskSpec
    specs = [SubtaskSpec(s.node_key, s.description, s.intent, s.intent_confidence, s.complexity, s.depends_on or [])
             for s in task.subtasks]
    try:
        return WorkflowDAG(specs).to_dict()
    except ValueError:
        return {"nodes": [s.key for s in specs], "edges": [], "levels": [[s.key for s in specs]]}


@bp.get("/tasks/<int:task_id>/report.pdf")
@login_required
def report(task_id):
    task = get_owned(Task, task_id)
    return Response(report_service.task_report_pdf(task), mimetype="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=aii-task-{task.id}.pdf"})


# --------------------------------------------------------------------------------------------- API
@bp.post("/api/analyze")
@login_required
def api_analyze():
    """Preview the analysis + decomposition without executing anything."""
    data = json_body()
    text = (data.get("input_text") or "").strip()
    if len(text) < 3:
        raise ValidationError("Describe the task in at least a few words.", field="input_text")
    dataset = _dataset_for(data.get("dataset_id"))
    analyzer = get_analyzer()
    cols = [c["name"] for c in dataset.columns] if dataset else []
    plan = Decomposer(analyzer, int(get_settings()["max_subtasks"])).plan(text[:8000], dataset is not None, cols)
    analysis = analyzer.analyze(text[:8000], dataset is not None)
    return ok({"analysis": analysis, "notes": plan.notes, "dag": WorkflowDAG(plan.subtasks).to_dict(),
               "subtasks": [{"key": s.key, "text": s.text, "intent": s.intent, "intent_confidence": s.intent_confidence,
                             "complexity": s.complexity, "depends_on": s.depends_on} for s in plan.subtasks]})


@bp.post("/api/tasks")
@login_required
def api_create():
    data = json_body()
    options = data.get("options") if isinstance(data.get("options"), dict) else {}
    task = run_task(current_user, data.get("input_text", ""), _dataset_for(data.get("dataset_id")),
                    data.get("policy", "adaptive"), options, data.get("title"))
    return ok(task.to_dict(detail=True), status=201)


@bp.get("/api/tasks")
@login_required
def api_list():
    page = int_arg("page", 1, 1, 10_000)
    per_page = int_arg("per_page", 20, 1, 100)
    p = _filtered().paginate(page=page, per_page=per_page, error_out=False)
    return ok([t.to_dict() for t in p.items], page=p.page, pages=p.pages, total=p.total)


@bp.get("/api/tasks/<int:task_id>")
@login_required
def api_get(task_id):
    return ok(get_owned(Task, task_id).to_dict(detail=True))


@bp.post("/api/tasks/<int:task_id>/rerun")
@login_required
def api_rerun(task_id):
    task = get_owned(Task, task_id)
    data = request.get_json(silent=True) or {}
    policy = data.get("policy", task.policy)
    options = {k: v for k, v in (task.options or {}).items() if k != "notes"}
    new = run_task(current_user, task.input_text, task.dataset, policy, options, task.title)
    return ok(new.to_dict(), status=201)


@bp.delete("/api/tasks/<int:task_id>")
@login_required
def api_delete(task_id):
    task = get_owned(Task, task_id)
    if task.experiment_run_id:
        raise ValidationError("Experiment runs are deleted with their experiment.", status=409)
    log_activity(current_user.id, "task", f"Deleted task #{task.id}")
    db.session.delete(task)
    db.session.commit()
    return ok({"deleted": task_id})


def _owned_subtask(subtask_id) -> Subtask:
    st = db.session.get(Subtask, subtask_id)
    if st is None:
        raise ValidationError("Subtask not found.", status=404)
    get_owned(Task, st.task_id)
    return st


@bp.post("/api/subtasks/<int:subtask_id>/feedback")
@login_required
def api_feedback(subtask_id):
    data = json_body()
    try:
        value = int(data.get("value"))
    except (TypeError, ValueError):
        raise ValidationError("Feedback must be +1 or -1.", field="value") from None
    st = _owned_subtask(subtask_id)
    submit_feedback(st, value, current_user)
    return ok({"subtask_id": st.id, "user_feedback": st.user_feedback})


@bp.post("/api/subtasks/<int:subtask_id>/intent")
@login_required
def api_correct_intent(subtask_id):
    data = json_body()
    st = _owned_subtask(subtask_id)
    correct_intent(st, (data.get("intent") or "").strip(), current_user, set(_intents()))
    return ok({"subtask_id": st.id, "intent": data.get("intent")})


@bp.app_template_filter("pretty_json")
def pretty_json(value):
    return json.dumps(value, indent=2, default=str)
