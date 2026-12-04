"""Reproducible experiments (proposal Sec. 10): Baseline A (always-LLM), Baseline B (fixed rules) and the
adaptive system with ablations, over a user-defined benchmark suite. Runs in a background thread; the UI
polls progress. Variants are interleaved per benchmark task to reduce ordering bias. Note that the feedback
store and cache are shared, so adaptive variants benefit from history accumulated earlier - exactly the
behaviour under study; the 'no feedback' / 'no cache' ablations switch those mechanisms off."""
from __future__ import annotations

import logging
import statistics
import threading

from flask import current_app

from ..extensions import db
from ..models import VARIANTS, BenchmarkTask, Dataset, Experiment, ExperimentRun, Task, User, log_activity
from ..utils.errors import ValidationError
from .pipeline import execute_task, plan_task

log = logging.getLogger(__name__)

VARIANT_POLICY = {
    "always_llm": ("always_llm", {}),
    "fixed": ("fixed", {}),
    "adaptive": ("adaptive", {"cache": True, "escalation": True, "feedback": True}),
    "adaptive_no_cache": ("adaptive", {"cache": False, "escalation": True, "feedback": True}),
    "adaptive_no_escalation": ("adaptive", {"cache": True, "escalation": False, "feedback": True}),
    "adaptive_no_feedback": ("adaptive", {"cache": True, "escalation": True, "feedback": False}),
}
MAX_BENCHMARK_TASKS = 50


def validate_payload(user, data: dict) -> dict:
    name = (data.get("name") or "").strip()
    if not 3 <= len(name) <= 160:
        raise ValidationError("Name must be 3-160 characters.", field="name")
    variants = [v for v in data.get("variants") or [] if v in VARIANTS]
    if not variants:
        raise ValidationError("Select at least one policy variant.", field="variants")
    try:
        repeats = int(data.get("repeats") or 1)
    except (TypeError, ValueError):
        raise ValidationError("Repeats must be a number.", field="repeats") from None
    if not 1 <= repeats <= 5:
        raise ValidationError("Repeats must be between 1 and 5.", field="repeats")
    tasks = []
    for item in data.get("tasks") or []:
        text = (item.get("input_text") or "").strip()
        if not text:
            continue
        ds_id = item.get("dataset_id") or None
        if ds_id:
            ds = db.session.get(Dataset, int(ds_id))
            if ds is None or (ds.user_id != user.id and not user.is_admin):
                raise ValidationError("A benchmark task references an unknown dataset.", field="tasks")
        tasks.append({"input_text": text[:4000], "expected_output": (item.get("expected_output") or "").strip()[:2000] or None,
                      "dataset_id": int(ds_id) if ds_id else None})
    if not tasks:
        raise ValidationError("Add at least one benchmark task.", field="tasks")
    if len(tasks) > MAX_BENCHMARK_TASKS:
        raise ValidationError(f"At most {MAX_BENCHMARK_TASKS} benchmark tasks.", field="tasks")
    return {"name": name, "description": (data.get("description") or "").strip()[:2000], "variants": variants,
            "repeats": repeats, "tasks": tasks}


def create_experiment(user, data: dict) -> Experiment:
    clean = validate_payload(user, data)
    exp = Experiment(user_id=user.id, name=clean["name"], description=clean["description"],
                     variants=clean["variants"], repeats=clean["repeats"])
    for t in clean["tasks"]:
        exp.benchmark_tasks.append(BenchmarkTask(**t))
    db.session.add(exp)
    db.session.flush()
    log_activity(user.id, "experiment", f"Created experiment '{exp.name}'", f"/experiments/{exp.id}")
    db.session.commit()
    return exp


def update_experiment(exp: Experiment, user, data: dict) -> Experiment:
    if exp.status == "running":
        raise ValidationError("Cannot edit a running experiment.", status=409)
    clean = validate_payload(user, data)
    _clear_runs(exp)
    exp.name, exp.description, exp.variants, exp.repeats = clean["name"], clean["description"], clean["variants"], clean["repeats"]
    exp.benchmark_tasks.clear()
    for t in clean["tasks"]:
        exp.benchmark_tasks.append(BenchmarkTask(**t))
    exp.status, exp.progress, exp.summary, exp.error = "draft", 0.0, None, None
    db.session.commit()
    return exp


def _clear_runs(exp: Experiment) -> None:
    run_ids = [r.id for r in exp.runs]
    if run_ids:
        for t in Task.query.filter(Task.experiment_run_id.in_(run_ids)).all():
            db.session.delete(t)
        for r in list(exp.runs):
            db.session.delete(r)
        db.session.flush()


def start_experiment(exp: Experiment) -> None:
    if exp.status == "running":
        raise ValidationError("The experiment is already running.", status=409)
    _clear_runs(exp)
    exp.status, exp.progress, exp.summary, exp.error = "running", 0.0, None, None
    db.session.commit()
    app = current_app._get_current_object()
    if app.config.get("TESTING"):
        _run(app, exp.id, cleanup=False)   # deterministic, synchronous in tests
    else:
        threading.Thread(target=_run, args=(app, exp.id), daemon=True, name=f"experiment-{exp.id}").start()


def _run_metrics(task: Task, variant: str) -> dict:
    ev = task.evaluation
    tiers = [s.capability.tier for s in task.subtasks if s.capability]
    return {
        "task_id": task.id, "status": task.status, "passed": bool(ev and ev.passed),
        "quality": ev.quality if ev else 0.0, "reliability": ev.reliability if ev else None,
        "safety": ev.safety if ev else None, "latency_ms": ev.latency_ms if ev else task.total_latency_ms,
        "cost": ev.cost if ev else 0.0, "llm_calls": ev.llm_calls if ev else 0, "cache_hits": ev.cache_hits if ev else 0,
        "escalations": ev.escalations if ev else 0, "subtasks": len(task.subtasks),
        "tier_counts": [tiers.count(t) for t in range(4)],
        "correctness": (ev.details or {}).get("correctness") if ev else None,
        "tokens_in": (ev.details or {}).get("tokens_in", 0) if ev else 0,
        "llm_unavailable": variant == "always_llm" and 3 not in tiers,
    }


def summarise(exp: Experiment) -> dict:
    out = {}
    for variant in exp.variants:
        runs = [r.metrics for r in exp.runs if r.variant == variant and r.metrics]
        if not runs:
            continue
        n_sub = sum(m["subtasks"] for m in runs) or 1
        lat = sorted(m["latency_ms"] or 0 for m in runs)
        corr = [m["correctness"] for m in runs if m.get("correctness") is not None]
        rel = [m["reliability"] for m in runs if m.get("reliability") is not None]
        out[variant] = {
            "label": VARIANTS[variant], "runs": len(runs),
            "pass_rate": round(sum(m["passed"] for m in runs) / len(runs), 4),
            "completion_rate": round(sum(m["status"] == "completed" for m in runs) / len(runs), 4),
            "mean_quality": round(statistics.fmean(m["quality"] for m in runs), 4),
            "mean_correctness": round(statistics.fmean(corr), 4) if corr else None,
            "mean_reliability": round(statistics.fmean(rel), 4) if rel else None,
            "mean_latency_ms": round(statistics.fmean(lat), 2),
            "p95_latency_ms": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 2),
            "total_cost": round(sum(m["cost"] for m in runs), 6),
            "llm_calls": sum(m["llm_calls"] for m in runs),
            "llm_calls_per_subtask": round(sum(m["llm_calls"] for m in runs) / n_sub, 4),
            "cache_hit_rate": round(sum(m["cache_hits"] for m in runs) / n_sub, 4),
            "escalations": sum(m["escalations"] for m in runs),
            "tier_counts": [sum(m["tier_counts"][t] for m in runs) for t in range(4)],
            "llm_unavailable_runs": sum(1 for m in runs if m.get("llm_unavailable")),
        }
    return out


def _run(app, exp_id: int, cleanup: bool = True) -> None:
    with app.app_context():
        exp = db.session.get(Experiment, exp_id)
        user = db.session.get(User, exp.user_id)
        try:
            total = max(1, len(exp.benchmark_tasks) * len(exp.variants) * exp.repeats)
            done = 0
            for rep in range(exp.repeats):
                for bt in exp.benchmark_tasks:
                    for variant in exp.variants:
                        policy, options = VARIANT_POLICY[variant]
                        run = ExperimentRun(experiment_id=exp.id, benchmark_task_id=bt.id, variant=variant, repeat_index=rep)
                        db.session.add(run)
                        db.session.flush()
                        task = plan_task(user, bt.input_text, bt.dataset, policy, options,
                                         title=f"[Exp {exp.id} · {variant}] {bt.input_text[:120]}", experiment_run_id=run.id)
                        db.session.commit()
                        task = execute_task(task, expected_output=bt.expected_output)
                        run = db.session.get(ExperimentRun, run.id)
                        run.metrics = _run_metrics(task, variant)
                        done += 1
                        exp = db.session.get(Experiment, exp_id)
                        exp.progress = round(done / total, 4)
                        db.session.commit()
            exp = db.session.get(Experiment, exp_id)
            exp.summary = summarise(exp)
            exp.status = "completed"
            log_activity(user.id, "experiment", f"Experiment '{exp.name}' completed ({total} runs)", f"/experiments/{exp.id}")
            db.session.commit()
        except Exception as exc:
            log.exception("Experiment %s failed", exp_id)
            db.session.rollback()
            exp = db.session.get(Experiment, exp_id)
            exp.status, exp.error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
            db.session.commit()
        finally:
            if cleanup:
                db.session.remove()


def mark_interrupted() -> None:
    """Experiments left 'running' by a previous process can never finish; mark them failed."""
    for exp in Experiment.query.filter_by(status="running").all():
        exp.status, exp.error = "failed", "Interrupted: the server restarted while the experiment was running."
    db.session.commit()
