"""End-to-end AII pipeline with persistence:

USER TASK -> Task Analysis -> Universal Orchestrator (decompose + DAG) -> Intelligent Efficiency Router
-> Execution (parallel levels, escalation, retries, fallbacks, approvals) -> Universal Evaluator
-> PASS? no -> re-route terminal subtasks -> Final result + feedback store (improves future routing).
"""
from __future__ import annotations

import logging
import time

import psutil

from ..engine.cache import best_semantic_match, cache_key
from ..engine.dag import WorkflowDAG
from ..engine.decomposer import Decomposer
from ..engine.evaluator import evaluate_task, reliability_check, robustness_check, subtask_quality
from ..engine.executor import execute_subtask, run_parallel
from ..engine.router import Router
from ..engine.text_utils import normalize
from ..engine.types import ExecContext, SubtaskOutcome, SubtaskSpec
from ..extensions import db
from ..models import (POLICIES, ApprovalRequest, CacheEntry, Capability, Evaluation, IntentExample, RoutingDecision,
                      RoutingStat, Subtask, Task, log_activity)
from ..models.base import utcnow
from ..utils.errors import ValidationError
from .dataset_service import load_dataframe
from .runtime import get_analyzer, get_optimizer, llm_config
from .settings_service import get_settings

log = logging.getLogger(__name__)
MAX_INPUT_CHARS = 8000


def normalize_options(policy: str, options: dict | None) -> dict:
    options = options or {}
    adaptive = policy == "adaptive"
    return {k: bool(options.get(k, True)) and adaptive for k in ("cache", "escalation", "feedback")}


# ----------------------------------------------------------------------------- planning
def plan_task(user, text: str, dataset=None, policy: str = "adaptive", options: dict | None = None,
              title: str | None = None, experiment_run_id: int | None = None) -> Task:
    text = (text or "").strip()
    if len(text) < 3:
        raise ValidationError("Describe the task in at least a few words.", field="input_text")
    if len(text) > MAX_INPUT_CHARS:
        raise ValidationError(f"Task text is limited to {MAX_INPUT_CHARS:,} characters.", field="input_text")
    if policy not in POLICIES:
        raise ValidationError("Unknown routing policy.", field="policy")
    settings = get_settings()
    columns = [c["name"] for c in dataset.columns] if dataset else []
    plan = Decomposer(get_analyzer(), int(settings["max_subtasks"])).plan(text, dataset is not None, columns)
    WorkflowDAG(plan.subtasks)  # validates dependencies / acyclicity
    opts = normalize_options(policy, options)
    opts["notes"] = plan.notes
    task = Task(user_id=user.id, dataset_id=dataset.id if dataset else None, experiment_run_id=experiment_run_id,
                title=(title or text.split("\n")[0])[:200], input_text=text, policy=policy, options=opts,
                domain=plan.domain, intent=plan.intent, complexity=plan.complexity, status="pending")
    db.session.add(task)
    for pos, spec in enumerate(plan.subtasks):
        task.subtasks.append(Subtask(node_key=spec.key, position=pos, description=spec.text, intent=spec.intent,
                                     intent_confidence=spec.intent_confidence, complexity=spec.complexity,
                                     depends_on=spec.depends_on, output={"params": spec.params} if spec.params else None))
    db.session.flush()
    return task


def _spec(st: Subtask) -> SubtaskSpec:
    params = (st.output or {}).get("params", {}) if isinstance(st.output, dict) else {}
    return SubtaskSpec(key=st.node_key, text=st.description, intent=st.intent, intent_confidence=st.intent_confidence,
                       complexity=st.complexity, depends_on=list(st.depends_on or []), params=params)


# ----------------------------------------------------------------------------- execution helpers
class _Run:
    """Per-execution state shared by helpers."""

    def __init__(self, task: Task):
        self.task = task
        self.settings = get_settings()
        self.opts = task.options or {}
        caps = Capability.query.all()
        self.cap_by_key = {c.key: c for c in caps}
        self.profiles = {c.key: {"enabled": c.enabled, "tier": c.tier, "name": c.name, "cost_per_call": c.cost_per_call,
                                 "cost_per_1k_input": c.cost_per_1k_input, "cost_per_1k_output": c.cost_per_1k_output,
                                 "est_latency_ms": c.est_latency_ms} for c in caps}
        stats = {}
        if self.opts.get("feedback"):
            for s in RoutingStat.query.join(Capability).all():
                stats[(s.capability.key, s.intent)] = {"runs": s.runs, "successes": s.successes,
                                                       "avg_latency_ms": s.avg_latency_ms}
        self.router = Router(self.profiles, stats, self.settings, task.policy, use_feedback=bool(self.opts.get("feedback")))
        self.dataset_df = load_dataframe(task.dataset) if task.dataset else None
        self.scope = task.dataset.sha256 if task.dataset else ""
        self.outputs: dict[str, dict] = {}
        self.ranked: dict[str, list] = {}

    def ctx(self, deps: list[str]) -> ExecContext:
        return ExecContext(dataset=self.dataset_df, dataset_name=self.task.dataset.name if self.task.dataset else None,
                           upstream={d: self.outputs[d] for d in deps if d in self.outputs},
                           settings=self.settings, llm_config=llm_config(), optimizer=get_optimizer())


def _update_stats(run: _Run, intent: str, oc: SubtaskOutcome) -> None:
    if not run.opts.get("feedback"):
        return
    for att in oc.attempts:
        if att.outcome == "needs_approval" or att.key not in run.cap_by_key:
            continue
        cap = run.cap_by_key[att.key]
        stat = RoutingStat.query.filter_by(capability_id=cap.id, intent=intent).first()
        if stat is None:
            stat = RoutingStat(capability_id=cap.id, intent=intent, runs=0, successes=0.0, avg_quality=0.0, avg_latency_ms=0.0)
            db.session.add(stat)
        n = stat.runs + 1
        quality = att.confidence if att.outcome != "error" and att.confidence is not None else 0.0
        stat.avg_quality += (quality - stat.avg_quality) / n
        stat.avg_latency_ms += ((att.latency_ms or 0.0) - stat.avg_latency_ms) / n
        stat.successes += 1.0 if att.outcome == "success" else 0.0
        stat.runs = n


def _try_cache(run: _Run, st: Subtask, spec: SubtaskSpec) -> bool:
    key = cache_key(spec.text, spec.intent, run.scope)
    entry = CacheEntry.query.filter_by(key=key).first()
    similarity, kind = 1.0, "exact"
    if entry is None:
        pool = CacheEntry.query.filter_by(intent=spec.intent, scope=run.scope).order_by(CacheEntry.id.desc()).limit(200).all()
        match = best_semantic_match(spec.text, [(e.id, e.normalized_text) for e in pool], float(run.settings["cache_similarity"]))
        if not match:
            return False
        entry = db.session.get(CacheEntry, match[0])
        similarity, kind = match[1], "semantic"
    cap = run.cap_by_key.get(entry.capability_key)
    if cap is None or not cap.enabled:
        return False
    entry.hits += 1
    st.status, st.cache_hit, st.capability_id = "completed", True, cap.id
    st.output, st.output_text, st.confidence = entry.output, entry.output_text, entry.confidence
    st.quality = subtask_quality("completed", entry.confidence)
    st.latency_ms = st.cpu_ms = st.cost = 0.0
    st.decisions.append(RoutingDecision(capability_key=entry.capability_key, kind="cache", outcome="success",
                                        confidence=entry.confidence, latency_ms=0.0, candidates=[],
                                        reason=f"{kind.capitalize()} cache hit (similarity {similarity:.3f}); "
                                               f"result originally produced by {cap.name}. No execution needed."))
    run.outputs[st.node_key] = {"output": entry.output, "text": entry.output_text}
    return True


def _store_cache(run: _Run, st: Subtask, spec: SubtaskSpec, oc: SubtaskOutcome) -> None:
    if (not run.opts.get("cache") or spec.depends_on or oc.status != "completed" or oc.result is None
            or oc.result.confidence < float(run.settings["confidence_threshold"])):
        return
    key = cache_key(spec.text, spec.intent, run.scope)
    entry = CacheEntry.query.filter_by(key=key).first() or CacheEntry(key=key, intent=spec.intent, scope=run.scope, hits=0)
    entry.normalized_text = normalize(spec.text)
    entry.capability_key, entry.output = oc.capability_key, oc.result.output
    entry.output_text, entry.confidence = oc.result.text, oc.result.confidence
    db.session.add(entry)


def _persist(run: _Run, st: Subtask, spec: SubtaskSpec, ranked: list, oc: SubtaskOutcome, first_kind: str = "route") -> None:
    st.attempts = (st.attempts or 0) + len([a for a in oc.attempts if a.outcome != "needs_approval"])
    st.latency_ms = (st.latency_ms or 0.0) + oc.latency_ms
    st.cpu_ms = (st.cpu_ms or 0.0) + oc.cpu_ms
    st.cost = (st.cost or 0.0) + oc.cost
    st.tokens_in = (st.tokens_in or 0) + oc.tokens_in
    st.tokens_out = (st.tokens_out or 0) + oc.tokens_out
    st.status = oc.status
    if oc.capability_key:
        st.capability_id = run.cap_by_key[oc.capability_key].id
    if oc.result is not None:
        output = dict(oc.result.output)
        if oc.result.meta:
            output["meta"] = oc.result.meta
        if oc.note:
            output["note"] = oc.note
        if spec.params:
            output["params"] = spec.params
        st.output, st.output_text, st.confidence = output, oc.result.text, oc.result.confidence
        st.error = None
    elif oc.status == "failed":
        last_err = next((a.error for a in reversed(oc.attempts) if a.error), None)
        st.error = oc.note + (f" Last error: {last_err}" if last_err else "")
    st.quality = subtask_quality(st.status, st.confidence)
    by_key = {c.key: c for c in ranked}
    for i, att in enumerate(oc.attempts):
        reason = att.reason
        if i == 0 and att.key in by_key:
            reason = Router.explain(by_key[att.key], ranked, run.task.policy) + " Outcome: " + att.reason
        st.decisions.append(RoutingDecision(capability_key=att.key, kind=att.kind, reason=reason,
                                            candidates=[c.as_dict() for c in ranked] if i == 0 else [],
                                            outcome=att.outcome, confidence=att.confidence, latency_ms=att.latency_ms))
    if not oc.attempts:
        st.decisions.append(RoutingDecision(capability_key="none", kind=first_kind, reason=oc.note or "No candidates",
                                            candidates=[], outcome="error"))
    if oc.status == "awaiting_approval":
        db.session.add(ApprovalRequest(subtask=st, capability_key=oc.attempts[-1].key, reason=oc.approval_reason))
        log_activity(run.task.user_id, "approval", f"Approval requested for task #{run.task.id}: {oc.approval_reason}",
                     f"/tasks/{run.task.id}")
    _update_stats(run, spec.intent, oc)
    _store_cache(run, st, spec, oc)
    if st.status == "completed":
        run.outputs[st.node_key] = {"output": st.output, "text": st.output_text}


# ----------------------------------------------------------------------------- main entry points
def _rss_kb() -> float:
    return psutil.Process().memory_info().rss / 1024


def execute_task(task: Task, expected_output: str | None = None) -> Task:
    t0, rss0 = time.perf_counter(), _rss_kb()
    try:
        _execute(task, expected_output, t0, rss0)
    except ValidationError:
        raise
    except Exception as exc:
        log.exception("Task %s failed", task.id)
        db.session.rollback()
        task = db.session.get(Task, task.id)
        task.status, task.error = "failed", f"Internal error during execution: {type(exc).__name__}"
        task.completed_at = utcnow()
        db.session.commit()
    return task


def _execute(task: Task, expected_output, t0: float, rss0: float) -> None:
    run = _Run(task)
    task.status = "running"
    db.session.commit()
    by_key = {s.node_key: s for s in task.subtasks}
    for s in task.subtasks:
        if s.status == "completed":
            run.outputs[s.node_key] = {"output": s.output, "text": s.output_text}
    dag = WorkflowDAG([_spec(s) for s in task.subtasks])
    blocked: set[str] = set()
    max_parallel = int(run.settings["max_parallel"])

    for level in dag.levels():
        jobs = []
        for key in level:
            st = by_key[key]
            if st.status in ("completed", "skipped", "failed"):
                continue
            if st.status == "awaiting_approval":
                blocked.add(key)
                continue
            deps = list(st.depends_on or [])
            if any(by_key[d].status in ("failed", "skipped") for d in deps):
                st.status, st.error = "skipped", "Skipped because an upstream subtask failed."
                continue
            if any(d in blocked or by_key[d].status != "completed" for d in deps):
                blocked.add(key)
                continue
            spec = _spec(st)
            if run.opts.get("cache") and not deps and _try_cache(run, st, spec):
                continue
            ctx = run.ctx(deps)
            ranked = run.router.candidates(spec, ctx)
            if st.approved is False:
                ranked = [c for c in ranked if c.tier < 3]
            run.ranked[key] = ranked
            jobs.append((st, spec, ranked, ctx))
        outcomes = run_parallel([(spec, ranked, ctx, {"policy": task.policy, "escalation": bool(run.opts.get("escalation")),
                                                      "approved": bool(st.approved)})
                                 for st, spec, ranked, ctx in jobs], max_parallel)
        for (st, spec, ranked, _), oc in zip(jobs, outcomes):
            _persist(run, st, spec, ranked, oc)
            if oc.status == "awaiting_approval":
                blocked.add(st.node_key)
        db.session.commit()

    if any(s.status in ("awaiting_approval", "pending") for s in task.subtasks):
        task.status = "awaiting_approval"
        task.total_latency_ms = sum(s.latency_ms or 0 for s in task.subtasks)
        db.session.commit()
        return

    _reroute_terminal(run, task, dag)
    _finalise(run, task, dag, expected_output, t0, rss0)


def _reroute_terminal(run: _Run, task: Task, dag: WorkflowDAG) -> None:
    """PASS? NO -> RETRY / RE-ROUTE for terminal subtasks whose quality is below the pass threshold."""
    if task.policy != "adaptive" or not run.opts.get("escalation"):
        return
    pass_q = float(run.settings["pass_quality"])
    for _ in range(int(run.settings["max_reroutes"])):
        changed = False
        for st in task.subtasks:
            if dag.descendants(st.node_key) or st.cache_hit or st.status == "skipped" or (st.quality or 0) >= pass_q:
                continue
            spec, ctx = _spec(st), run.ctx(list(st.depends_on or []))
            tried = {d.capability_key for d in st.decisions}
            ranked = run.router.candidates(spec, ctx, exclude=tried)
            if st.approved is False:
                ranked = [c for c in ranked if c.tier < 3]
            if not ranked:
                continue
            oc = execute_subtask(spec, ranked, ctx, policy="adaptive", escalation=True, approved=bool(st.approved), kind="reroute")
            if oc.status == "completed" and oc.result and oc.result.confidence > (st.confidence or 0):
                _persist(run, st, spec, ranked, oc, first_kind="reroute")
                changed = True
            elif oc.status == "awaiting_approval":
                # Keep the current result; approving the request re-runs this step with the LLM.
                att = oc.attempts[-1]
                db.session.add(ApprovalRequest(subtask=st, capability_key=att.key,
                                               reason=f"{oc.approval_reason} (optional re-route of a low-quality result)"))
                st.decisions.append(RoutingDecision(capability_key=att.key, kind="reroute", reason=att.reason,
                                                    candidates=[], outcome="needs_approval"))
            else:
                for att in oc.attempts:
                    st.decisions.append(RoutingDecision(capability_key=att.key, kind="reroute", reason=att.reason,
                                                        candidates=[], outcome=att.outcome, confidence=att.confidence,
                                                        latency_ms=att.latency_ms))
                st.latency_ms += oc.latency_ms
                st.cost += oc.cost
        db.session.commit()
        if not changed:
            break


def _finalise(run: _Run, task: Task, dag: WorkflowDAG, expected_output, t0: float, rss0: float) -> None:
    settings = run.settings
    leaves = [s for s in task.subtasks if not dag.descendants(s.node_key)]
    parts = []
    for s in leaves:
        body = s.output_text if s.status == "completed" else f"(not completed: {s.error or s.status})"
        parts.append(body if len(leaves) == 1 else f"[{s.node_key}] {s.description}\n{body}")
    task.final_output = "\n\n".join(parts)

    sub_evals = []
    analyzer = get_analyzer()
    for st in task.subtasks:
        cap = st.capability
        rel = rob = None
        if st.status == "completed" and not st.cache_hit and cap is not None:
            spec, ctx = _spec(st), run.ctx(list(st.depends_on or []))
            if settings.get("reliability_check"):
                rel = reliability_check(spec, ctx, cap.key, st.output_text or "", bool(settings.get("reliability_check_llm")))
            if settings.get("robustness_check"):
                planned = st.intent_confidence >= 1.0

                def route_fn(variant, ctx=ctx, planned=planned):
                    if not planned:
                        variant.intent = analyzer.analyze(variant.text, run.dataset_df is not None)["intent"]
                    ranked = run.router.candidates(variant, ctx)
                    return ranked[0].key if ranked else None
                rob = robustness_check(spec, ctx, route_fn, cap.key, st.output_text or "")
        sub_evals.append({"status": st.status, "quality": st.quality or 0.0, "reliability": rel, "robustness": rob,
                          "tier": cap.tier if cap else None, "cache_hit": st.cache_hit})

    result = evaluate_task(task.input_text, task.final_output, sub_evals, settings, expected_output)
    rss_delta_kb = max(0.0, _rss_kb() - rss0)
    decisions = [d for s in task.subtasks for d in s.decisions]
    executed = [d for d in decisions if d.outcome in ("success", "low_confidence", "error") and d.kind != "cache"]
    llm_keys = {k for k, c in run.cap_by_key.items() if c.tier == 3}
    result["details"].update({
        "plan_notes": (task.options or {}).get("notes", []),
        "memory_metric": "process RSS growth during execution (shared process; indicative only)",
        "subtask_reliability": [e["reliability"] for e in sub_evals],
        "subtask_robustness": [e["robustness"] for e in sub_evals],
        "tokens_in": sum(s.tokens_in or 0 for s in task.subtasks),
        "tokens_out": sum(s.tokens_out or 0 for s in task.subtasks),
    })
    if task.evaluation is not None:
        db.session.delete(task.evaluation)
        db.session.flush()
    task.evaluation = Evaluation(
        quality=result["quality"], reliability=result["reliability"], safety=result["safety"],
        latency_ms=(time.perf_counter() - t0) * 1000 if not any(s.approved is not None for s in task.subtasks)
        else sum(s.latency_ms or 0 for s in task.subtasks),
        cost=sum(s.cost or 0 for s in task.subtasks), cpu_ms=sum(s.cpu_ms or 0 for s in task.subtasks),
        memory_kb=round(rss_delta_kb, 1), llm_calls=sum(1 for d in executed if d.capability_key in llm_keys),
        cache_hits=sum(1 for s in task.subtasks if s.cache_hit),
        escalations=sum(1 for d in decisions if d.kind == "escalate"),
        retries=sum(1 for d in decisions if d.kind in ("retry", "fallback", "reroute")),
        passed=result["passed"], details=result["details"])
    task.total_latency_ms = task.evaluation.latency_ms
    task.total_cost = task.evaluation.cost
    failed = [s for s in task.subtasks if s.status in ("failed", "skipped")]
    task.error = f"{len(failed)} subtask(s) did not complete." if failed else None
    task.mark_finished("failed" if failed else "completed")
    if task.experiment_run_id is None:
        log_activity(task.user_id, "task", f"Task #{task.id} {task.status}: {task.title[:80]} "
                     f"(quality {result['quality']:.2f}, {'passed' if result['passed'] else 'did not pass'})",
                     f"/tasks/{task.id}")
    db.session.commit()


def run_task(user, text: str, dataset=None, policy: str = "adaptive", options: dict | None = None,
             title: str | None = None) -> Task:
    task = plan_task(user, text, dataset, policy, options, title)
    db.session.commit()
    return execute_task(task)


# ----------------------------------------------------------------------------- approvals & feedback
def review_approval(approval: ApprovalRequest, reviewer, approve: bool, note: str = "") -> Task:
    if approval.status != "pending":
        raise ValidationError("This request has already been reviewed.", status=409)
    approval.status = "approved" if approve else "rejected"
    approval.reviewer_id, approval.reviewer_note, approval.reviewed_at = reviewer.id, note[:1000], utcnow()
    st = approval.subtask
    st.approved = approve
    st.status = "pending"
    log_activity(reviewer.id, "approval", f"{approval.status.capitalize()} LLM call for task #{st.task_id}",
                 f"/tasks/{st.task_id}")
    db.session.commit()
    return execute_task(st.task)


def submit_feedback(subtask: Subtask, value: int, user) -> None:
    if value not in (1, -1):
        raise ValidationError("Feedback must be +1 or -1.", field="value")
    if subtask.capability is None or subtask.status != "completed":
        raise ValidationError("Only completed subtasks can receive feedback.")
    previous = subtask.user_feedback
    subtask.user_feedback = value
    stat = RoutingStat.query.filter_by(capability_id=subtask.capability_id, intent=subtask.intent).first()
    if stat is None:
        stat = RoutingStat(capability_id=subtask.capability_id, intent=subtask.intent, runs=0, successes=0.0,
                           avg_quality=0.0, avg_latency_ms=0.0)
        db.session.add(stat)
    if previous is None:
        stat.runs += 1
        stat.successes += 1.0 if value == 1 else 0.0
    elif previous != value:
        stat.successes += 1.0 if value == 1 else -1.0
    stat.successes = max(0.0, min(float(stat.runs), stat.successes))
    log_activity(user.id, "task", f"{'Upvoted' if value == 1 else 'Downvoted'} {subtask.capability.name} "
                 f"for '{subtask.intent}' (task #{subtask.task_id})", f"/tasks/{subtask.task_id}")
    db.session.commit()


def correct_intent(subtask: Subtask, intent: str, user, valid_intents: set[str]) -> None:
    if intent not in valid_intents:
        raise ValidationError("Unknown intent.", field="intent")
    exists = IntentExample.query.filter_by(text=subtask.description, intent=intent).first()
    if not exists:
        db.session.add(IntentExample(text=subtask.description, intent=intent, source="feedback", user_id=user.id))
    log_activity(user.id, "task", f"Labelled a subtask as '{intent}' - intent classifier will retrain",
                 f"/tasks/{subtask.task_id}")
    db.session.commit()
