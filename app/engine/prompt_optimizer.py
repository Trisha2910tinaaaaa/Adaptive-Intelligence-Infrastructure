"""Directive-preserving prompt optimizer (base paper: Chirasani et al., ETAACT 2026).

P' = f_theta(P) such that |P'| < |P|, Sem(P') ~ Sem(P) and the imperative is preserved, with
outputs starting with an action verb.

Two back-ends:
1. ``flan-t5``  - a fine-tuned Flan-T5 checkpoint (set PROMPT_OPTIMIZER_MODEL to a local path or HF id).
                  Train one with ``scripts/train_prompt_optimizer.py`` (paper config: 10 epochs, batch 16,
                  lr 1e-4). Requires the optional packages in requirements-ml.txt.
2. ``rule-based`` - an engineering fallback implemented for this project. It applies the same
                  transformation constraints (strip politeness/backstory/filler, rewrite the request as an
                  imperative that starts with an action verb) with deterministic rules. It is NOT the paper's
                  model and its scores must not be reported as the paper's results.
"""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass

from .text_utils import approx_tokens, sentences

log = logging.getLogger(__name__)

MODEL_PREFIX = "Optimize prompt: "   # must match scripts/train_prompt_optimizer.py

GREETING_RE = re.compile(r"^(?:hi|hello|hey|greetings|good (?:morning|afternoon|evening))(?: there)?(?: [A-Z][a-z]+)?[,!.]*\s*", re.I)
DEAR_RE = re.compile(r"^dear [^,]{1,40},\s*", re.I)
CLOSING_RES = [re.compile(p, re.I) for p in (
    r"\s*(?:thanks|thank you)(?: so much| very much| a lot)?(?: in advance)?(?: for (?:your|the) help)?[.!]*\s*$",
    r"\s*(?:any|your) help (?:would be|is|will be) (?:greatly |much |really )?appreciated[.!]*\s*$",
    r"\s*i (?:really )?appreciate (?:it|your help)[.!]*\s*$",
    r"\s*cheers[.!]*\s*$",
)]
PLEASANTRY_RE = re.compile(r"\b(?:i hope (?:you(?:'re| are) (?:doing )?well|this (?:message |email )?finds you well)|hope you(?:'re| are) (?:doing )?(?:well|good))[.!,]*\s*", re.I)

REQUEST_PREFIXES = [re.compile(p, re.I) for p in (
    r"^(?:so|okay|ok|well|now|also|and)[, ]+",
    r"^(?:i was|i am|i'm) (?:wondering|hoping) (?:if|whether) (?:you|someone) (?:could|can|would|might)(?: possibly)?(?: please| kindly)?\s+",
    r"^(?:could|can|would|will) you(?: possibly)?(?: please| kindly)?(?: be able to)?(?: help me(?: to)?| help)?\s+",
    r"^(?:is it possible|would it be possible) (?:for you )?to\s+",
    r"^(?:please|kindly)\s+",
    r"^i (?:would like|want|need|'d like|wish|am looking) (?:for )?(?:you )?(?:to )?(?:help me )?(?:to )?(?=\w)",
    r"^(?:help me|assist me)(?: to)?\s+",
)]

QUESTION_RULES = [
    (re.compile(r"^(?:can you )?tell me (?:about |more about )?", re.I), "Explain "),
    (re.compile(r"^what (?:is|are|was|were) the difference between\s+", re.I), "Explain the difference between "),
    (re.compile(r"^what (?:is|are|was|were)\s+", re.I), "Explain "),
    (re.compile(r"^how (?:do|can|should|would|could) (?:i|we|you|one)\s+", re.I), "Explain how to "),
    (re.compile(r"^how (?:does|do|did|is|are)\s+", re.I), "Explain how "),
    (re.compile(r"^why (?:is|are|does|do|did|was|were)\s+", re.I), "Explain why "),
    (re.compile(r"^which\s+", re.I), "Identify which "),
    (re.compile(r"^show me\s+", re.I), "Show "),
    (re.compile(r"^give me\s+", re.I), "Give "),
]

GERUND_VERBS = {"understanding": "Explain", "learning": "Explain", "figuring out": "Determine"}

FILLER_RE = re.compile(
    r"\b(?:basically|actually|really|very|quite|kind of|sort of|literally|honestly|simply|perhaps|maybe|"
    r"somehow|a little bit|a bit|just|if you don't mind|if possible|if you can|for me|as well as possible)\b[,]?\s*",
    re.I,
)
BACKSTORY_START_RE = re.compile(
    r"^(?:i|i'm|i am|i've|i have|my|we|we're|our|so|basically|currently|recently|yesterday|today|"
    r"last (?:week|month|year)|for context|as you know|as a)\b", re.I)
REQUEST_SIGNAL_RE = re.compile(
    r"\b(?:can you|could you|would you|please|need you|want you|help me|i need|i want|i'd like|"
    r"i would like|how (?:do|can|to)|what|why|which|explain|write|create|calculate|list|find|summari[sz]e|"
    r"generate|convert|compare|translate|fix|debug|optimi[sz]e|tell me)\b", re.I)
SPECIFIC_CONTENT_RE = re.compile(r"\d|[\"`“(=]|\.\w{1,4}\b|[A-Z]{2,}|\b[A-Z][a-z]+[A-Z]")


@dataclass
class OptimizeResult:
    original: str
    optimized: str
    method: str
    tokenizer: str
    original_tokens: int
    optimized_tokens: int


def _gerund_to_verb(word: str) -> str:
    w = word.lower()
    if w in GERUND_VERBS:
        return GERUND_VERBS[w]
    stem = w[:-3]
    if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "lsz":
        stem = stem[:-1]                     # running -> run
    elif stem.endswith(("at", "it", "iz", "iv", "ak", "rit", "ut", "os", "ag", "ar", "um")) or stem in {"writ", "us", "mak", "creat", "hav"}:
        stem += "e"                          # writing -> write, creating -> create
    return stem.capitalize()


def _cleanup(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"^[,;:\-\s]+", "", text)
    return text


def _capitalize(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


NEED_THEN_ASK_RE = re.compile(
    r"^(?:i|we) (?:need|want|would like|'d like)\s+(an? .+?),?\s+(?:can|could|would|will) you\s+(?:please\s+)?"
    r"(\w+)\s+(?:it|this|that|one)\b.*$", re.I)
BARE_VERB_MAP = [(re.compile(r"^(?:understand|learn about|learn|know)\s+", re.I), "Explain ")]


def _to_directive(sentence: str) -> str:
    s = FILLER_RE.sub("", sentence.strip())
    s = re.sub(r"\bplease\b,?\s*", "", s, flags=re.I).strip()
    s = re.sub(r"^(?:so|okay|ok|well|now|also|and)[, ]+", "", s, flags=re.I)
    m = NEED_THEN_ASK_RE.match(s)
    if m:   # "I need a Python function that X, can you write it" -> "Write a Python function that X"
        s = f"{m.group(2).capitalize()} {m.group(1)}"
    changed = True
    while changed:                                # strip stacked prefixes: "So, could you please ..."
        changed = False
        for pattern in REQUEST_PREFIXES:
            new = pattern.sub("", s, count=1)
            if new != s:
                s, changed = new.lstrip(" ,"), True
    m = re.match(r"^(?:help|assistance|some help)(?: with| on| in)?\s+(\w+ing(?: out)?)\s+", s, re.I)
    if m:
        s = _gerund_to_verb(m.group(1)) + " " + s[m.end():]
    for pattern, replacement in BARE_VERB_MAP:
        s = pattern.sub(replacement, s, count=1)
    for pattern, replacement in QUESTION_RULES:
        if pattern.search(s):
            s = pattern.sub(replacement, s, count=1)
            break
    s = FILLER_RE.sub("", s)
    s = _cleanup(s)
    if s.endswith("?"):
        s = s[:-1] + "."
    if s and s[-1] not in ".!:":
        s += "."
    return _capitalize(s)


def rule_based_rewrite(prompt: str) -> str:
    text = _cleanup(prompt)
    text = DEAR_RE.sub("", text)
    text = GREETING_RE.sub("", text)
    text = PLEASANTRY_RE.sub("", text)
    for pattern in CLOSING_RES:
        text = pattern.sub("", text)
    kept: list[str] = []
    for sent in sentences(text) or [text]:
        is_request = bool(REQUEST_SIGNAL_RE.search(sent)) or sent.endswith("?")
        if BACKSTORY_START_RE.match(sent) and not is_request:
            # Backstory: drop it unless it carries task-specific content (numbers, quotes, code, names).
            if SPECIFIC_CONTENT_RE.search(sent):
                kept.append(_cleanup(FILLER_RE.sub("", sent)))
            continue
        directive = _to_directive(sent)
        if directive and len(directive) > 1:
            kept.append(directive)
    result = _cleanup(" ".join(kept))
    if not result:
        return _cleanup(prompt)
    return result


class PromptOptimizer:
    """Thread-safe wrapper that lazily loads the optional Flan-T5 checkpoint."""

    def __init__(self, model_path: str = ""):
        self.model_path = model_path
        self._model = None
        self._tokenizer = None
        self._load_error: str | None = None
        self._lock = threading.Lock()
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded or not self.model_path:
            return
        with self._lock:
            if self._loaded:
                return
            try:
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

                self._tokenizer = AutoTokenizer.from_pretrained(self.model_path)
                self._model = AutoModelForSeq2SeqLM.from_pretrained(self.model_path)
                self._model.eval()
                log.info("Loaded prompt optimizer checkpoint %s", self.model_path)
            except Exception as exc:  # optional dependency / bad path -> documented fallback
                self._load_error = f"{type(exc).__name__}: {exc}"
                log.warning("Prompt optimizer model unavailable, using rule-based fallback (%s)", self._load_error)
                self._model = self._tokenizer = None
            self._loaded = True

    @property
    def status(self) -> dict:
        self._ensure_loaded()
        return {"method": self.method, "model_path": self.model_path or None,
                "tokenizer": self.tokenizer_name, "load_error": self._load_error}

    @property
    def method(self) -> str:
        self._ensure_loaded()
        return "flan-t5" if self._model is not None else "rule-based"

    @property
    def tokenizer_name(self) -> str:
        self._ensure_loaded()
        return "t5-sentencepiece" if self._tokenizer is not None else "approx-regex"

    def count_tokens(self, text: str) -> int:
        self._ensure_loaded()
        if self._tokenizer is not None:
            return len(self._tokenizer(text, add_special_tokens=False).input_ids)
        return approx_tokens(text)

    def _generate(self, prompt: str) -> str:
        import torch

        inputs = self._tokenizer(MODEL_PREFIX + prompt, return_tensors="pt", truncation=True, max_length=512)
        with self._lock, torch.no_grad():
            ids = self._model.generate(**inputs, max_new_tokens=128, num_beams=4, early_stopping=True)
        return self._tokenizer.decode(ids[0], skip_special_tokens=True).strip()

    def optimize(self, prompt: str) -> OptimizeResult:
        prompt = (prompt or "").strip()
        self._ensure_loaded()
        if self._model is not None:
            optimized = self._generate(prompt) or prompt
        else:
            optimized = rule_based_rewrite(prompt)
        orig_t, opt_t = self.count_tokens(prompt), self.count_tokens(optimized)
        if opt_t >= orig_t:          # never make a prompt longer
            optimized, opt_t = prompt, orig_t
        return OptimizeResult(prompt, optimized, self.method, self.tokenizer_name, orig_t, opt_t)
