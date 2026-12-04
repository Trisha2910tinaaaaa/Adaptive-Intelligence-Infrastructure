from flask import Blueprint, Response, render_template, request
from flask_login import current_user, login_required

from ..extensions import db
from ..models import OptimizationBatch, PromptOptimization
from ..services import report_service
from ..services.optimizer_service import optimize_prompt, run_batch
from ..services.runtime import get_optimizer, llm_status
from ..utils.http import get_owned, int_arg, json_body, ok

bp = Blueprint("optimizer", __name__)


@bp.get("/optimizer")
@login_required
def index():
    history = (PromptOptimization.query.filter_by(user_id=current_user.id)
               .order_by(PromptOptimization.created_at.desc()).limit(20).all())
    batches = (OptimizationBatch.query.filter_by(user_id=current_user.id)
               .order_by(OptimizationBatch.created_at.desc()).limit(10).all())
    return render_template("pages/optimizer.html", history=history, batches=batches,
                           optimizer=get_optimizer().status, llm=llm_status())


@bp.post("/api/optimizer/optimize")
@login_required
def api_optimize():
    data = json_body()
    rec = optimize_prompt(current_user, data.get("prompt", ""), bool(data.get("check_consistency")))
    return ok(rec.to_dict(), status=201)


@bp.get("/api/optimizer/history")
@login_required
def api_history():
    limit = int_arg("limit", 20, 1, 100)
    rows = (PromptOptimization.query.filter_by(user_id=current_user.id)
            .order_by(PromptOptimization.created_at.desc()).limit(limit).all())
    return ok([r.to_dict() for r in rows])


@bp.delete("/api/optimizer/<int:rec_id>")
@login_required
def api_delete(rec_id):
    rec = get_owned(PromptOptimization, rec_id)
    db.session.delete(rec)
    db.session.commit()
    return ok({"deleted": rec_id})


@bp.post("/api/optimizer/batch")
@login_required
def api_batch():
    batch = run_batch(current_user, request.files.get("file"))
    return ok(batch.to_dict(), status=201)


@bp.get("/api/optimizer/batches/<int:batch_id>")
@login_required
def api_batch_get(batch_id):
    return ok(get_owned(OptimizationBatch, batch_id).to_dict(with_rows=True))


@bp.delete("/api/optimizer/batches/<int:batch_id>")
@login_required
def api_batch_delete(batch_id):
    batch = get_owned(OptimizationBatch, batch_id)
    db.session.delete(batch)
    db.session.commit()
    return ok({"deleted": batch_id})


@bp.get("/optimizer/batches/<int:batch_id>.csv")
@login_required
def batch_csv(batch_id):
    batch = get_owned(OptimizationBatch, batch_id)
    return Response(report_service.batch_csv(batch), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=optimizer-batch-{batch.id}.csv"})


@bp.get("/optimizer/sample.csv")
@login_required
def sample_csv():
    """Format example only (three illustrative rows), not a dataset."""
    body = ("verbose,concise,domain\n"
            "\"Hi! Could you please write me a short poem about the ocean at night? Thanks so much!\","
            "\"Write a short poem about the ocean at night.\",Creative Writing\n"
            "\"I was wondering if you could help me understand how binary search works, I have an exam tomorrow.\","
            "\"Explain how binary search works.\",General Q&A\n"
            "\"So basically I need a Python function that reverses a string, can you write it for me please?\","
            "\"Write a Python function that reverses a string.\",Coding\n")
    return Response(body, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=optimizer-format-example.csv"})
