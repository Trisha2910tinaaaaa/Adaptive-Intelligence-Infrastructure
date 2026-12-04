"""Tier 2 - lightweight NLP models: the base-paper prompt optimizer, TextRank summarisation and
TF-IDF keyphrase extraction. All run locally on CPU."""
from __future__ import annotations

import re

import networkx as nx
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..metrics import tfidf_cosine, token_reduction_rate
from ..text_utils import has_any, payload_text, sentences
from ..types import CapabilityError, ExecResult
from .base import Executor


def _source_text(spec, ctx) -> str | None:
    return payload_text(spec.text) or (ctx.upstream_text() if spec.depends_on else None)


class PromptOptimizerExecutor(Executor):
    key, name, tier, plugin = "prompt_optimizer", "Prompt Optimizer (Flan-T5 / rule-based)", 2, "research"
    description = ("Directive-preserving prompt rewriting from the base paper. Uses a fine-tuned Flan-T5 checkpoint "
                   "when configured, otherwise the documented rule-based fallback. Confidence = similarity(P, P').")
    intents = frozenset({"optimize_prompt"})
    default_latency_ms = 30.0

    def feasibility(self, spec, ctx):
        instruction = spec.text.split(":", 1)[0]
        asks = has_any(instruction, ("prompt", "compress", "shorten", "optimize", "optimise", "tokens", "concise"))
        return 1.0 if _source_text(spec, ctx) and asks else 0.0

    def run(self, spec, ctx):
        text = _source_text(spec, ctx)
        if not text or ctx.optimizer is None:
            raise CapabilityError("Provide the prompt to optimise after a colon or in quotes")
        res = ctx.optimizer.optimize(text)
        trr = token_reduction_rate(res.original_tokens, res.optimized_tokens)
        sim = tfidf_cosine(res.original, res.optimized)
        highlights = [f"Tokens {res.original_tokens} -> {res.optimized_tokens} (TRR {trr:.1f}%) via {res.method}"]
        return ExecResult({"original": res.original, "optimized": res.optimized, "method": res.method,
                           "tokenizer": res.tokenizer, "original_tokens": res.original_tokens,
                           "optimized_tokens": res.optimized_tokens, "trr": round(trr, 2),
                           "similarity": round(sim, 4), "highlights": highlights},
                          res.optimized, round(sim, 4), meta={"trr": trr})


class TextRankSummarizer(Executor):
    key, name, tier, plugin = "textrank_summarizer", "TextRank Extractive Summariser", 2, "research"
    description = ("Graph-based extractive summary: TF-IDF sentence similarity + PageRank. Confidence = share of "
                   "document TF-IDF mass covered by the selected sentences.")
    intents = frozenset({"summarize"})
    default_latency_ms = 40.0

    def feasibility(self, spec, ctx):
        text = _source_text(spec, ctx)
        if not text:
            return 0.0
        n = len(sentences(text))
        return 1.0 if n >= 3 else 0.4 if n == 2 else 0.0

    def run(self, spec, ctx):
        text = _source_text(spec, ctx)
        sents = sentences(text or "")
        if len(sents) < 2:
            raise CapabilityError("Need at least two sentences to summarise")
        m = re.search(r"(\d+)\s+sentences?", spec.text, re.I)
        k = int(m.group(1)) if m else max(1, min(3, round(len(sents) * 0.3)))
        k = min(k, len(sents) - 1) if len(sents) > 1 else 1
        tfidf = TfidfVectorizer(stop_words="english", sublinear_tf=True).fit_transform(sents)
        sim = cosine_similarity(tfidf)
        np.fill_diagonal(sim, 0)
        ranks = nx.pagerank(nx.from_numpy_array(sim))
        chosen = sorted(sorted(ranks, key=ranks.get, reverse=True)[:k])
        summary = " ".join(sents[i] for i in chosen)
        weights = np.asarray(tfidf.sum(axis=1)).ravel()
        coverage = float(weights[chosen].sum() / weights.sum()) if weights.sum() else 0.0
        confidence = round(min(0.95, 0.5 + coverage), 4)
        return ExecResult({"summary": summary, "sentences_in": len(sents), "sentences_out": k,
                           "selected": chosen, "coverage": round(coverage, 4),
                           "highlights": [f"Summary ({k}/{len(sents)} sentences): {summary[:240]}"]},
                          summary, confidence)


class KeywordExtractor(Executor):
    key, name, tier, plugin = "keyword_extractor", "TF-IDF Keyphrase Extractor", 2, "research"
    description = "Ranks 1-3 word phrases by TF-IDF weight across the document's sentences."
    intents = frozenset({"extract_keywords"})
    default_latency_ms = 25.0

    def feasibility(self, spec, ctx):
        text = _source_text(spec, ctx)
        return 1.0 if text and len(text.split()) >= 8 else 0.0

    def run(self, spec, ctx):
        text = _source_text(spec, ctx)
        if not text:
            raise CapabilityError("Provide text after a colon or in quotes")
        docs = sentences(text) or [text]
        try:
            vec = TfidfVectorizer(ngram_range=(1, 3), stop_words="english", sublinear_tf=True)
            mat = vec.fit_transform(docs)
        except ValueError as exc:
            raise CapabilityError("Not enough content words") from exc
        scores = np.asarray(mat.sum(axis=0)).ravel()
        terms = vec.get_feature_names_out()
        order = np.argsort(scores)[::-1]
        picked: list[tuple[str, float]] = []
        for i in order:
            term = terms[i]
            if any(term in p or p in term for p, _ in picked):
                continue
            picked.append((term, float(scores[i])))
            if len(picked) == 10:
                break
        top = max((s for _, s in picked), default=1.0)
        keywords = [{"term": t, "score": round(s / top, 4)} for t, s in picked]
        text_out = ", ".join(k["term"] for k in keywords)
        confidence = 0.8 if len(docs) >= 3 else 0.6
        return ExecResult({"keywords": keywords, "highlights": [f"Key terms: {text_out}"]}, text_out, confidence)


EXECUTORS = [PromptOptimizerExecutor(), TextRankSummarizer(), KeywordExtractor()]
