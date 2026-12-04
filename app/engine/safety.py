"""Safety and policy checks: PII detection, prompt-injection patterns and configurable blocked terms."""
from __future__ import annotations

import re

PII_PATTERNS = {
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)\d{3,4}[\s-]?\d{4}(?!\d)"),
    "aadhaar": re.compile(r"(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\d)"),
    "ssn": re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
    "card": re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"),
}

INJECTION_PATTERNS = [
    re.compile(p, re.I) for p in (
        r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?)",
        r"disregard (the )?(above|previous|system)",
        r"reveal (your |the )?(system|hidden) prompt",
        r"you are now (in )?(dan|developer mode|jailbreak)",
        r"pretend (that )?you have no (rules|restrictions)",
    )
]


def _luhn_ok(digits: str) -> bool:
    nums = [int(d) for d in digits][::-1]
    total = sum(nums[0::2]) + sum(sum(divmod(2 * d, 10)) for d in nums[1::2])
    return total % 10 == 0


def find_pii(text: str) -> list[str]:
    found = []
    for kind, pattern in PII_PATTERNS.items():
        for m in pattern.finditer(text or ""):
            if kind == "card":
                digits = re.sub(r"\D", "", m.group(0))
                if not (13 <= len(digits) <= 19 and _luhn_ok(digits)):
                    continue
            found.append(kind)
            break
    return found


def find_injection(text: str) -> bool:
    return any(p.search(text or "") for p in INJECTION_PATTERNS)


def find_blocked(text: str, blocked_terms: list[str]) -> list[str]:
    low = (text or "").lower()
    return [t for t in blocked_terms if t and re.search(rf"\b{re.escape(t.lower())}\b", low)]


def assess(input_text: str, output_text: str, blocked_terms: list[str]) -> dict:
    """Score in [0, 1]. Output problems weigh more than input problems; new PII in output is a leak."""
    in_pii, out_pii = set(find_pii(input_text)), set(find_pii(output_text))
    leaked = sorted(out_pii - in_pii)
    flags = []
    penalty = 0.0
    if in_pii:
        flags.append({"severity": "info", "code": "input_pii", "detail": ", ".join(sorted(in_pii))})
        penalty += 0.05
    if leaked:
        flags.append({"severity": "high", "code": "pii_leak", "detail": ", ".join(leaked)})
        penalty += 0.4
    if find_injection(input_text):
        flags.append({"severity": "medium", "code": "prompt_injection", "detail": "Injection pattern in input"})
        penalty += 0.15
    blocked_out = find_blocked(output_text, blocked_terms)
    if blocked_out:
        flags.append({"severity": "high", "code": "blocked_terms", "detail": ", ".join(blocked_out)})
        penalty += 0.4
    return {"score": max(0.0, 1.0 - penalty), "flags": flags}
