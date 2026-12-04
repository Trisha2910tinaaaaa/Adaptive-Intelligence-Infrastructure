"""Process-wide engine singletons: trained intent classifier, prompt optimizer, LLM configuration."""
from __future__ import annotations

import threading

from flask import current_app

from ..engine.analyzer import IntentClassifier, TaskAnalyzer
from ..engine.prompt_optimizer import PromptOptimizer
from ..models import IntentExample, Plugin

_lock = threading.Lock()
_state = {"classifier": None, "version": None, "optimizer": None}


def _examples_version() -> tuple:
    from sqlalchemy import func

    from ..extensions import db
    count, last = db.session.query(func.count(IntentExample.id), func.max(IntentExample.id)).one()
    return count, last


def get_classifier() -> IntentClassifier:
    version = _examples_version()
    with _lock:
        if _state["classifier"] is None or _state["version"] != version:
            rows = IntentExample.query.with_entities(IntentExample.text, IntentExample.intent).all()
            _state["classifier"] = IntentClassifier().fit([r.text for r in rows], [r.intent for r in rows])
            _state["version"] = version
        return _state["classifier"]


def get_analyzer() -> TaskAnalyzer:
    plugins = [{"key": p.key, "keywords": p.keywords or []} for p in Plugin.query.filter_by(enabled=True).all()]
    return TaskAnalyzer(get_classifier(), plugins)


def get_optimizer() -> PromptOptimizer:
    with _lock:
        if _state["optimizer"] is None:
            _state["optimizer"] = PromptOptimizer(current_app.config.get("PROMPT_OPTIMIZER_MODEL", ""))
        return _state["optimizer"]


def llm_config() -> dict:
    cfg = current_app.config
    api_key = (cfg.get("LLM_API_KEY") or cfg.get("GEMINI_API_KEY") or "").strip()
    model = (cfg.get("LLM_MODEL") or cfg.get("GEMINI_MODEL") or "").strip()
    base = (cfg.get("LLM_API_BASE") or cfg.get("GEMINI_API_BASE")
            or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    if api_key and not model and "generativelanguage.googleapis.com" in base:
        model = "gemini-3.5-flash-lite"
    return {"base": base, "api_key": api_key, "model": model, "timeout": cfg["LLM_TIMEOUT"]}


def llm_status() -> dict:
    from ..engine.plugins.llm import llm_available

    cfg = llm_config()
    ok, why = llm_available(cfg)
    return {"available": ok, "reason": why, "model": cfg["model"] or None, "base": cfg["base"]}
