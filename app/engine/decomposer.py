"""Universal Orchestrator - goal decomposition.

Splits a request into executable subtasks and infers dependencies:
1. Explicit structure: numbered / bulleted lines become separate subtasks.
2. Sentences and sequencing connectors ("then", "after that", "finally", ";") split further.
3. Context-only sentences ("I have sales data for 2024.") are merged into the next subtask.
4. A subtask that refers back ("it", "the result", "these", ...) depends on the previous one.
5. Dataset investigations ("Analyze this dataset and identify why churn increased") expand into the
   analysis plan from the project proposal: profile -> (anomalies || drivers || segments) -> explanation.
"""
from __future__ import annotations

import difflib
import re

from .analyzer import TaskAnalyzer
from .text_utils import words
from .types import Plan, SubtaskSpec

LIST_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s+(.+)$")
CONNECTOR_RE = re.compile(r"\s*(?:;|,?\s+and then\s+|,\s+then\s+|\s+then\s+(?=[a-z]+\b)|,?\s+after that,?\s+|"
                          r",?\s+afterwards,?\s+|,?\s+finally,?\s+)\s*", re.I)
PAYLOAD_RE = re.compile(r"^[^:\n]{3,120}:\s*\S")
QUOTE_SPAN_RE = re.compile(r"\"[^\"]*\"|“[^”]*”|`[^`]*`")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
ANAPHORA_RE = re.compile(r"\b(it|its|that|this|these|those|them|the result|the results|the output|the answer|"
                         r"above|previous|the findings|the anomalies|the clusters|the segments|the forecast)\b", re.I)
CONTEXT_RE = re.compile(r"^(?:i|i'm|i am|i have|i've|my|we|we have|we're|our|here is|here are|the following|this is|"
                        r"there (?:is|are)|for context)\b", re.I)
ACTION_RE = re.compile(r"\b(calculate|compute|convert|find|detect|identify|explain|why|summari[sz]e|extract|list|"
                       r"forecast|predict|cluster|segment|profile|describe|write|create|generate|draft|optimi[sz]e|"
                       r"compress|count|sort|reverse|show|what|how|which|analy[sz]e|compare|give|tell)\b", re.I)
REQUEST_START_RE = re.compile(
    r"^(?:please\s+|kindly\s+|(?:can|could|would|will)\s+you\s+(?:please\s+)?)?"
    r"(?:calculate|compute|convert|find|detect|identify|explain|why|what|how|which|who|when|where|"
    r"summari[sz]e|extract|list|forecast|predict|cluster|segment|profile|describe|write|create|generate|"
    r"draft|optimi[sz]e|compress|count|sort|reverse|show|analy[sz]e|compare|give|tell|reply|answer|"
    r"rewrite|fix|debug|help|check|evaluate|design)\b",
    re.I,
)
BARE_MATH_RE = re.compile(r"^[\s\d.+\-*/()%^]+$")
INVESTIGATE_RE = re.compile(r"\b(analy[sz]e|investigate|explore|why|insights?|understand|diagnose|root cause|drivers?)\b", re.I)
TARGET_HINT_RE = re.compile(r"\b(?:predict|drivers? of|why|affect(?:s|ing)?|influenc\w*|caus\w*|explain)\b\s+(?:the\s+)?([\w ]{2,40})", re.I)


def _split_segments(text: str) -> tuple[list[str], bool]:
    """Split text into candidate segments. Returns (segments, explicit_structure)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    items = [LIST_ITEM_RE.match(ln) for ln in lines]
    if sum(1 for m in items if m) >= 2:
        header = [ln.strip() for ln, m in zip(lines, items) if not m]
        segs = [m.group(1).strip() for m in items if m]
        if header:   # leading context line(s) such as "Using these numbers 3, 5, 9:"
            segs[0] = " ".join(header) + " " + segs[0]
        return segs, True
    flat = re.sub(r"\s+", " ", text.strip())
    if PAYLOAD_RE.match(flat) and ACTION_RE.search(flat.split(":", 1)[0]):
        return [flat], False   # "Summarize this: <payload>" - the payload is data, never split it
    # Protect quoted spans so punctuation inside quotes does not split the request.
    spans: list[str] = []

    def _hide(m):
        spans.append(m.group(0))
        return f"\x00{len(spans) - 1}\x00"

    hidden = QUOTE_SPAN_RE.sub(_hide, flat)
    restore = lambda s: re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], s)  # noqa: E731
    segments: list[str] = []
    has_connector = False
    for sentence in SENTENCE_SPLIT_RE.split(hidden):
        parts = CONNECTOR_RE.split(sentence)
        if len(parts) > 1:
            has_connector = True
        for part in parts:
            part = restore(part).strip(" ,")
            if part:
                segments.append(part)
    # Multi-paragraph or long prose without explicit lists or sequencing connectors is usually
    # pasted context plus a question; keep it cohesive so the LLM receives the full context.
    if not has_connector and ("\n\n" in text.strip() or len(segments) >= 4):
        return [flat], False
    return segments, has_connector


def _is_actionable(seg: str) -> bool:
    if seg.endswith("?") or REQUEST_START_RE.match(seg):
        return True
    if BARE_MATH_RE.match(seg) and any(ch.isdigit() for ch in seg):
        return True
    return False


def _merge_context(segments: list[str], explicit_structure: bool = False) -> list[str]:
    if explicit_structure:
        # Preserve explicitly delimited steps unless a segment is pure leading context.
        merged: list[str] = []
        carry = ""
        for seg in segments:
            is_context = bool(CONTEXT_RE.match(seg)) and not ACTION_RE.search(seg) and not seg.endswith("?")
            if is_context or len(words(seg)) < 2:
                carry = f"{carry} {seg}".strip()
                continue
            merged.append(f"{carry} {seg}".strip() if carry else seg)
            carry = ""
        if carry:
            merged[-1] = f"{merged[-1]} {carry}" if merged else carry
        return merged

    merged = []
    carry = ""
    for seg in segments:
        if not _is_actionable(seg) or len(words(seg)) < 2:
            carry = f"{carry} {seg}".strip()
            continue
        merged.append(f"{carry} {seg}".strip() if carry else seg)
        carry = ""
    if carry:
        if merged:
            merged[-1] = f"{merged[-1]} {carry}"
        else:
            merged.append(carry)
    return merged


def find_target_column(text: str, columns: list[str]) -> str | None:
    """Best dataset column referenced in the request (fuzzy, underscore/space tolerant)."""
    if not columns:
        return None
    norm = {c: c.lower().replace("_", " ") for c in columns}
    low = text.lower()
    hint = TARGET_HINT_RE.search(text)
    hinted = hint.group(1).lower() if hint else ""
    best, best_score = None, 0.0
    for col, name in norm.items():
        if re.search(rf"\b{re.escape(name)}\b", low) or re.search(rf"\b{re.escape(col.lower())}\b", low):
            score = 1.0 + (0.5 if name in hinted else 0.0) + len(name) / 100
        else:
            score = max((difflib.SequenceMatcher(None, name, w).ratio() for w in words(hinted or low)), default=0)
            score = score if score >= 0.85 else 0.0
        if score > best_score:
            best, best_score = col, score
    return best


class Decomposer:
    def __init__(self, analyzer: TaskAnalyzer, max_subtasks: int = 8):
        self.analyzer = analyzer
        self.max_subtasks = max_subtasks

    def _spec(self, key: str, text: str, has_dataset: bool, intent: str | None = None, deps=None, params=None) -> SubtaskSpec:
        a = self.analyzer.analyze(text, has_dataset)
        return SubtaskSpec(key=key, text=text, intent=intent or a["intent"],
                           intent_confidence=1.0 if intent else a["intent_confidence"],
                           complexity=a["complexity"], depends_on=list(deps or []), params=params or {})

    def _dataset_plan(self, text: str, columns: list[str], has_dataset: bool) -> list[SubtaskSpec]:
        target = find_target_column(text, columns)
        specs = [self._spec("s1", "Profile the dataset: structure, types, missing values and distributions",
                            has_dataset, intent="profile_data")]
        specs.append(self._spec("s2", "Detect anomalous records in the numeric columns", has_dataset,
                                intent="detect_anomalies", deps=["s1"]))
        analysis = ["s2"]
        if target:
            specs.append(self._spec("s3", f"Model the drivers of '{target}' and estimate feature importance",
                                    has_dataset, intent="predict", deps=["s1"], params={"target": target}))
            analysis.append("s3")
        else:
            specs.append(self._spec("s3", "Segment the records into natural clusters", has_dataset,
                                    intent="cluster_data", deps=["s1"]))
            analysis.append("s3")
        specs.append(self._spec(f"s{len(specs) + 1}", text, has_dataset, intent="explain", deps=analysis))
        return specs

    def plan(self, text: str, has_dataset: bool = False, columns: list[str] | None = None) -> Plan:
        overall = self.analyzer.analyze(text, has_dataset)
        notes: list[str] = []
        raw_segments, explicit_structure = _split_segments(text)
        segments = _merge_context(raw_segments, explicit_structure) or [text.strip()]
        if len(segments) > self.max_subtasks:
            notes.append(f"Request split into {len(segments)} parts; merged the tail to respect the "
                         f"limit of {self.max_subtasks} subtasks.")
            segments = segments[: self.max_subtasks - 1] + [" ".join(segments[self.max_subtasks - 1:])]

        if (has_dataset and len(segments) == 1 and INVESTIGATE_RE.search(text)
                and overall["intent"] in {"explain", "profile_data", "predict", "detect_anomalies", "answer_question", "query_data"}):
            specs = self._dataset_plan(text, columns or [], has_dataset)
            notes.append("Dataset investigation expanded into profile -> anomalies/drivers -> explanation plan.")
        else:
            specs = []
            for i, seg in enumerate(segments, 1):
                deps = [f"s{i - 1}"] if i > 1 and ANAPHORA_RE.search(seg) else []
                params = {}
                if has_dataset and columns:
                    target = find_target_column(seg, columns)
                    if target:
                        params["target"] = target
                specs.append(self._spec(f"s{i}", seg, has_dataset, deps=deps, params=params))
        return Plan(domain=overall["domain"], intent=overall["intent"],
                    intent_confidence=overall["intent_confidence"], complexity=overall["complexity"],
                    subtasks=specs, notes=notes)
