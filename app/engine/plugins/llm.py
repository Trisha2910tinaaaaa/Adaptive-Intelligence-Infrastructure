"""Tier 3 - Google Gemini LLM adapter (with OpenAI-compatible fallback for Ollama/custom endpoints).

Primary configuration uses GEMINI_API_KEY and GEMINI_MODEL (defaulting to gemini-3.5-flash-lite).
Also supports LLM_API_BASE / LLM_API_KEY / LLM_MODEL for custom or local OpenAI-compatible servers.
When enabled in settings, the base-paper prompt optimizer rewrites verbose filler before the call
while preserving user context so LLM accuracy is never degraded.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

import requests

from ..text_utils import approx_tokens, sentences, words
from ..types import CapabilityError, ExecResult
from .base import Executor

WORKFLOW_SYSTEM_PROMPT = (
    "You are an expert assistant executing a workflow step. Complete the request accurately, thoroughly, "
    "and clearly. Ground factual claims in the provided upstream results or dataset when present, and "
    "state explicitly when information is missing. Do not invent data."
)

DIRECT_SYSTEM_PROMPT = (
    "You are a helpful, accurate AI assistant. Answer the user's request directly, thoughtfully, and "
    "completely. Follow all tone, style, and formatting instructions in the prompt. If information is "
    "missing or uncertain, say so clearly rather than guessing."
)


def normalize_model_name(model: str, base: str = "") -> str:
    """Normalize display names like 'Gemini 2.5 Pro' or 'models/gemini-2.5-flash' to API model IDs."""
    m = (model or "").strip()
    if not m:
        return ""
    if "generativelanguage.googleapis.com" in (base or "").lower() or "gemini" in m.lower():
        if m.lower().startswith("models/"):
            m = m[len("models/"):]
        m = re.sub(r"[\s_]+", "-", m.lower())
        m = re.sub(r"-{2,}", "-", m).strip("-")
    return m


def _is_gemini_native(base: str) -> bool:
    low = (base or "").lower().rstrip("/")
    return "generativelanguage.googleapis.com" in low and not low.endswith("/openai")


def llm_available(cfg: dict) -> tuple[bool, str]:
    host = urlparse(cfg.get("base", "")).hostname or ""
    if not cfg.get("api_key") and host not in {"localhost", "127.0.0.1", "0.0.0.0"}:
        return False, "GEMINI_API_KEY is not set"
    if not cfg.get("model"):
        return False, "GEMINI_MODEL is not set"
    return True, ""


def _extract_error_detail(resp, api_key: str | None) -> str:
    detail = resp.text[:400]
    try:
        err_json = resp.json()
        msg = (err_json.get("error") or {}).get("message")
        if msg:
            detail = str(msg)[:400]
    except ValueError:
        pass
    return detail.replace(api_key or "\0", "***")


def _chat_gemini_native(cfg: dict, model: str, messages: list[dict], max_tokens: int, temperature: float) -> dict:
    headers = {"Content-Type": "application/json", "x-goog-api-key": cfg["api_key"]}
    system_parts = [m["content"] for m in messages if m.get("role") == "system" and m.get("content")]
    contents = [
        {"role": "model" if m.get("role") == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in messages if m.get("role") != "system" and m.get("content")
    ]
    # Gemini 2.5/3/4 thinking models share maxOutputTokens with internal reasoning tokens.
    effective_max = (
        max(int(max_tokens), 2048)
        if any(tag in model for tag in ("2.5", "gemini-3", "gemini-4", "-latest"))
        else int(max_tokens)
    )
    payload: dict = {
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": effective_max},
    }
    if system_parts:
        payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    url = f"{cfg['base'].rstrip('/')}/models/{model}:generateContent"
    try:
        resp = requests.post(url, headers=headers, data=json.dumps(payload), timeout=cfg.get("timeout", 60))
    except requests.RequestException as exc:
        raise CapabilityError(f"Gemini request failed: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        raise CapabilityError(f"Gemini API error {resp.status_code}: {_extract_error_detail(resp, cfg.get('api_key'))}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise CapabilityError("Unexpected Gemini response format") from exc
    candidates = data.get("candidates") or []
    if not candidates:
        block = (data.get("promptFeedback") or {}).get("blockReason")
        if block:
            raise CapabilityError(f"Gemini blocked the request ({block})")
        raise CapabilityError("Gemini returned no candidates")
    cand = candidates[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text_parts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text") and not p.get("thought")]
    content = "\n".join(text_parts).strip()
    if not content and cand.get("finishReason") == "MAX_TOKENS":
        raise CapabilityError("Gemini exhausted output tokens while reasoning; increase LLM max output tokens in Settings")
    usage = data.get("usageMetadata") or {}
    prompt_text = " ".join(m["content"] for m in messages if m.get("content"))
    return {
        "content": content,
        "tokens_in": int(usage.get("promptTokenCount") or approx_tokens(prompt_text)),
        "tokens_out": int(usage.get("candidatesTokenCount") or approx_tokens(content)),
        "usage_reported": bool(usage),
    }


def _chat_openai_compat(cfg: dict, model: str, messages: list[dict], max_tokens: int, temperature: float) -> dict:
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    try:
        resp = requests.post(f"{cfg['base'].rstrip('/')}/chat/completions", headers=headers, data=json.dumps(payload),
                             timeout=cfg.get("timeout", 60))
    except requests.RequestException as exc:
        raise CapabilityError(f"LLM request failed: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        raise CapabilityError(f"LLM API error {resp.status_code}: {_extract_error_detail(resp, cfg.get('api_key'))}")
    try:
        data = resp.json()
        raw_content = data["choices"][0]["message"]["content"]
        content = raw_content if isinstance(raw_content, str) else ""
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise CapabilityError("Unexpected LLM response format") from exc
    usage = data.get("usage") or {}
    prompt_text = " ".join(m["content"] for m in messages if m.get("content"))
    return {"content": content.strip(),
            "tokens_in": int(usage.get("prompt_tokens") or approx_tokens(prompt_text)),
            "tokens_out": int(usage.get("completion_tokens") or approx_tokens(content)),
            "usage_reported": bool(usage)}


def chat(cfg: dict, messages: list[dict], max_tokens: int = 2048, temperature: float = 0.2) -> dict:
    ok, why = llm_available(cfg)
    if not ok:
        raise CapabilityError(f"LLM unavailable: {why}")
    model = normalize_model_name(cfg.get("model", ""), cfg.get("base", ""))
    if _is_gemini_native(cfg.get("base", "")):
        return _chat_gemini_native(cfg, model, messages, max_tokens, temperature)
    return _chat_openai_compat(cfg, model, messages, max_tokens, temperature)


def _dataset_context(ctx, max_rows: int = 5) -> str:
    df = ctx.dataset
    if df is None:
        return ""
    cols = ", ".join(f"{c} ({t})" for c, t in zip(df.columns[:40], df.dtypes.astype(str)[:40]))
    head = df.head(max_rows).to_csv(index=False)[:1500]
    return f"Dataset '{ctx.dataset_name}' with {len(df)} rows. Columns: {cols}\nSample rows:\n{head}"


class LLMExecutor(Executor):
    key, name, tier, plugin = "llm_general", "General LLM (Google Gemini)", 3, "core"
    description = "Google Gemini large language model for open-ended generation, explanation and reasoning."
    intents = frozenset({"explain", "generate", "answer_question", "summarize", "extract_keywords", "optimize_prompt",
                         "transform_text", "calculate", "statistics", "forecast", "predict", "query_data",
                         "profile_data", "detect_anomalies", "cluster_data", "convert_units", "datetime"})
    deterministic = False
    default_latency_ms = 2500.0

    def available(self, ctx):
        return llm_available(ctx.llm_config)

    def feasibility(self, spec, ctx):
        if not self.available(ctx)[0]:
            return 0.0
        # Generalist: decent on everything, best on open-ended and complex requests.
        return round(0.55 + 0.45 * spec.complexity, 4)

    def match(self, spec, ctx):
        feasible = self.feasibility(spec, ctx)
        if spec.intent in {"explain", "generate", "answer_question"}:
            return round(min(1.0, feasible + 0.3), 4)
        return feasible

    def run(self, spec, ctx):
        step = spec.text
        meta: dict = {}
        if ctx.settings.get("optimize_llm_prompts") and ctx.optimizer is not None:
            res = ctx.optimizer.optimize(step)
            preserves_context = (
                res.method != "rule-based"
                or (len(sentences(res.optimized)) >= len(sentences(step))
                    and len(words(res.optimized)) >= 0.65 * max(1, len(words(step))))
            )
            meta = {"prompt_optimizer": {"original_tokens": res.original_tokens, "optimized_tokens": res.optimized_tokens,
                                         "method": res.method, "optimized": res.optimized, "applied": preserves_context}}
            if preserves_context:
                step = res.optimized
        upstream = ctx.upstream_text(limit=int(ctx.settings.get("llm_context_chars", 4000)))
        data_ctx = _dataset_context(ctx)
        if upstream or data_ctx:
            system_prompt = WORKFLOW_SYSTEM_PROMPT
            parts = [f"Task step: {step}"]
            if upstream:
                parts.append(f"Upstream results:\n{upstream}")
            if data_ctx:
                parts.append(data_ctx)
            user_prompt = "\n\n".join(parts)
            temperature = 0.2
        else:
            system_prompt = DIRECT_SYSTEM_PROMPT
            user_prompt = step
            temperature = 0.4 if spec.intent in {"generate", "explain", "answer_question"} else 0.2

        model_shown = normalize_model_name(ctx.llm_config.get("model", ""), ctx.llm_config.get("base", ""))
        reply = chat(
            ctx.llm_config,
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            max_tokens=int(ctx.settings.get("llm_max_tokens", 2048)),
            temperature=temperature,
        )
        if not reply["content"]:
            raise CapabilityError("LLM returned an empty answer")
        meta["usage_reported"] = reply["usage_reported"]
        return ExecResult({"answer": reply["content"], "model": model_shown,
                           "highlights": [reply["content"][:240]]},
                          reply["content"], float(ctx.settings.get("llm_confidence", 0.8)),
                          tokens_in=reply["tokens_in"], tokens_out=reply["tokens_out"], meta=meta)


EXECUTORS = [LLMExecutor()]
