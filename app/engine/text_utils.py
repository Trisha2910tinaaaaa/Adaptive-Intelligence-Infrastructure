"""Small text helpers used across analyzers and executors."""
from __future__ import annotations

import re

TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
# Commas are treated as list separators ("3,4,5"), so thousands separators are not supported.
NUMBER_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
QUOTED_RE = re.compile(r"\"([^\"]+)\"|“([^”]+)”|'([^']{3,})'|`([^`]+)`")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
WORD_RE = re.compile(r"[a-z0-9']+")


def approx_tokens(text: str) -> int:
    """Approximate token count (regex word/punctuation split). Used when no model tokenizer is loaded."""
    return len(TOKEN_RE.findall(text or ""))


def words(text: str) -> list[str]:
    return WORD_RE.findall((text or "").lower())


def numbers(text: str) -> list[float]:
    out = []
    for m in NUMBER_RE.finditer(text or ""):
        try:
            out.append(float(m.group(0)))
        except ValueError:
            continue
    return out


def quoted(text: str) -> str | None:
    m = QUOTED_RE.search(text or "")
    if not m:
        return None
    return next(g for g in m.groups() if g)


def payload_text(text: str) -> str | None:
    """Text the user wants operated on: quoted text, else what follows the first colon."""
    q = quoted(text)
    if q:
        return q
    if ":" in text:
        after = text.split(":", 1)[1].strip()
        if after:
            return after
    return None


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return []
    return [s.strip() for s in SENTENCE_RE.split(text) if s.strip()]


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s%.+\-*/]", " ", (text or "").lower())).strip()


def has_any(text: str, vocabulary) -> bool:
    ws = set(words(text))
    return any((v in ws) if " " not in v else (v in text.lower()) for v in vocabulary)


def count_any(text: str, vocabulary) -> int:
    ws = words(text)
    low = (text or "").lower()
    return sum(1 for v in vocabulary if ((" " in v and v in low) or (" " not in v and v in ws)))
