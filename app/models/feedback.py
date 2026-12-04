"""Feedback store (historical routing statistics) and the semantic/result cache."""
from ..extensions import db
from .base import TimestampMixin


class RoutingStat(TimestampMixin, db.Model):
    __tablename__ = "routing_stats"

    id = db.Column(db.Integer, primary_key=True)
    capability_id = db.Column(db.Integer, db.ForeignKey("capabilities.id", ondelete="CASCADE"), nullable=False)
    intent = db.Column(db.String(60), nullable=False)
    runs = db.Column(db.Integer, nullable=False, default=0)
    successes = db.Column(db.Float, nullable=False, default=0.0)
    avg_quality = db.Column(db.Float, nullable=False, default=0.0)
    avg_latency_ms = db.Column(db.Float, nullable=False, default=0.0)

    capability = db.relationship("Capability")

    __table_args__ = (db.UniqueConstraint("capability_id", "intent", name="uq_stat_cap_intent"),)

    @property
    def success_rate(self) -> float:
        """Laplace-smoothed success rate (prior 0.5 with no history)."""
        return (self.successes + 1.0) / (self.runs + 2.0)

    def to_dict(self) -> dict:
        return {"capability": self.capability.key, "tier": self.capability.tier, "intent": self.intent,
                "runs": self.runs, "successes": round(self.successes, 2),
                "success_rate": round(self.success_rate, 4), "avg_quality": round(self.avg_quality, 4),
                "avg_latency_ms": round(self.avg_latency_ms, 2)}


class CacheEntry(TimestampMixin, db.Model):
    __tablename__ = "cache_entries"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(64), unique=True, nullable=False, index=True)
    intent = db.Column(db.String(60), nullable=False, index=True)
    scope = db.Column(db.String(64), nullable=False, default="")   # dataset fingerprint
    normalized_text = db.Column(db.Text, nullable=False)
    capability_key = db.Column(db.String(60), nullable=False)
    output = db.Column(db.JSON, nullable=False)
    output_text = db.Column(db.Text, nullable=False)
    confidence = db.Column(db.Float, nullable=False)
    hits = db.Column(db.Integer, nullable=False, default=0)
