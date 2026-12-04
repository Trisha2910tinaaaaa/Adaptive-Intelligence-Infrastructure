from ..extensions import db
from .base import utcnow


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    kind = db.Column(db.String(40), nullable=False)        # task | dataset | experiment | approval | settings | auth
    message = db.Column(db.String(300), nullable=False)
    link = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    user = db.relationship("User")

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "message": self.message, "link": self.link,
                "user": self.user.name if self.user else "System", "created_at": self.created_at.isoformat()}


def log_activity(user_id, kind: str, message: str, link: str | None = None) -> None:
    db.session.add(ActivityLog(user_id=user_id, kind=kind, message=message[:300], link=link))
