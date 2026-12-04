"""Capability registry, domain plugins, router settings and intent training examples."""
from ..extensions import db
from .base import TimestampMixin

TIER_NAMES = {0: "Deterministic", 1: "Classical ML", 2: "Small model", 3: "LLM"}


class Plugin(TimestampMixin, db.Model):
    """A domain plugin groups capabilities and supplies domain keywords for task analysis."""
    __tablename__ = "plugins"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    keywords = db.Column(db.JSON, nullable=False, default=list)
    enabled = db.Column(db.Boolean, nullable=False, default=True)

    capabilities = db.relationship("Capability", back_populates="plugin", lazy="selectin")

    def to_dict(self) -> dict:
        return {"id": self.id, "key": self.key, "name": self.name, "description": self.description,
                "keywords": self.keywords, "enabled": self.enabled,
                "capabilities": [c.key for c in self.capabilities]}


class Capability(TimestampMixin, db.Model):
    """Operational profile of an executor. Executor code lives in app/engine/plugins."""
    __tablename__ = "capabilities"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(60), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    tier = db.Column(db.Integer, nullable=False)
    plugin_id = db.Column(db.Integer, db.ForeignKey("plugins.id"), nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    cost_per_call = db.Column(db.Float, nullable=False, default=0.0)          # USD
    cost_per_1k_input = db.Column(db.Float, nullable=False, default=0.0)      # USD / 1k tokens
    cost_per_1k_output = db.Column(db.Float, nullable=False, default=0.0)     # USD / 1k tokens
    est_latency_ms = db.Column(db.Float, nullable=False, default=5.0)

    plugin = db.relationship("Plugin", back_populates="capabilities")

    __table_args__ = (db.CheckConstraint("tier BETWEEN 0 AND 3", name="ck_capability_tier"),)

    @property
    def tier_name(self) -> str:
        return TIER_NAMES.get(self.tier, "?")

    def to_dict(self) -> dict:
        return {"id": self.id, "key": self.key, "name": self.name, "description": self.description,
                "tier": self.tier, "tier_name": self.tier_name, "plugin": self.plugin.key if self.plugin else None,
                "enabled": self.enabled, "cost_per_call": self.cost_per_call,
                "cost_per_1k_input": self.cost_per_1k_input, "cost_per_1k_output": self.cost_per_1k_output,
                "est_latency_ms": self.est_latency_ms}


class Setting(TimestampMixin, db.Model):
    """Tunable router/evaluator policy values (no business constants hard-coded in logic)."""
    __tablename__ = "settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), unique=True, nullable=False)
    value = db.Column(db.JSON, nullable=False)
    value_type = db.Column(db.String(20), nullable=False)   # float | int | bool | list
    group = db.Column(db.String(40), nullable=False)
    label = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    min_value = db.Column(db.Float)
    max_value = db.Column(db.Float)

    def to_dict(self) -> dict:
        return {"key": self.key, "value": self.value, "type": self.value_type, "group": self.group,
                "label": self.label, "description": self.description,
                "min": self.min_value, "max": self.max_value}


class IntentExample(TimestampMixin, db.Model):
    """Labelled examples that train the TF-IDF + logistic-regression intent classifier."""
    __tablename__ = "intent_examples"

    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    intent = db.Column(db.String(60), nullable=False, index=True)
    source = db.Column(db.String(20), nullable=False, default="seed")   # seed | feedback
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    __table_args__ = (db.UniqueConstraint("text", "intent", name="uq_intent_example"),)
