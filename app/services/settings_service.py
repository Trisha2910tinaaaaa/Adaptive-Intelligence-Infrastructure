"""Router / evaluator policy settings. Defaults are seeded into the Settings table and edited by admins."""
from __future__ import annotations

from flask import g

from ..extensions import db
from ..models import Setting

# key, default, type, group, label, description, min, max
DEFINITIONS = [
    ("weight_quality", 1.0, "float", "Routing", "Quality weight (w_q)", "Weight of expected quality in the router utility.", 0, 5),
    ("weight_cost", 0.25, "float", "Routing", "Cost weight (w_c)", "Penalty on normalised estimated monetary cost.", 0, 5),
    ("weight_latency", 0.15, "float", "Routing", "Latency weight (w_l)", "Penalty on normalised estimated latency.", 0, 5),
    ("weight_tier", 0.2, "float", "Routing", "Tier weight (w_t)", "Deterministic-first bias: penalty per tier step.", 0, 5),
    ("history_weight", 0.4, "float", "Routing", "History weight (w_h)", "How strongly the feedback store's success rate shapes expected quality.", 0, 1),
    ("min_expected_quality", 0.3, "float", "Routing", "Minimum expected quality", "Candidates below this are not considered.", 0, 1),
    ("confidence_threshold", 0.7, "float", "Routing", "Escalation confidence threshold", "Results below this confidence are escalated to a stronger tier.", 0, 1),
    ("max_escalations", 2, "int", "Routing", "Max escalations per subtask", "Upper bound on confidence-based escalations.", 0, 3),
    ("max_retries", 1, "int", "Routing", "Retries on transient failure", "Retries for non-deterministic executors (e.g. network errors).", 0, 3),
    ("max_parallel", 4, "int", "Orchestration", "Parallel workers", "Maximum subtasks executed concurrently per DAG level.", 1, 16),
    ("max_subtasks", 8, "int", "Orchestration", "Max subtasks per task", "Decomposition limit.", 1, 20),
    ("max_reroutes", 1, "int", "Orchestration", "Re-route rounds after failed evaluation", "PASS? NO -> re-route rounds for low-quality subtasks.", 0, 3),
    ("cache_similarity", 0.95, "float", "Caching", "Semantic cache similarity", "TF-IDF cosine needed for a semantic cache hit (numbers must match exactly).", 0.5, 1),
    ("pass_quality", 0.6, "float", "Evaluation", "Pass threshold: quality", "Minimum task quality to pass evaluation.", 0, 1),
    ("pass_safety", 0.8, "float", "Evaluation", "Pass threshold: safety", "Minimum safety score to pass evaluation.", 0, 1),
    ("reliability_check", True, "bool", "Evaluation", "Repeat-run reliability check", "Re-run completed non-LLM subtasks and compare outputs.", None, None),
    ("reliability_check_llm", False, "bool", "Evaluation", "Include LLM in reliability check", "Doubles LLM calls; off by default.", None, None),
    ("robustness_check", True, "bool", "Evaluation", "Perturbation robustness check", "Re-route perturbed inputs and compare outcomes (non-LLM only).", None, None),
    ("require_approval_for_pii", True, "bool", "Safety", "Human approval for PII -> LLM", "Pause and request admin approval before sending personal data to an external LLM.", None, None),
    ("blocked_terms", [], "list", "Safety", "Blocked output terms", "Comma-separated terms that fail the safety check if they appear in outputs.", None, None),
    ("optimize_llm_prompts", True, "bool", "LLM", "Optimise prompts before LLM calls", "Apply the base-paper prompt optimizer as middleware before every LLM call.", None, None),
    ("llm_confidence", 0.8, "float", "LLM", "LLM confidence prior", "LLM APIs return no calibrated confidence; this configured prior is used instead.", 0, 1),
    ("llm_max_tokens", 2048, "int", "LLM", "LLM max output tokens", "Upper bound on generated tokens per call.", 64, 8192),
    ("llm_context_chars", 4000, "int", "LLM", "Upstream context characters", "Characters of upstream results passed to the LLM.", 500, 20000),
    ("narrator_confidence", 0.6, "float", "Executors", "Evidence narrator confidence", "Self-reported confidence of the template narrator (below threshold => escalate when an LLM exists).", 0, 1),
    ("optimizer_batch_limit", 300, "int", "Prompt optimizer", "Batch evaluation row limit", "Maximum rows processed per uploaded CSV.", 10, 5000),
    ("consistency_threshold", 0.85, "float", "Prompt optimizer", "Response consistency threshold (S)", "Algorithm 1 of the base paper: success if S > 0.85.", 0, 1),
]
DEFAULTS = {d[0]: d[1] for d in DEFINITIONS}


def seed_settings() -> None:
    existing = {s.key for s in Setting.query.all()}
    for key, default, vtype, group, label, desc, lo, hi in DEFINITIONS:
        if key not in existing:
            db.session.add(Setting(key=key, value=default, value_type=vtype, group=group, label=label,
                                   description=desc, min_value=lo, max_value=hi))


def get_settings() -> dict:
    """Settings for the current request (cached on flask.g)."""
    cached = getattr(g, "_aii_settings", None) if g else None
    if cached is not None:
        return cached
    values = dict(DEFAULTS)
    values.update({s.key: s.value for s in Setting.query.all()})
    try:
        g._aii_settings = values
    except RuntimeError:
        pass
    return values


def coerce(setting: Setting, raw):
    """Validate and convert a submitted value. Raises ValueError with a user-facing message."""
    if setting.value_type == "bool":
        if isinstance(raw, bool):
            return raw
        return str(raw).lower() in {"1", "true", "on", "yes"}
    if setting.value_type == "list":
        items = raw if isinstance(raw, list) else str(raw).split(",")
        return [str(x).strip()[:60] for x in items if str(x).strip()][:100]
    try:
        value = int(raw) if setting.value_type == "int" else float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{setting.label} must be a number") from None
    if setting.min_value is not None and value < setting.min_value:
        raise ValueError(f"{setting.label} must be >= {setting.min_value:g}")
    if setting.max_value is not None and value > setting.max_value:
        raise ValueError(f"{setting.label} must be <= {setting.max_value:g}")
    return value


def update_settings(values: dict) -> list[str]:
    settings = {s.key: s for s in Setting.query.filter(Setting.key.in_(list(values))).all()}
    unknown = set(values) - set(settings)
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")
    for key, raw in values.items():
        settings[key].value = coerce(settings[key], raw)
    if hasattr(g, "_aii_settings"):
        del g._aii_settings
    return list(values)
