from ..extensions import db
from .base import TimestampMixin


class Dataset(TimestampMixin, db.Model):
    __tablename__ = "datasets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(160), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(64), unique=True, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    n_rows = db.Column(db.Integer, nullable=False)
    n_cols = db.Column(db.Integer, nullable=False)
    columns = db.Column(db.JSON, nullable=False)       # [{name, dtype, missing, unique}]
    description = db.Column(db.Text, nullable=False, default="")

    user = db.relationship("User")

    __table_args__ = (db.UniqueConstraint("user_id", "sha256", name="uq_dataset_user_hash"),)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "original_name": self.original_name,
                "size_bytes": self.size_bytes, "n_rows": self.n_rows, "n_cols": self.n_cols,
                "columns": self.columns, "description": self.description,
                "created_at": self.created_at.isoformat()}
