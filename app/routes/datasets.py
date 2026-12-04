from flask import Blueprint, render_template, request
from flask_login import current_user, login_required

from ..engine.plugins.data_tools import profile_frame
from ..extensions import db
from ..models import Dataset, Task
from ..services.dataset_service import delete_dataset, load_dataframe, preview, save_upload
from ..utils.errors import ValidationError
from ..utils.http import get_owned, json_body, ok

bp = Blueprint("datasets", __name__)


@bp.get("/datasets")
@login_required
def index():
    q = (request.args.get("q") or "").strip()
    query = Dataset.query.filter_by(user_id=current_user.id)
    if q:
        query = query.filter(Dataset.name.ilike(f"%{q[:100]}%"))
    datasets = query.order_by(Dataset.created_at.desc()).all()
    return render_template("pages/datasets/list.html", datasets=datasets, q=q)


@bp.get("/datasets/<int:dataset_id>")
@login_required
def detail(dataset_id):
    ds = get_owned(Dataset, dataset_id)
    profile = profile_frame(load_dataframe(ds))
    tasks = Task.query.filter_by(dataset_id=ds.id).order_by(Task.created_at.desc()).limit(10).all()
    return render_template("pages/datasets/detail.html", ds=ds, profile=profile, tasks=tasks, preview=preview(ds, 25))


@bp.post("/api/datasets")
@login_required
def api_upload():
    ds = save_upload(current_user, request.files.get("file"), request.form.get("name", "").strip(),
                     request.form.get("description", "").strip())
    return ok(ds.to_dict(), status=201)


@bp.get("/api/datasets")
@login_required
def api_list():
    rows = Dataset.query.filter_by(user_id=current_user.id).order_by(Dataset.created_at.desc()).all()
    return ok([d.to_dict() for d in rows])


@bp.get("/api/datasets/<int:dataset_id>/preview")
@login_required
def api_preview(dataset_id):
    return ok(preview(get_owned(Dataset, dataset_id)))


@bp.patch("/api/datasets/<int:dataset_id>")
@login_required
def api_update(dataset_id):
    ds = get_owned(Dataset, dataset_id)
    data = json_body()
    if "name" in data:
        name = str(data["name"]).strip()
        if not 1 <= len(name) <= 160:
            raise ValidationError("Name must be 1-160 characters.", field="name")
        ds.name = name
    if "description" in data:
        ds.description = str(data["description"]).strip()[:2000]
    db.session.commit()
    return ok(ds.to_dict())


@bp.delete("/api/datasets/<int:dataset_id>")
@login_required
def api_delete(dataset_id):
    ds = get_owned(Dataset, dataset_id)
    delete_dataset(ds, current_user)
    return ok({"deleted": dataset_id})
