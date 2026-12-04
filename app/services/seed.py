"""Idempotent seeding of reference data: plugins, capability profiles, settings, intent examples."""
from __future__ import annotations

import json
import os
from pathlib import Path

from ..engine.plugins import EXECUTORS, PLUGINS
from ..extensions import db
from ..models import Capability, IntentExample, Plugin
from .settings_service import seed_settings

SEED_INTENTS = Path(__file__).resolve().parent.parent / "engine" / "data" / "seed_intents.json"


def _env_float(name: str) -> float:
    try:
        return float(os.getenv(name, "0") or 0)
    except ValueError:
        return 0.0


def seed_reference_data() -> None:
    plugins = {p.key: p for p in Plugin.query.all()}
    for key, meta in PLUGINS.items():
        if key not in plugins:
            plugins[key] = Plugin(key=key, name=meta["name"], description=meta["description"], keywords=meta["keywords"])
            db.session.add(plugins[key])
    db.session.flush()

    existing = {c.key: c for c in Capability.query.all()}
    for key, ex in EXECUTORS.items():
        if key in existing:
            if key == "llm_general" and existing[key].name != ex.name:
                existing[key].name = ex.name
            continue
        cap = Capability(key=key, name=ex.name, description=ex.description, tier=ex.tier,
                         plugin_id=plugins[ex.plugin].id, est_latency_ms=ex.default_latency_ms)
        if ex.tier == 3:
            # LLM pricing is never assumed: it comes from the environment or is set on the Registry page.
            cap.cost_per_1k_input = _env_float("LLM_PRICE_INPUT_PER_1K")
            cap.cost_per_1k_output = _env_float("LLM_PRICE_OUTPUT_PER_1K")
        db.session.add(cap)

    seed_settings()

    if IntentExample.query.filter_by(source="seed").count() == 0:
        data = json.loads(SEED_INTENTS.read_text(encoding="utf-8"))
        seen = set()
        for intent, examples in data.items():
            if intent.startswith("_"):
                continue
            for text in examples:
                if (text, intent) not in seen:
                    seen.add((text, intent))
                    db.session.add(IntentExample(text=text, intent=intent, source="seed"))
    db.session.commit()
