"""Base-paper Prompt Optimizer lab: single optimisation, response-level consistency (Algorithm 1) and
batch evaluation over an uploaded CSV, reporting TRR / ROUGE-L / BLEU / similarity like Tables I-III."""
from __future__ import annotations

import io
import statistics

import pandas as pd
from werkzeug.datastructures import FileStorage

from ..engine.metrics import bleu, rouge_l, semantic_similarity, token_reduction_rate
from ..engine.plugins.llm import chat, llm_available
from ..extensions import db
from ..models import OptimizationBatch, PromptOptimization, log_activity
from ..utils.errors import ValidationError
from .runtime import get_optimizer, llm_config
from .settings_service import get_settings

MAX_PROMPT_CHARS = 6000


def _validate_prompt(prompt: str) -> str:
    prompt = (prompt or "").strip()
    if len(prompt) < 5:
        raise ValidationError("Enter a prompt of at least a few words.", field="prompt")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise ValidationError(f"Prompts are limited to {MAX_PROMPT_CHARS:,} characters.", field="prompt")
    return prompt


def score_pair(original: str, optimized: str, orig_tokens: int, opt_tokens: int) -> dict:
    sim, metric = semantic_similarity(original, optimized)
    return {"trr": round(token_reduction_rate(orig_tokens, opt_tokens), 2),
            "rouge_l": round(rouge_l(optimized, original), 4), "bleu": round(bleu(optimized, original), 4),
            "similarity": round(sim, 4), "similarity_metric": metric}


def response_consistency(original: str, optimized: str) -> dict:
    """Algorithm 1, Phase 3: A = LLM(P), B = LLM(P'), S = sim(A, B); success if S > threshold."""
    cfg = llm_config()
    ok, why = llm_available(cfg)
    if not ok:
        return {"available": False, "reason": why}
    threshold = float(get_settings()["consistency_threshold"])
    a = chat(cfg, [{"role": "user", "content": original}])
    b = chat(cfg, [{"role": "user", "content": optimized}])
    s, metric = semantic_similarity(a["content"], b["content"])
    return {"available": True, "model": cfg["model"], "answer_original": a["content"], "answer_optimized": b["content"],
            "similarity": round(s, 4), "metric": metric, "threshold": threshold, "success": s > threshold,
            "tokens": {"original_call": a["tokens_in"], "optimized_call": b["tokens_in"]}}


def optimize_prompt(user, prompt: str, check_consistency: bool = False) -> PromptOptimization:
    prompt = _validate_prompt(prompt)
    res = get_optimizer().optimize(prompt)
    scores = score_pair(res.original, res.optimized, res.original_tokens, res.optimized_tokens)
    consistency = None
    if check_consistency:
        try:
            consistency = response_consistency(res.original, res.optimized)
        except Exception as exc:  # surfaced to the user, not fatal for the optimisation itself
            consistency = {"available": False, "reason": str(exc)[:300]}
    rec = PromptOptimization(user_id=user.id, original=res.original, optimized=res.optimized, method=res.method,
                             tokenizer=res.tokenizer, original_tokens=res.original_tokens,
                             optimized_tokens=res.optimized_tokens, consistency=consistency, **scores)
    db.session.add(rec)
    db.session.commit()
    return rec


def run_batch(user, file: FileStorage | None) -> OptimizationBatch:
    if file is None or not file.filename:
        raise ValidationError("Choose a CSV file.", field="file")
    if not file.filename.lower().endswith(".csv"):
        raise ValidationError("Batch evaluation expects a .csv file.", field="file")
    raw = file.read()
    try:
        df = pd.read_csv(io.BytesIO(raw), encoding_errors="replace")
    except Exception as exc:
        raise ValidationError(f"Could not parse CSV: {exc}", field="file") from None
    cols = {c.lower().strip(): c for c in df.columns}
    if "verbose" not in cols:
        raise ValidationError("The CSV needs a 'verbose' column (optional: 'concise', 'domain').", field="file")
    limit = int(get_settings()["optimizer_batch_limit"])
    df = df.dropna(subset=[cols["verbose"]]).head(limit)
    if df.empty:
        raise ValidationError("No rows with a 'verbose' prompt were found.", field="file")
    optimizer = get_optimizer()
    rows = []
    for _, r in df.iterrows():
        original = str(r[cols["verbose"]]).strip()
        res = optimizer.optimize(original)
        row = {"verbose": original, "optimized": res.optimized, "original_tokens": res.original_tokens,
               "optimized_tokens": res.optimized_tokens, **score_pair(original, res.optimized,
                                                                       res.original_tokens, res.optimized_tokens)}
        if "concise" in cols and pd.notna(r[cols["concise"]]):
            ref = str(r[cols["concise"]])
            row.update({"reference": ref, "rouge_l_ref": round(rouge_l(res.optimized, ref), 4),
                        "bleu_ref": round(bleu(res.optimized, ref), 4)})
        if "domain" in cols and pd.notna(r[cols["domain"]]):
            row["domain"] = str(r[cols["domain"]])
        rows.append(row)

    def mean(key, subset=rows):
        vals = [x[key] for x in subset if x.get(key) is not None]
        return round(statistics.fmean(vals), 4) if vals else None

    summary = {"n": len(rows), "trr_mean": mean("trr"), "similarity_mean": mean("similarity"),
               "rouge_l_mean": mean("rouge_l"), "bleu_mean": mean("bleu"),
               "rouge_l_ref_mean": mean("rouge_l_ref"), "bleu_ref_mean": mean("bleu_ref"),
               "original_tokens_mean": mean("original_tokens"), "optimized_tokens_mean": mean("optimized_tokens"),
               "similarity_metric": rows[0]["similarity_metric"], "method": optimizer.method,
               "tokenizer": optimizer.tokenizer_name, "truncated_to": limit if len(rows) == limit else None}
    domains = sorted({x["domain"] for x in rows if x.get("domain")})
    if domains:
        summary["by_domain"] = [{"domain": d, "n": len(sub), "original_tokens": mean("original_tokens", sub),
                                 "optimized_tokens": mean("optimized_tokens", sub), "trr": mean("trr", sub)}
                                for d in domains for sub in [[x for x in rows if x.get("domain") == d]]]
    batch = OptimizationBatch(user_id=user.id, filename=file.filename[:255], method=optimizer.method,
                              n_rows=len(rows), summary=summary, rows=rows)
    db.session.add(batch)
    db.session.flush()
    log_activity(user.id, "optimizer", f"Batch-evaluated {len(rows)} prompts (mean TRR {summary['trr_mean']}%)",
                 "/optimizer")
    db.session.commit()
    return batch
