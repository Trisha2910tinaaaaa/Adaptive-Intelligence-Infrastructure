"""Intelligent Efficiency Router: "what is the cheapest capable method?"

For a subtask s and each enabled capability c with match m(c, s) > 0:

    history(c, s)   = Laplace-smoothed success rate of c on s.intent from the feedback store
                      (0.5 when feedback is disabled or there is no history)
    E[quality]      = m * (1 - w_h + w_h * history)
    utility         = w_q * E[quality] - w_c * cost_norm - w_l * latency_norm - w_t * tier / 3

cost_norm / latency_norm are scaled by the largest estimate among the candidates. All weights and
thresholds come from the Settings table. Policies:

* adaptive   - rank by utility; candidates below ``min_expected_quality`` are dropped.
* fixed      - Baseline B: static rule "lowest tier that can handle it" (no cost/latency/feedback terms).
* always_llm - Baseline A: the LLM first; other capabilities only as error fallbacks.
"""
from __future__ import annotations

from .plugins import EXECUTORS
from .types import Candidate, ExecContext, SubtaskSpec


def estimate_tokens(spec: SubtaskSpec, ctx: ExecContext) -> tuple[int, int]:
    from .text_utils import approx_tokens

    tokens_in = approx_tokens(spec.text) + approx_tokens(ctx.upstream_text()) + 120
    if ctx.dataset is not None:
        tokens_in += 400
    return tokens_in, 350


class Router:
    def __init__(self, capabilities: dict[str, dict], stats: dict[tuple[str, str], dict], settings: dict,
                 policy: str = "adaptive", use_feedback: bool = True):
        """capabilities: key -> {"enabled", "tier", "name", "cost_per_call", "cost_per_1k_input",
        "cost_per_1k_output", "est_latency_ms"}; stats: (key, intent) -> {"runs", "successes", "avg_latency_ms"}"""
        self.capabilities = capabilities
        self.stats = stats
        self.settings = settings
        self.policy = policy
        self.use_feedback = use_feedback and policy == "adaptive"

    def _history(self, key: str, intent: str) -> tuple[float, float | None]:
        st = self.stats.get((key, intent))
        if not st or not self.use_feedback:
            return 0.5, None
        rate = (st["successes"] + 1.0) / (st["runs"] + 2.0)
        return rate, (st["avg_latency_ms"] if st["runs"] else None)

    def candidates(self, spec: SubtaskSpec, ctx: ExecContext, exclude: set[str] | None = None) -> list[Candidate]:
        s = self.settings
        exclude = exclude or set()
        raw = []
        for key, profile in self.capabilities.items():
            executor = EXECUTORS.get(key)
            if not executor or not profile.get("enabled") or key in exclude:
                continue
            if not executor.available(ctx)[0]:
                continue
            match = executor.match(spec, ctx)
            if match <= 0:
                continue
            history, hist_latency = self._history(key, spec.intent)
            w_h = float(s.get("history_weight", 0.4))
            expected = match * (1 - w_h + w_h * history)
            t_in, t_out = estimate_tokens(spec, ctx) if profile["tier"] == 3 else (0, 0)
            cost = (profile.get("cost_per_call", 0.0) + t_in / 1000 * profile.get("cost_per_1k_input", 0.0)
                    + t_out / 1000 * profile.get("cost_per_1k_output", 0.0))
            latency = hist_latency if hist_latency is not None else profile.get("est_latency_ms", executor.default_latency_ms)
            raw.append(dict(key=key, name=profile.get("name", executor.name), tier=profile["tier"], match=match,
                            history=history, expected=expected, cost=cost, latency=latency,
                            pricing={k: profile.get(k, 0.0) for k in ("cost_per_call", "cost_per_1k_input", "cost_per_1k_output")}))
        if not raw:
            return []
        max_cost = max(r["cost"] for r in raw) or 1.0
        max_lat = max(r["latency"] for r in raw) or 1.0
        wq, wc = float(s.get("weight_quality", 1.0)), float(s.get("weight_cost", 0.25))
        wl, wt = float(s.get("weight_latency", 0.15)), float(s.get("weight_tier", 0.2))
        out = []
        complex_reasoning = (
            self.policy == "adaptive"
            and spec.complexity >= 0.65
            and spec.intent in {"explain", "generate", "answer_question", "summarize"}
        )
        for r in raw:
            if self.policy == "adaptive":
                tier_pen = wt * r["tier"] / 3
                complexity_boost = 0.35 * spec.complexity if (complex_reasoning and r["tier"] == 3) else 0.0
                utility = wq * r["expected"] - wc * r["cost"] / max_cost - wl * r["latency"] / max_lat - tier_pen + complexity_boost
            elif self.policy == "fixed":
                utility = -r["tier"] + 0.01 * r["match"]       # lowest capable tier first
            else:  # always_llm
                utility = r["tier"] + 0.01 * r["match"]        # LLM first, then strongest remaining
            out.append(Candidate(key=r["key"], name=r["name"], tier=r["tier"], match=r["match"], history=r["history"],
                                 expected_quality=r["expected"], est_cost=r["cost"], est_latency_ms=r["latency"],
                                 utility=utility, pricing=r["pricing"]))
        out.sort(key=lambda c: c.utility, reverse=True)
        if self.policy == "adaptive":
            floor = float(s.get("min_expected_quality", 0.3))
            kept = [c for c in out if c.expected_quality >= floor]
            out = kept or out[:1]
        elif self.policy == "fixed":
            kept = [c for c in out if c.match >= 0.5]
            out = kept or out
        return out

    @staticmethod
    def explain(choice: Candidate, ranked: list[Candidate], policy: str) -> str:
        if policy == "fixed":
            return f"Fixed rule: lowest-tier capable method -> {choice.name} (tier {choice.tier})."
        if policy == "always_llm":
            return (f"Baseline A: always use the most capable model -> {choice.name}"
                    + ("" if choice.tier == 3 else " (no LLM available; strongest available method used)") + ".")
        others = [c for c in ranked if c.key != choice.key]
        why = (f"{choice.name} (tier {choice.tier}) maximises utility {choice.utility:.3f}: "
               f"match {choice.match:.2f}, history {choice.history:.2f}, est. cost ${choice.est_cost:.5f}, "
               f"est. latency {choice.est_latency_ms:.0f} ms")
        if others:
            why += f"; next best {others[0].name} ({others[0].utility:.3f})"
        return why + "."
