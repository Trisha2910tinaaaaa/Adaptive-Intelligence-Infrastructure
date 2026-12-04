"""Semantic / result cache helpers. Exact hits use a normalised-text hash; semantic hits use TF-IDF
cosine similarity >= ``cache_similarity`` among entries with the same intent and dataset scope.
Only independent subtasks (no upstream inputs) are cached, so cached outputs never depend on context."""
from __future__ import annotations

import hashlib

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .text_utils import normalize, numbers


def cache_key(text: str, intent: str, scope: str) -> str:
    return hashlib.sha256(f"{intent}|{scope}|{normalize(text)}".encode()).hexdigest()


def best_semantic_match(text: str, candidates: list[tuple[int, str]], threshold: float) -> tuple[int, float] | None:
    """candidates: [(entry_id, normalized_text)]. Returns (entry_id, similarity) or None."""
    query = normalize(text)
    # Paraphrases may hit the cache, but different numbers/operands never may ("2+3" vs "2+4").
    q_nums = numbers(query)
    candidates = [c for c in candidates if numbers(c[1]) == q_nums]
    if not candidates:
        return None
    corpus = [query] + [c[1] for c in candidates]
    try:
        mat = TfidfVectorizer(ngram_range=(1, 2), token_pattern=r"(?u)\b\w+\b").fit_transform(corpus)
    except ValueError:
        return None
    sims = cosine_similarity(mat[0], mat[1:])[0]
    idx = int(sims.argmax())
    if sims[idx] >= threshold:
        return candidates[idx][0], float(sims[idx])
    return None
