"""Plain data types shared by the engine. Nothing here touches the database."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SubtaskSpec:
    key: str
    text: str
    intent: str
    intent_confidence: float
    complexity: float
    depends_on: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Plan:
    domain: str
    intent: str
    intent_confidence: float
    complexity: float
    subtasks: list[SubtaskSpec]
    notes: list[str] = field(default_factory=list)


@dataclass
class ExecContext:
    """Everything an executor may read. Built in the request thread, read-only in workers."""
    dataset: Any = None                 # pandas.DataFrame | None
    dataset_name: str | None = None
    upstream: dict[str, dict] = field(default_factory=dict)   # node_key -> {"output":..., "text":...}
    settings: dict[str, Any] = field(default_factory=dict)
    llm_config: dict[str, Any] = field(default_factory=dict)
    optimizer: Any = None               # PromptOptimizer

    def upstream_text(self, limit: int = 4000) -> str:
        parts = [f"[{k}] {v.get('text', '')}" for k, v in self.upstream.items() if v.get("text")]
        return "\n".join(parts)[:limit]


@dataclass
class ExecResult:
    output: dict[str, Any]
    text: str
    confidence: float
    tokens_in: int = 0
    tokens_out: int = 0
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Candidate:
    key: str
    name: str
    tier: int
    match: float
    history: float
    expected_quality: float
    est_cost: float
    est_latency_ms: float
    utility: float
    pricing: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"key": self.key, "name": self.name, "tier": self.tier, "match": round(self.match, 4),
                "history": round(self.history, 4), "expected_quality": round(self.expected_quality, 4),
                "est_cost": round(self.est_cost, 6), "est_latency_ms": round(self.est_latency_ms, 2),
                "utility": round(self.utility, 4)}


@dataclass
class Attempt:
    key: str
    kind: str              # route | escalate | retry | fallback | reroute
    reason: str
    outcome: str           # success | low_confidence | error | needs_approval
    confidence: float | None = None
    latency_ms: float = 0.0
    error: str | None = None


@dataclass
class SubtaskOutcome:
    status: str                         # completed | failed | awaiting_approval
    capability_key: str | None
    result: ExecResult | None
    attempts: list[Attempt]
    latency_ms: float = 0.0
    cpu_ms: float = 0.0
    cost: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    note: str | None = None
    approval_reason: str | None = None


class CapabilityError(Exception):
    """Raised by an executor when it cannot produce a valid result."""
