"""Executor contract. Each capability declares its tier, the intents it serves and how well it can
handle a specific subtask (``match`` in [0, 1]). Operational parameters (enabled, pricing, latency
estimates) live in the database Capability table and are edited from the Registry page."""
from __future__ import annotations

from ..types import ExecContext, ExecResult, SubtaskSpec


class Executor:
    key: str = ""
    name: str = ""
    tier: int = 0
    plugin: str = "core"
    description: str = ""
    intents: frozenset[str] = frozenset()
    deterministic: bool = True          # same input -> same output (cache/reliability semantics)
    default_latency_ms: float = 5.0

    def feasibility(self, spec: SubtaskSpec, ctx: ExecContext) -> float:
        """How well this executor can handle the text, independent of the predicted intent."""
        return 1.0

    def match(self, spec: SubtaskSpec, ctx: ExecContext) -> float:
        # Off-intent executors are only considered when the intent classifier itself is unsure;
        # this lets feasibility correct a likely misclassification without hijacking confident routes.
        if spec.intent in self.intents:
            affinity = 1.0
        elif spec.intent_confidence < 0.6:
            affinity = 0.5
        else:
            return 0.0
        feasible = self.feasibility(spec, ctx)
        if feasible <= 0:
            return 0.0
        return round(min(1.0, affinity * feasible), 4)

    def available(self, ctx: ExecContext) -> tuple[bool, str]:
        return True, ""

    def run(self, spec: SubtaskSpec, ctx: ExecContext) -> ExecResult:  # pragma: no cover - interface
        raise NotImplementedError

    def meta(self) -> dict:
        return {"key": self.key, "name": self.name, "tier": self.tier, "plugin": self.plugin,
                "description": self.description, "intents": sorted(self.intents),
                "deterministic": self.deterministic, "default_latency_ms": self.default_latency_ms}
