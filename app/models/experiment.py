"""Reproducible experiments: Baseline A (always-LLM), Baseline B (fixed rules), adaptive + ablations."""
from ..extensions import db
from .base import TimestampMixin

VARIANTS = {
    "always_llm": "Baseline A · Always LLM",
    "fixed": "Baseline B · Fixed rules",
    "adaptive": "Adaptive (full)",
    "adaptive_no_cache": "Ablation · no caching",
    "adaptive_no_escalation": "Ablation · no confidence escalation",
    "adaptive_no_feedback": "Ablation · no feedback",
}


class Experiment(TimestampMixin, db.Model):
    __tablename__ = "experiments"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    variants = db.Column(db.JSON, nullable=False, default=list)
    repeats = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(20), nullable=False, default="draft")   # draft|running|completed|failed
    progress = db.Column(db.Float, nullable=False, default=0.0)
    error = db.Column(db.Text)
    summary = db.Column(db.JSON)

    user = db.relationship("User")
    benchmark_tasks = db.relationship("BenchmarkTask", back_populates="experiment",
                                      cascade="all, delete-orphan", order_by="BenchmarkTask.id", lazy="selectin")
    runs = db.relationship("ExperimentRun", back_populates="experiment", cascade="all, delete-orphan",
                           order_by="ExperimentRun.id")

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "description": self.description,
                "variants": self.variants, "repeats": self.repeats, "status": self.status,
                "progress": self.progress, "error": self.error, "summary": self.summary,
                "benchmark_tasks": [b.to_dict() for b in self.benchmark_tasks],
                "created_at": self.created_at.isoformat()}


class BenchmarkTask(TimestampMixin, db.Model):
    __tablename__ = "benchmark_tasks"

    id = db.Column(db.Integer, primary_key=True)
    experiment_id = db.Column(db.Integer, db.ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False, index=True)
    input_text = db.Column(db.Text, nullable=False)
    expected_output = db.Column(db.Text)      # optional reference answer for correctness
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id", ondelete="SET NULL"))

    experiment = db.relationship("Experiment", back_populates="benchmark_tasks")
    dataset = db.relationship("Dataset")

    def to_dict(self) -> dict:
        return {"id": self.id, "input_text": self.input_text, "expected_output": self.expected_output,
                "dataset_id": self.dataset_id,
                "dataset": self.dataset.original_name if self.dataset else None}


class ExperimentRun(TimestampMixin, db.Model):
    __tablename__ = "experiment_runs"

    id = db.Column(db.Integer, primary_key=True)
    experiment_id = db.Column(db.Integer, db.ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False, index=True)
    benchmark_task_id = db.Column(db.Integer, db.ForeignKey("benchmark_tasks.id", ondelete="CASCADE"), nullable=False)
    variant = db.Column(db.String(40), nullable=False)
    repeat_index = db.Column(db.Integer, nullable=False, default=0)
    metrics = db.Column(db.JSON, nullable=False, default=dict)

    experiment = db.relationship("Experiment", back_populates="runs")
    benchmark_task = db.relationship("BenchmarkTask")
