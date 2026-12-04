"""Aggregations for the observability dashboard. Every number is computed from stored runs."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import ActivityLog, ApprovalRequest, Capability, Evaluation, Subtask, Task
from ..models.base import utcnow


def _task_scope(user):
    q = Task.query.filter(Task.experiment_run_id.is_(None))
    return q if user.is_admin else q.filter(Task.user_id == user.id)


def dashboard_metrics(user, days: int = 14) -> dict:
    tasks_q = _task_scope(user)
    task_ids = tasks_q.with_entities(Task.id).subquery()
    total = tasks_q.count()
    completed = tasks_q.filter(Task.status == "completed").count()

    ev = db.session.query(func.count(Evaluation.id), func.sum(Evaluation.passed.cast(db.Integer)),
                          func.avg(Evaluation.latency_ms), func.sum(Evaluation.cost), func.avg(Evaluation.quality),
                          func.sum(Evaluation.llm_calls), func.sum(Evaluation.cache_hits),
                          func.sum(Evaluation.escalations)).filter(Evaluation.task_id.in_(db.select(task_ids))).one()
    n_eval, n_pass, avg_lat, cost, avg_q, llm_calls, cache_hits, escalations = ev

    tier_rows = (db.session.query(Capability.tier, func.count(Subtask.id), func.avg(Subtask.latency_ms))
                 .join(Capability, Subtask.capability_id == Capability.id)
                 .filter(Subtask.task_id.in_(db.select(task_ids)), Subtask.status == "completed")
                 .group_by(Capability.tier).all())
    tier_counts = {t: 0 for t in range(4)}
    tier_latency = {t: None for t in range(4)}
    for tier, count, lat in tier_rows:
        tier_counts[tier] = count
        tier_latency[tier] = round(lat or 0, 2)
    resolved = sum(tier_counts.values())

    since = utcnow() - timedelta(days=days - 1)
    day_rows = (tasks_q.filter(Task.created_at >= since.replace(hour=0, minute=0, second=0, microsecond=0))
                .with_entities(func.date(Task.created_at), func.count(Task.id)).group_by(func.date(Task.created_at)).all())
    by_day = {str(d): c for d, c in day_rows}
    series = []
    for i in range(days):
        d = (since + timedelta(days=i)).date().isoformat()
        series.append({"date": d, "tasks": by_day.get(d, 0)})

    recent = tasks_q.order_by(Task.created_at.desc()).limit(8).all()
    trend = (tasks_q.join(Evaluation).order_by(Task.created_at.desc()).limit(20)
             .with_entities(Task.id, Evaluation.quality, Evaluation.latency_ms).all())

    usage = (db.session.query(Capability.key, Capability.name, Capability.tier, func.count(Subtask.id))
             .join(Subtask, Subtask.capability_id == Capability.id)
             .filter(Subtask.task_id.in_(db.select(task_ids))).group_by(Capability.id)
             .order_by(func.count(Subtask.id).desc()).limit(6).all())

    act_q = ActivityLog.query if user.is_admin else ActivityLog.query.filter_by(user_id=user.id)
    pending = ApprovalRequest.query.filter_by(status="pending").count() if user.is_admin else (
        ApprovalRequest.query.join(Subtask).join(Task).filter(Task.user_id == user.id, ApprovalRequest.status == "pending").count())

    return {
        "kpis": {
            "tasks": total, "completed": completed,
            "pass_rate": round(n_pass / n_eval, 4) if n_eval else None,
            "avg_latency_ms": round(avg_lat, 1) if avg_lat is not None else None,
            "total_cost": round(cost or 0.0, 6), "avg_quality": round(avg_q, 4) if avg_q is not None else None,
            "llm_calls": int(llm_calls or 0), "cache_hits": int(cache_hits or 0), "escalations": int(escalations or 0),
            "non_llm_share": round(1 - tier_counts[3] / resolved, 4) if resolved else None,
            "subtasks_resolved": resolved, "pending_approvals": pending,
        },
        "tiers": {"counts": [tier_counts[t] for t in range(4)], "latency_ms": [tier_latency[t] for t in range(4)]},
        "series": series,
        "quality_trend": [{"task_id": t, "quality": round(q, 4), "latency_ms": round(lat, 1)} for t, q, lat in reversed(trend)],
        "capability_usage": [{"key": k, "name": n, "tier": t, "count": c} for k, n, t, c in usage],
        "recent_tasks": [t.to_dict() for t in recent],
        "activity": [a.to_dict() for a in act_q.order_by(ActivityLog.created_at.desc()).limit(10).all()],
    }
