"""Task Analysis module: identifies domain, intent and complexity of an incoming request.

* Intent  - classical ML: TF-IDF (word 1-2 grams + char 2-4 grams) -> multinomial logistic regression,
            trained on labelled examples stored in the database (seed + user corrections).
* Domain  - keyword scoring against the enabled domain plugins' vocabularies.
* Complexity - an interpretable score in [0, 1] combining length, reasoning/open-endedness cues and
               classifier uncertainty. Weights are documented below and exposed in the UI.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from .text_utils import approx_tokens, count_any, numbers

REASONING_CUES = ("why", "explain", "compare", "analyze", "analyse", "design", "evaluate", "justify", "reason",
                  "recommend", "strategy", "implications", "trade-off", "tradeoff", "pros", "cons", "essay",
                  "story", "write", "create", "generate", "plan", "interpret", "argue", "critique", "draft")
COMPLEXITY_WEIGHTS = {"length": 0.30, "reasoning": 0.35, "uncertainty": 0.20, "open_ended": 0.15}
ARITHMETIC_RE = re.compile(r"^[\s\d.+\-*/()%^]+$")
PAYLOAD_SPLIT_RE = re.compile(r"^([^:\n]{3,120}):\s*\S.{40,}", re.S)


@dataclass
class IntentPrediction:
    intent: str
    confidence: float
    distribution: dict[str, float]


class IntentClassifier:
    def __init__(self):
        self.pipeline: Pipeline | None = None
        self.labels: list[str] = []
        self.n_examples = 0

    def fit(self, texts: list[str], labels: list[str]) -> "IntentClassifier":
        if len(set(labels)) < 2:
            raise ValueError("Intent classifier needs at least two intents")
        features = FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, lowercase=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True, lowercase=True)),
        ])
        self.pipeline = Pipeline([("features", features),
                                  ("clf", LogisticRegression(C=8.0, max_iter=3000, class_weight="balanced"))])
        self.pipeline.fit(texts, labels)
        self.labels = list(self.pipeline.classes_)
        self.n_examples = len(texts)
        return self

    def predict(self, text: str) -> IntentPrediction:
        if ARITHMETIC_RE.match(text or "") and numbers(text):
            # A bare arithmetic expression is unambiguous; no need to consult the model.
            return IntentPrediction("calculate", 0.99, {"calculate": 0.99})
        probs = self.pipeline.predict_proba([text])[0]
        order = np.argsort(probs)[::-1]
        dist = {self.labels[i]: float(probs[i]) for i in order[:5]}
        best = self.labels[order[0]]
        return IntentPrediction(best, float(probs[order[0]]), dist)


def classify_domain(text: str, plugins: list[dict], has_dataset: bool) -> str:
    """plugins: [{"key":..., "keywords":[...]}]. Highest keyword hit count wins."""
    best, best_score = "general", 0.0
    for plugin in plugins:
        score = float(count_any(text, plugin.get("keywords", [])))
        if has_dataset and plugin["key"] == "data_analytics":
            score += 1.5
        if score > best_score:
            best, best_score = plugin["key"], score
    return best


def estimate_complexity(text: str, intent_confidence: float) -> tuple[float, dict]:
    tokens = approx_tokens(text)
    features = {
        "length": min(1.0, tokens / 80.0),
        "reasoning": min(1.0, count_any(text, REASONING_CUES) / 3.0),
        "uncertainty": max(0.0, 1.0 - intent_confidence),
        "open_ended": 0.0 if numbers(text) else 1.0,
    }
    score = sum(COMPLEXITY_WEIGHTS[k] * v for k, v in features.items())
    return round(min(1.0, max(0.0, score)), 4), features


def complexity_level(score: float) -> str:
    return "low" if score < 0.35 else "medium" if score < 0.65 else "high"


class TaskAnalyzer:
    def __init__(self, classifier: IntentClassifier, plugins: list[dict]):
        self.classifier = classifier
        self.plugins = plugins

    def analyze(self, text: str, has_dataset: bool = False) -> dict:
        # "Summarize this: <long payload>" -> the instruction, not the payload, carries the intent.
        m = PAYLOAD_SPLIT_RE.match(text or "")
        pred = self.classifier.predict(m.group(1) if m else text)
        complexity, features = estimate_complexity(text, pred.confidence)
        return {
            "intent": pred.intent,
            "intent_confidence": round(pred.confidence, 4),
            "intent_distribution": pred.distribution,
            "domain": classify_domain(text, self.plugins, has_dataset),
            "complexity": complexity,
            "complexity_level": complexity_level(complexity),
            "complexity_features": {k: round(v, 3) for k, v in features.items()},
            "entropy": round(-sum(p * math.log(p + 1e-12) for p in pred.distribution.values()), 4),
        }
