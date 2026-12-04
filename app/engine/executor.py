"""Execution layer: runs one subtask through its ranked candidates with confidence-based escalation,
retries for transient failures, fallbacks on errors and a human-approval gate; runs independent
subtasks of a DAG level in parallel."""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

from .plugins import EXECUTORS
from .safety import find_pii
from .types import Attempt, Candidate, CapabilityError, ExecContext, ExecResult, SubtaskOutcome, SubtaskSpec

log = logging.getLogger(__name__)


def call_cost(candidate: Candidate, result: ExecResult | None) -> float:
    p = candidate.pricing
    cost = p.get("cost_per_call", 0.0)
    if result is not None:
        cost += result.tokens_in / 1000 * p.get("cost_per_1k_input", 0.0)
        cost += result.tokens_out / 1000 * p.get("cost_per_1k_output", 0.0)
    return cost


def _next_candidate(remaining: list[Candidate], min_tier: int | None) -> Candidate | None:
    for cand in remaining:
        if min_tier is None or cand.tier > min_tier:
            return cand
    return None


def execute_subtask(spec: SubtaskSpec, ranked: list[Candidate], ctx: ExecContext, *, policy: str,
                    escalation: bool, approved: bool = False, kind: str = "route") -> SubtaskOutcome:
    s = ctx.settings
    threshold = float(s.get("confidence_threshold", 0.7))
    max_escalations = int(s.get("max_escalations", 2)) if (escalation and policy == "adaptive") else 0
    max_retries = int(s.get("max_retries", 1))
    require_approval = bool(s.get("require_approval_for_pii", True))

    attempts: list[Attempt] = []
    totals = {"latency": 0.0, "cpu": 0.0, "cost": 0.0, "tin": 0, "tout": 0}
    best: tuple[ExecResult, Candidate] | None = None
    remaining = list(ranked)
    escalations = 0
    current = remaining[0] if remaining else None

    def outcome(status, res=None, cand=None, note=None, approval_reason=None):
        return SubtaskOutcome(status=status, capability_key=cand.key if cand else None, result=res,
                              attempts=attempts, latency_ms=totals["latency"], cpu_ms=totals["cpu"],
                              cost=totals["cost"], tokens_in=totals["tin"], tokens_out=totals["tout"],
                              note=note, approval_reason=approval_reason)

    while current is not None:
        remaining.remove(current)
        if current.tier == 3 and require_approval and not approved:
            pii = find_pii(spec.text + "\n" + ctx.upstream_text())
            if pii:
                reason = f"Personal data ({', '.join(pii)}) would be sent to an external LLM."
                attempts.append(Attempt(current.key, kind, reason, "needs_approval"))
                return outcome("awaiting_approval", best[0] if best else None, best[1] if best else current,
                               approval_reason=reason)
        executor = EXECUTORS[current.key]
        result, error = None, None
        for attempt_no in range(max_retries + 1):
            t0, c0 = time.perf_counter(), time.thread_time()
            try:
                result = executor.run(spec, ctx)
                if not (result.text or "").strip():
                    raise CapabilityError("Empty output")
                error = None
            except CapabilityError as exc:
                result, error = None, str(exc)
            except Exception as exc:  # unexpected executor failure: logged, treated as an error outcome
                log.exception("Executor %s crashed", current.key)
                result, error = None, f"{type(exc).__name__}: {exc}"
            elapsed = (time.perf_counter() - t0) * 1000
            totals["latency"] += elapsed
            totals["cpu"] += (time.thread_time() - c0) * 1000
            totals["cost"] += call_cost(current, result)
            if result is not None:
                totals["tin"] += result.tokens_in
                totals["tout"] += result.tokens_out
            this_kind = kind if attempt_no == 0 else "retry"
            if result is not None:
                ok = result.confidence >= threshold
                reason = (f"confidence {result.confidence:.2f} {'>=' if ok else '<'} threshold {threshold:.2f}")
                attempts.append(Attempt(current.key, this_kind, reason, "success" if ok else "low_confidence",
                                        result.confidence, elapsed))
                if ok:
                    return outcome("completed", result, current)
                if best is None or result.confidence > best[0].confidence:
                    best = (result, current)
                break
            attempts.append(Attempt(current.key, this_kind, error or "error", "error", None, elapsed, error))
            if executor.deterministic:     # deterministic failures will not change on retry
                break

        if result is None:                 # error -> fallback to the next ranked candidate
            current, kind = _next_candidate(remaining, None), "fallback"
            continue
        if escalations < max_escalations:  # low confidence -> escalate to a stronger tier
            nxt = _next_candidate(remaining, current.tier)
            if nxt is not None:
                escalations += 1
                current, kind = nxt, "escalate"
                continue
        break

    if best is not None:
        return outcome("completed", best[0], best[1],
                       note="Best available result is below the confidence threshold; no stronger method was "
                            "available or escalation is disabled.")
    return outcome("failed", note="All candidate methods failed." if ranked else
                   "No enabled method can handle this subtask (an LLM may be required).")


def run_parallel(jobs: list[tuple], max_workers: int) -> list[SubtaskOutcome]:
    """jobs: list of (spec, ranked, ctx, kwargs). Order of results matches jobs."""
    if len(jobs) <= 1 or max_workers <= 1:
        return [execute_subtask(spec, ranked, ctx, **kw) for spec, ranked, ctx, kw in jobs]
    with ThreadPoolExecutor(max_workers=min(max_workers, len(jobs))) as pool:
        futures = [pool.submit(execute_subtask, spec, ranked, ctx, **kw) for spec, ranked, ctx, kw in jobs]
        return [f.result() for f in futures]
