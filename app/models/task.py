"""Task execution records: tasks, subtasks (DAG nodes), routing decisions, evaluations, approvals."""
from ..extensions import db
from .base import TimestampMixin, utcnow

TASK_STATUSES = ("pending", "running", "awaiting_approval", "completed", "failed")
SUBTASK_STATUSES = ("pending", "running", "awaiting_approval", "completed", "failed", "skipped")
POLICIES = ("adaptive", "fixed", "always_llm")


class Task(TimestampMixin, db.Model):
    __tablename__ = "tasks"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id", ondelete="SET NULL"), index=True)
    experiment_run_id = db.Column(db.Integer, db.ForeignKey("experiment_runs.id", ondelete="CASCADE"), index=True)
    title = db.Column(db.String(200), nullable=False)
    input_text = db.Column(db.Text, nullable=False)
    policy = db.Column(db.String(20), nullable=False, default="adaptive")
    options = db.Column(db.JSON, nullable=False, default=dict)   # ablation switches
    domain = db.Column(db.String(60), index=True)
    intent = db.Column(db.String(60))
    complexity = db.Column(db.Float)
    status = db.Column(db.String(30), nullable=False, default="pending", index=True)
    final_output = db.Column(db.Text)
    error = db.Column(db.Text)
    total_latency_ms = db.Column(db.Float, default=0.0)
    total_cost = db.Column(db.Float, default=0.0)
    completed_at = db.Column(db.DateTime)

    user = db.relationship("User")
    dataset = db.relationship("Dataset")
    subtasks = db.relationship("Subtask", back_populates="task", cascade="all, delete-orphan",
                               order_by="Subtask.position", lazy="selectin")
    evaluation = db.relationship("Evaluation", back_populates="task", uselist=False,
                                 cascade="all, delete-orphan", lazy="selectin")

    __table_args__ = (
        db.CheckConstraint(f"status IN {TASK_STATUSES}", name="ck_task_status"),
        db.CheckConstraint(f"policy IN {POLICIES}", name="ck_task_policy"),
    )

    def mark_finished(self, status: str) -> None:
        self.status = status
        self.completed_at = utcnow()

    def to_dict(self, detail: bool = False) -> dict:
        data = {
            "id": self.id, "title": self.title, "input_text": self.input_text, "policy": self.policy,
            "options": self.options, "domain": self.domain, "intent": self.intent,
            "complexity": self.complexity, "status": self.status, "final_output": self.final_output,
            "error": self.error, "total_latency_ms": self.total_latency_ms, "total_cost": self.total_cost,
            "dataset": self.dataset.original_name if self.dataset else None,
            "created_at": self.created_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "subtask_count": len(self.subtasks),
            "max_tier": max((s.capability.tier for s in self.subtasks if s.capability), default=None),
            "quality": self.evaluation.quality if self.evaluation else None,
            "passed": self.evaluation.passed if self.evaluation else None,
        }
        if detail:
            data["subtasks"] = [s.to_dict() for s in self.subtasks]
            data["evaluation"] = self.evaluation.to_dict() if self.evaluation else None
        return data


class Subtask(TimestampMixin, db.Model):
    __tablename__ = "subtasks"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    node_key = db.Column(db.String(20), nullable=False)          # e.g. "s1"
    position = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text, nullable=False)
    intent = db.Column(db.String(60), nullable=False)
    intent_confidence = db.Column(db.Float, nullable=False, default=0.0)
    complexity = db.Column(db.Float, nullable=False, default=0.0)
    depends_on = db.Column(db.JSON, nullable=False, default=list)  # list of node_keys
    capability_id = db.Column(db.Integer, db.ForeignKey("capabilities.id", ondelete="SET NULL"))
    status = db.Column(db.String(30), nullable=False, default="pending")
    output = db.Column(db.JSON)
    output_text = db.Column(db.Text)
    confidence = db.Column(db.Float)
    quality = db.Column(db.Float)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    latency_ms = db.Column(db.Float, default=0.0)
    cpu_ms = db.Column(db.Float, default=0.0)
    cost = db.Column(db.Float, default=0.0)
    tokens_in = db.Column(db.Integer, default=0)
    tokens_out = db.Column(db.Integer, default=0)
    cache_hit = db.Column(db.Boolean, nullable=False, default=False)
    approved = db.Column(db.Boolean)            # HITL outcome (None = not required)
    user_feedback = db.Column(db.Integer)       # +1 / -1
    error = db.Column(db.Text)

    task = db.relationship("Task", back_populates="subtasks")
    capability = db.relationship("Capability")
    decisions = db.relationship("RoutingDecision", back_populates="subtask", cascade="all, delete-orphan",
                                order_by="RoutingDecision.id", lazy="selectin")

    __table_args__ = (
        db.UniqueConstraint("task_id", "node_key", name="uq_subtask_node"),
        db.CheckConstraint(f"status IN {SUBTASK_STATUSES}", name="ck_subtask_status"),
    )

    def to_dict(self) -> dict:
        cap = self.capability
        return {
            "id": self.id, "node_key": self.node_key, "position": self.position,
            "description": self.description, "intent": self.intent,
            "intent_confidence": self.intent_confidence, "complexity": self.complexity,
            "depends_on": self.depends_on, "status": self.status,
            "capability": cap.to_dict() if cap else None, "output": self.output,
            "output_text": self.output_text, "confidence": self.confidence, "quality": self.quality,
            "attempts": self.attempts, "latency_ms": self.latency_ms, "cpu_ms": self.cpu_ms,
            "cost": self.cost, "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
            "cache_hit": self.cache_hit, "approved": self.approved, "user_feedback": self.user_feedback,
            "error": self.error, "decisions": [d.to_dict() for d in self.decisions],
        }


class RoutingDecision(db.Model):
    """Decision log: every routing/escalation choice with the scored candidate list."""
    __tablename__ = "routing_decisions"

    id = db.Column(db.Integer, primary_key=True)
    subtask_id = db.Column(db.Integer, db.ForeignKey("subtasks.id", ondelete="CASCADE"), nullable=False, index=True)
    capability_key = db.Column(db.String(60), nullable=False)
    kind = db.Column(db.String(20), nullable=False)   # route | escalate | retry | fallback | cache | reroute
    reason = db.Column(db.Text, nullable=False)
    candidates = db.Column(db.JSON, nullable=False, default=list)
    outcome = db.Column(db.String(20))                # success | low_confidence | error
    confidence = db.Column(db.Float)
    latency_ms = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    subtask = db.relationship("Subtask", back_populates="decisions")

    def to_dict(self) -> dict:
        return {"id": self.id, "capability_key": self.capability_key, "kind": self.kind,
                "reason": self.reason, "candidates": self.candidates, "outcome": self.outcome,
                "confidence": self.confidence, "latency_ms": self.latency_ms}


class Evaluation(TimestampMixin, db.Model):
    __tablename__ = "evaluations"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, unique=True)
    quality = db.Column(db.Float, nullable=False)
    reliability = db.Column(db.Float)            # None when not measured (e.g. LLM repeat disabled)
    safety = db.Column(db.Float, nullable=False)
    latency_ms = db.Column(db.Float, nullable=False)
    cost = db.Column(db.Float, nullable=False)
    cpu_ms = db.Column(db.Float, nullable=False)
    memory_kb = db.Column(db.Float, nullable=False)
    llm_calls = db.Column(db.Integer, nullable=False, default=0)
    cache_hits = db.Column(db.Integer, nullable=False, default=0)
    escalations = db.Column(db.Integer, nullable=False, default=0)
    retries = db.Column(db.Integer, nullable=False, default=0)
    passed = db.Column(db.Boolean, nullable=False)
    details = db.Column(db.JSON, nullable=False, default=dict)

    task = db.relationship("Task", back_populates="evaluation")

    def to_dict(self) -> dict:
        return {"quality": self.quality, "reliability": self.reliability, "safety": self.safety,
                "latency_ms": self.latency_ms, "cost": self.cost, "cpu_ms": self.cpu_ms,
                "memory_kb": self.memory_kb, "llm_calls": self.llm_calls,
                "cache_hits": self.cache_hits, "escalations": self.escalations, "retries": self.retries,
                "passed": self.passed, "details": self.details}


class ApprovalRequest(TimestampMixin, db.Model):
    """Human-in-the-loop gate for high-risk steps (e.g. sending PII to an external LLM)."""
    __tablename__ = "approval_requests"

    id = db.Column(db.Integer, primary_key=True)
    subtask_id = db.Column(db.Integer, db.ForeignKey("subtasks.id", ondelete="CASCADE"), nullable=False, index=True)
    capability_key = db.Column(db.String(60), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewer_note = db.Column(db.Text)
    reviewed_at = db.Column(db.DateTime)

    subtask = db.relationship("Subtask")
    reviewer = db.relationship("User")

    __table_args__ = (db.CheckConstraint("status IN ('pending','approved','rejected')", name="ck_approval_status"),)

    def to_dict(self) -> dict:
        st = self.subtask
        return {"id": self.id, "subtask_id": self.subtask_id, "task_id": st.task_id if st else None,
                "task_title": st.task.title if st else None, "subtask": st.description if st else None,
                "capability_key": self.capability_key, "reason": self.reason, "status": self.status,
                "reviewer": self.reviewer.name if self.reviewer else None, "note": self.reviewer_note,
                "created_at": self.created_at.isoformat()}
