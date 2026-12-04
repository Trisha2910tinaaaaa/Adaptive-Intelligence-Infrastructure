from flask import Blueprint, render_template, request
from flask_login import current_user, login_required

from ..extensions import db
from ..models import ApprovalRequest, Subtask, Task
from ..services.pipeline import review_approval
from ..utils.errors import ValidationError
from ..utils.http import admin_required, json_body, ok

bp = Blueprint("approvals", __name__)


def _scope():
    q = ApprovalRequest.query.join(Subtask).join(Task)
    return q if current_user.is_admin else q.filter(Task.user_id == current_user.id)


@bp.get("/approvals")
@login_required
def index():
    status = request.args.get("status", "pending")
    q = _scope()
    if status in ("pending", "approved", "rejected"):
        q = q.filter(ApprovalRequest.status == status)
    return render_template("pages/approvals.html", approvals=q.order_by(ApprovalRequest.created_at.desc()).limit(100).all(),
                           status=status)


@bp.patch("/api/approvals/<int:approval_id>")
@login_required
@admin_required
def api_review(approval_id):
    approval = db.session.get(ApprovalRequest, approval_id)
    if approval is None:
        raise ValidationError("Approval request not found.", status=404)
    data = json_body()
    decision = data.get("decision")
    if decision not in ("approve", "reject"):
        raise ValidationError("Decision must be 'approve' or 'reject'.", field="decision")
    task = review_approval(approval, current_user, decision == "approve", str(data.get("note") or ""))
    return ok({"approval": approval.to_dict(), "task": task.to_dict()})
