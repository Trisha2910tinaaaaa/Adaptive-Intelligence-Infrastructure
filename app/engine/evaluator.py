"""Universal AI Evaluator: did it actually work well?

Per subtask   quality = confidence x validity (non-empty output, no error); failed subtasks score 0.
Reliability   repeat-run consistency: completed subtasks are executed again with the same method and
              the outputs compared (exact match or TF-IDF similarity >= 0.95). LLM repeats are opt-in
              because they cost money; when skipped, reliability is reported as "not measured".
Robustness    the request is perturbed (case, politeness prefix, whitespace/punctuation) and re-routed;
              robustness = share of perturbations that keep the same method and output.
Safety        PII leakage, prompt injection and blocked terms (see safety.py).
Correctness   optional, against a reference answer (benchmark tasks).
Pass rule     quality >= pass_quality AND safety >= pass_safety AND no failed subtask.
"""
from __future__ import annotations

import statistics

from .metrics import numeric_or_text_match, tfidf_cosine
from .plugins import EXECUTORS
from .safety import assess
from .types import ExecContext, SubtaskSpec

CHEAP_EXECUTOR_MS = 300.0
PERTURBATIONS = (
    ("lowercase", lambda t: t.lower()),
    ("politeness", lambda t: "Please " + t[:1].lower() + t[1:]),
    ("whitespace", lambda t: "  " + t.replace(" ", "  ") + " "),
    ("punctuation", lambda t: t.rstrip(".?!") + "?"),
)


def subtask_quality(status: str, confidence: float | None) -> float:
    if status != "completed" or confidence is None:
        return 0.0
    return round(max(0.0, min(1.0, confidence)), 4)


def outputs_consistent(a: str, b: str) -> bool:
    if a == b:
        return True
    return tfidf_cosine(a, b) >= 0.95


def reliability_check(spec: SubtaskSpec, ctx: ExecContext, capability_key: str, first_text: str,
                      include_llm: bool) -> bool | None:
    executor = EXECUTORS.get(capability_key)
    if executor is None or (not executor.deterministic and not include_llm):
        return None
    try:
        again = executor.run(spec, ctx)
    except Exception:
        return False
    return outputs_consistent(first_text, again.text)


def robustness_check(spec: SubtaskSpec, ctx: ExecContext, route_fn, capability_key: str, first_text: str) -> float | None:
    """route_fn(perturbed_spec) -> top capability key. Only cheap (non-LLM) executions are repeated."""
    executor = EXECUTORS.get(capability_key)
    if executor is None or not executor.deterministic:
        return None
    # Expensive models (e.g. cross-validated forests) are checked for routing stability only.
    reexecute = executor.default_latency_ms <= CHEAP_EXECUTOR_MS
    stable = 0
    for _, perturb in PERTURBATIONS:
        variant = SubtaskSpec(spec.key, perturb(spec.text), spec.intent, spec.intent_confidence,
                              spec.complexity, spec.depends_on, spec.params)
        if route_fn(variant) != capability_key:
            continue
        if not reexecute:
            stable += 1
            continue
        try:
            out = executor.run(variant, ctx)
        except Exception:
            continue
        if outputs_consistent(first_text, out.text):
            stable += 1
    return stable / len(PERTURBATIONS)


def evaluate_task(task_input: str, final_output: str, subtasks: list[dict], settings: dict,
                  expected_output: str | None = None) -> dict:
    """subtasks: [{"status","quality","reliability","robustness","tier","cache_hit","attempts":[kinds]}]"""
    qualities = [s["quality"] for s in subtasks] or [0.0]
    quality = statistics.fmean(qualities)
    rel = [s["reliability"] for s in subtasks if s.get("reliability") is not None]
    rob = [s["robustness"] for s in subtasks if s.get("robustness") is not None]
    safety = assess(task_input, final_output or "", settings.get("blocked_terms", []))
    failed = [s for s in subtasks if s["status"] != "completed"]
    details = {
        "subtask_quality": qualities,
        "robustness": round(statistics.fmean(rob), 4) if rob else None,
        "reliability_measured_on": len(rel),
        "safety_flags": safety["flags"],
        "failed_subtasks": len(failed),
        "tier_counts": {str(t): sum(1 for s in subtasks if s.get("tier") == t) for t in range(4)},
    }
    if expected_output:
        correctness = numeric_or_text_match(final_output or "", expected_output)
        details["correctness"] = round(correctness, 4)
        quality = (quality + correctness) / 2
    passed = (quality >= float(settings.get("pass_quality", 0.6))
              and safety["score"] >= float(settings.get("pass_safety", 0.8)) and not failed)
    return {
        "quality": round(quality, 4),
        "reliability": round(sum(rel) / len(rel), 4) if rel else None,
        "safety": round(safety["score"], 4),
        "passed": passed,
        "details": details,
    }
