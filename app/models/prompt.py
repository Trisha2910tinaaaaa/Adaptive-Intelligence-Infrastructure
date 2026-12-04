"""Records for the base-paper Prompt Optimizer lab."""
from ..extensions import db
from .base import TimestampMixin


class PromptOptimization(TimestampMixin, db.Model):
    __tablename__ = "prompt_optimizations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    original = db.Column(db.Text, nullable=False)
    optimized = db.Column(db.Text, nullable=False)
    method = db.Column(db.String(40), nullable=False)          # flan-t5 | rule-based
    tokenizer = db.Column(db.String(40), nullable=False)
    original_tokens = db.Column(db.Integer, nullable=False)
    optimized_tokens = db.Column(db.Integer, nullable=False)
    trr = db.Column(db.Float, nullable=False)
    rouge_l = db.Column(db.Float, nullable=False)
    bleu = db.Column(db.Float, nullable=False)
    similarity = db.Column(db.Float, nullable=False)
    similarity_metric = db.Column(db.String(40), nullable=False)
    consistency = db.Column(db.JSON)                            # response-level check (Algorithm 1)

    def to_dict(self) -> dict:
        return {"id": self.id, "original": self.original, "optimized": self.optimized, "method": self.method,
                "tokenizer": self.tokenizer, "original_tokens": self.original_tokens,
                "optimized_tokens": self.optimized_tokens, "trr": self.trr, "rouge_l": self.rouge_l,
                "bleu": self.bleu, "similarity": self.similarity, "similarity_metric": self.similarity_metric,
                "consistency": self.consistency, "created_at": self.created_at.isoformat()}


class OptimizationBatch(TimestampMixin, db.Model):
    """Batch evaluation of an uploaded CSV of verbose prompts (optionally with reference concise prompts)."""
    __tablename__ = "optimization_batches"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    method = db.Column(db.String(40), nullable=False)
    n_rows = db.Column(db.Integer, nullable=False)
    summary = db.Column(db.JSON, nullable=False)
    rows = db.Column(db.JSON, nullable=False)

    def to_dict(self, with_rows: bool = False) -> dict:
        data = {"id": self.id, "filename": self.filename, "method": self.method, "n_rows": self.n_rows,
                "summary": self.summary, "created_at": self.created_at.isoformat()}
        if with_rows:
            data["rows"] = self.rows
        return data
