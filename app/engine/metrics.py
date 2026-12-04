"""Evaluation metrics from the base paper (Sec. III-F / IV-A), implemented without external services.

* TRR (Eq. 2)          = (T_orig - T_opt) / T_orig * 100
* Cost savings (Eq. 3) ~= TRR * C_input
* ROUGE-L              = LCS-based F-measure over lower-cased tokens
* BLEU                 = sentence BLEU-4, uniform weights, epsilon smoothing, brevity penalty
* Semantic similarity  = BERTScore F1 when the optional `bert-score` package is installed and enabled,
                         otherwise TF-IDF cosine similarity (clearly labelled as such - it is NOT BERTScore).
"""
from __future__ import annotations

import math
import os
from collections import Counter
from functools import lru_cache

from .text_utils import TOKEN_RE


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text or "")]


def token_reduction_rate(original_tokens: int, optimized_tokens: int) -> float:
    if original_tokens <= 0:
        return 0.0
    return (original_tokens - optimized_tokens) / original_tokens * 100.0


def estimated_cost_savings(trr_percent: float, input_cost: float) -> float:
    return trr_percent / 100.0 * input_cost


def _lcs(a: list[str], b: list[str]) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1]


def rouge_l(candidate: str, reference: str) -> float:
    c, r = _tokens(candidate), _tokens(reference)
    lcs = _lcs(c, r)
    if lcs == 0:
        return 0.0
    p, rec = lcs / len(c), lcs / len(r)
    return 2 * p * rec / (p + rec)


def bleu(candidate: str, reference: str, max_n: int = 4, epsilon: float = 0.1) -> float:
    c, r = _tokens(candidate), _tokens(reference)
    if not c or not r:
        return 0.0
    log_sum = 0.0
    for n in range(1, max_n + 1):
        c_ngrams = Counter(tuple(c[i:i + n]) for i in range(len(c) - n + 1))
        r_ngrams = Counter(tuple(r[i:i + n]) for i in range(len(r) - n + 1))
        total = max(sum(c_ngrams.values()), 0)
        overlap = sum(min(cnt, r_ngrams[g]) for g, cnt in c_ngrams.items())
        if total == 0:
            precision = epsilon / 1.0
        else:
            precision = overlap / total if overlap > 0 else epsilon / total
        log_sum += math.log(precision) / max_n
    bp = 1.0 if len(c) > len(r) else math.exp(1 - len(r) / len(c))
    return bp * math.exp(log_sum)


def tfidf_cosine(a: str, b: str) -> float:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    if not (a or "").strip() or not (b or "").strip():
        return 0.0
    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit([a, b])
    except ValueError:      # empty vocabulary (e.g. only punctuation)
        return 1.0 if a.strip() == b.strip() else 0.0
    m = vec.transform([a, b])
    return float(cosine_similarity(m[0], m[1])[0, 0])


@lru_cache(maxsize=1)
def _bertscore_available() -> bool:
    if os.getenv("ENABLE_BERTSCORE", "").lower() not in {"1", "true", "yes"}:
        return False
    try:
        import bert_score  # noqa: F401
        return True
    except ImportError:
        return False


def semantic_similarity(a: str, b: str) -> tuple[float, str]:
    """Returns (score, metric_name)."""
    if _bertscore_available():
        from bert_score import score
        _, _, f1 = score([a], [b], lang="en", verbose=False)
        return float(f1[0]), "BERTScore F1"
    return tfidf_cosine(a, b), "TF-IDF cosine"


def numeric_or_text_match(output: str, expected: str) -> float:
    """Correctness against a reference answer: exact numeric match if both are numbers, else similarity."""
    from .text_utils import numbers

    out_nums, exp_nums = numbers(output), numbers(expected)
    if exp_nums and out_nums and len(exp_nums) == 1:
        target = exp_nums[0]
        return 1.0 if any(math.isclose(v, target, rel_tol=1e-3, abs_tol=1e-6) for v in out_nums) else 0.0
    return max(rouge_l(output, expected), tfidf_cosine(output, expected))
