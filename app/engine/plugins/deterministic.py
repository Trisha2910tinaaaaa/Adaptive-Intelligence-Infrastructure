"""Tier 0 - deterministic tools. Exact, free and fast; preferred whenever they can solve a subtask."""
from __future__ import annotations

import ast
import math
import operator
import re
import statistics as stats
import unicodedata
from datetime import date, datetime, timedelta

from ..text_utils import has_any, numbers, payload_text
from ..types import CapabilityError, ExecResult
from .base import Executor

# --------------------------------------------------------------------------- calculator
_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
            ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"sqrt": math.sqrt, "log": math.log10, "ln": math.log, "sin": math.sin, "cos": math.cos,
          "tan": math.tan, "abs": abs, "round": round, "exp": math.exp, "factorial": math.factorial,
          "floor": math.floor, "ceil": math.ceil}
_CONSTS = {"pi": math.pi, "e": math.e}
_WORD_OPS = [
    (r"\bsquare root of\s+", "sqrt "), (r"\bcube root of\s+([\d.]+)", r"(\1)**(1/3)"),
    (r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s+of\s+", r"\1/100*"),
    (r"\bto the power of\b", "**"), (r"\braised to\b", "**"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"),
    (r"\bmultiplied by\b|\btimes\b", "*"), (r"\bdivided by\b|\bover\b", "/"), (r"\bplus\b", "+"),
    (r"\bminus\b", "-"), (r"\bmodulo\b|\bmod\b", "%"), (r"(\d)\s*[x×]\s*(?=\d)", r"\1*"), (r"÷", "/"),
    (r"\^", "**"), (r"(\d+)\s*!", r"factorial(\1)"), (r"\b(\d+) factorial\b", r"factorial(\1)"),
    (r"\bfactorial of (\d+)\b", r"factorial(\1)"),
]
_ADD_RE = re.compile(r"\b(?:add|sum)\s+([\d.]+)\s+(?:and|to|with)\s+([\d.]+)", re.I)
_MUL_RE = re.compile(r"\bmultiply\s+([\d.]+)\s+(?:by|and|with)\s+([\d.]+)", re.I)
_DIV_RE = re.compile(r"\bdivide\s+([\d.]+)\s+by\s+([\d.]+)", re.I)
_SUB_RE = re.compile(r"\bsubtract\s+([\d.]+)\s+from\s+([\d.]+)", re.I)
_EXPR_RE = re.compile(r"(?:[a-z]+\s*)?[\d(][\d\s.+\-*/()%a-z,]*[\d)]|(?:sqrt|log|ln|factorial)\s*\(?[\d.]+\)?", re.I)


def _safe_eval(node):
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = _safe_eval(node.left), _safe_eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise CapabilityError("Exponent too large")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_safe_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and len(node.args) == 1:
        arg = _safe_eval(node.args[0])
        if node.func.id == "factorial" and (arg > 500 or arg != int(arg)):
            raise CapabilityError("factorial argument must be an integer <= 500")
        return _FUNCS[node.func.id](int(arg) if node.func.id == "factorial" else arg)
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    raise CapabilityError("Unsupported expression")


def extract_expression(text: str) -> str | None:
    s = text.lower().replace("?", " ")
    for pattern, repl in ((_ADD_RE, r"(\1)+(\2)"), (_MUL_RE, r"(\1)*(\2)"), (_DIV_RE, r"(\1)/(\2)"), (_SUB_RE, r"(\2)-(\1)")):
        s = pattern.sub(repl, s)
    for pattern, repl in _WORD_OPS:
        s = re.sub(pattern, repl, s)
    s = re.sub(r"\b(sqrt|log|ln|sin|cos|tan|abs|exp|floor|ceil)\s+([\d.]+)", r"\1(\2)", s)
    best = None
    for m in _EXPR_RE.finditer(s):
        cand = m.group(0).strip().strip(",")
        cand = re.sub(r"^(?!sqrt|log|ln|sin|cos|tan|abs|exp|floor|ceil|factorial|pi)[a-z]+\s*", "", cand)
        if best is None or len(cand) > len(best):
            best = cand
    if not best or not re.search(r"\d", best):
        return None
    if not re.search(r"[+\-*/%]|sqrt|log|ln|sin|cos|tan|abs|exp|factorial|floor|ceil", best):
        return None
    return best


_CODE_HINT_RE = re.compile(r"\b(?:python|javascript|java|c\+\+|typescript|sql|code|function|script|algorithm|program)\b", re.I)


class Calculator(Executor):
    key, name, tier, plugin = "calculator", "Safe Calculator", 0, "core"
    description = "AST-sandboxed arithmetic: operators, percentages, powers, roots, logs, factorials."
    intents = frozenset({"calculate"})
    default_latency_ms = 1.0

    def feasibility(self, spec, ctx):
        if _CODE_HINT_RE.search(spec.text):
            return 0.0
        expr = extract_expression(spec.text)
        if not expr:
            return 0.0
        try:
            _safe_eval(ast.parse(expr, mode="eval"))
        except Exception:
            return 0.0
        return 1.0

    def run(self, spec, ctx):
        expr = extract_expression(spec.text)
        if not expr:
            raise CapabilityError("No arithmetic expression found")
        try:
            value = _safe_eval(ast.parse(expr, mode="eval"))
        except (SyntaxError, ZeroDivisionError, ValueError, OverflowError) as exc:
            raise CapabilityError(f"Cannot evaluate '{expr}': {exc}") from exc
        if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
            value = int(value)
        shown = f"{value:,.6g}" if isinstance(value, float) else f"{value:,}"
        return ExecResult({"expression": expr, "value": value, "highlights": [f"{expr} = {shown}"]},
                          f"{expr} = {shown}", 1.0)


# --------------------------------------------------------------------------- unit converter
_UNITS = {
    "length": {"m": 1, "meter": 1, "metre": 1, "km": 1000, "kilometer": 1000, "kilometre": 1000, "cm": 0.01,
               "centimeter": 0.01, "mm": 0.001, "millimeter": 0.001, "mi": 1609.344, "mile": 1609.344,
               "ft": 0.3048, "foot": 0.3048, "feet": 0.3048, "in": 0.0254, "inch": 0.0254, "yd": 0.9144, "yard": 0.9144},
    "mass": {"kg": 1, "kilogram": 1, "g": 0.001, "gram": 0.001, "mg": 1e-6, "milligram": 1e-6, "lb": 0.45359237,
             "lbs": 0.45359237, "pound": 0.45359237, "oz": 0.028349523125, "ounce": 0.028349523125, "tonne": 1000, "ton": 1000},
    "time": {"s": 1, "sec": 1, "second": 1, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600,
             "day": 86400, "week": 604800},
    "data": {"b": 1, "byte": 1, "kb": 1024, "kilobyte": 1024, "mb": 1024 ** 2, "megabyte": 1024 ** 2,
             "gb": 1024 ** 3, "gigabyte": 1024 ** 3, "tb": 1024 ** 4, "terabyte": 1024 ** 4},
    "volume": {"l": 1, "liter": 1, "litre": 1, "ml": 0.001, "milliliter": 0.001, "millilitre": 0.001,
               "gal": 3.785411784, "gallon": 3.785411784},
    "speed": {"m/s": 1, "km/h": 1 / 3.6, "kmh": 1 / 3.6, "kph": 1 / 3.6, "mph": 0.44704},
    "temperature": {"c": "C", "celsius": "C", "f": "F", "fahrenheit": "F", "k": "K", "kelvin": "K"},
}
_CONV_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*°?\s*([a-z/]+(?:/[a-z]+)?)\s+(?:to|in|into|as)\s+°?([a-z/]+)", re.I)
_HOWMANY_RE = re.compile(r"how many\s+([a-z/]+)\s+(?:are |is )?(?:in|is|are)\s+(-?\d+(?:\.\d+)?)\s*([a-z/]+)", re.I)


def _unit(u: str):
    u = u.lower().rstrip(".")
    for cat, table in _UNITS.items():
        for cand in (u, u[:-1] if u.endswith("s") else u, u[:-2] if u.endswith("es") else u):
            if cand in table:
                return cat, table[cand]
    return None, None


def _temp(value: float, src: str, dst: str) -> float:
    c = value if src == "C" else (value - 32) * 5 / 9 if src == "F" else value - 273.15
    return c if dst == "C" else c * 9 / 5 + 32 if dst == "F" else c + 273.15


def parse_conversion(text: str):
    m = _CONV_RE.search(text)
    if m:
        return float(m.group(1)), m.group(2), m.group(3)
    m = _HOWMANY_RE.search(text)
    if m:
        return float(m.group(2)), m.group(3), m.group(1)
    return None


class UnitConverter(Executor):
    key, name, tier, plugin = "unit_converter", "Unit Converter", 0, "core"
    description = "Length, mass, time, data size, volume, speed and temperature conversions."
    intents = frozenset({"convert_units"})
    default_latency_ms = 1.0

    def feasibility(self, spec, ctx):
        parsed = parse_conversion(spec.text)
        if not parsed:
            return 0.0
        c1, _ = _unit(parsed[1])
        c2, _ = _unit(parsed[2])
        return 1.0 if c1 and c1 == c2 else 0.0

    def run(self, spec, ctx):
        parsed = parse_conversion(spec.text)
        if not parsed:
            raise CapabilityError("No conversion found")
        value, src, dst = parsed
        cat, f_src = _unit(src)
        cat2, f_dst = _unit(dst)
        if not cat or cat != cat2:
            raise CapabilityError(f"Incompatible units: {src} -> {dst}")
        result = _temp(value, f_src, f_dst) if cat == "temperature" else value * f_src / f_dst
        text = f"{value:g} {src} = {result:,.6g} {dst}"
        return ExecResult({"category": cat, "value": value, "from": src, "to": dst, "result": result,
                           "highlights": [text]}, text, 1.0)


# --------------------------------------------------------------------------- date/time
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|today)\b", re.I)
_SPAN_RE = re.compile(r"(\d+)\s*(day|week|month|year)s?", re.I)


def _parse_dates(text: str) -> list[date]:
    out = []
    for m in _DATE_RE.finditer(text):
        token = m.group(1).lower()
        out.append(date.today() if token == "today" else datetime.strptime(token, "%Y-%m-%d").date())
    return out


class DateTimeTool(Executor):
    key, name, tier, plugin = "datetime_tool", "Date Calculator", 0, "core"
    description = "Date differences, weekday lookup and date arithmetic on ISO dates (YYYY-MM-DD)."
    intents = frozenset({"datetime"})
    default_latency_ms = 1.0

    def feasibility(self, spec, ctx):
        try:
            return 1.0 if _parse_dates(spec.text) else 0.0
        except ValueError:
            return 0.0

    def run(self, spec, ctx):
        text = spec.text.lower()
        try:
            dates = _parse_dates(text)
        except ValueError as exc:
            raise CapabilityError(f"Invalid date: {exc}") from exc
        if not dates:
            raise CapabilityError("No ISO date (YYYY-MM-DD) found")
        span = _SPAN_RE.search(text)
        if len(dates) >= 2:
            delta = (dates[1] - dates[0]).days
            unit = "weeks" if "week" in text else "days"
            value = round(delta / 7, 2) if unit == "weeks" else delta
            msg = f"{value} {unit} between {dates[0]} and {dates[1]}"
            out = {"from": str(dates[0]), "to": str(dates[1]), "days": delta, "value": value, "unit": unit}
        elif span and has_any(text, ("add", "after", "plus", "later", "from", "subtract", "before", "minus", "ago")):
            n, unit = int(span.group(1)), span.group(2).lower()
            days = n * {"day": 1, "week": 7, "month": 30, "year": 365}[unit]
            sign = -1 if has_any(text, ("subtract", "before", "minus", "ago")) else 1
            result = dates[0] + timedelta(days=sign * days)
            approx = " (months/years approximated as 30/365 days)" if unit in {"month", "year"} else ""
            msg = f"{dates[0]} {'+' if sign > 0 else '-'} {n} {unit}(s) = {result} ({result:%A}){approx}"
            out = {"date": str(dates[0]), "offset_days": sign * days, "result": str(result)}
        else:
            msg = f"{dates[0]} is a {dates[0]:%A}"
            out = {"date": str(dates[0]), "weekday": f"{dates[0]:%A}"}
        out["highlights"] = [msg]
        return ExecResult(out, msg, 1.0)


# --------------------------------------------------------------------------- statistics
_STAT_OPS = {
    "mean": ("mean", "average", "avg"), "median": ("median",), "mode": ("mode",),
    "stdev": ("standard deviation", "std", "stdev", "sd"), "variance": ("variance", "var"),
    "sum": ("sum", "total"), "min": ("min", "minimum", "smallest", "lowest"), "max": ("max", "maximum", "largest", "highest"),
    "range": ("range",), "count": ("count", "how many numbers"),
}


class StatisticsTool(Executor):
    key, name, tier, plugin = "statistics_tool", "Descriptive Statistics", 0, "core"
    description = "Mean, median, mode, standard deviation, variance, sum, min/max and range of a list of numbers."
    intents = frozenset({"statistics"})
    default_latency_ms = 1.0

    def _ops(self, text):
        return [op for op, vocab in _STAT_OPS.items() if has_any(text, vocab)]

    def feasibility(self, spec, ctx):
        if _CODE_HINT_RE.search(spec.text):
            return 0.0
        nums = numbers(spec.text)
        if len(nums) < 2:
            return 0.0
        return 1.0 if self._ops(spec.text) or spec.intent == "statistics" else 0.3

    def run(self, spec, ctx):
        nums = numbers(spec.text)
        if len(nums) < 2:
            raise CapabilityError("Need at least two numbers")
        ops = self._ops(spec.text) or list(_STAT_OPS)
        funcs = {"mean": stats.fmean, "median": stats.median, "mode": stats.mode, "stdev": stats.stdev,
                 "variance": stats.variance, "sum": math.fsum, "min": min, "max": max,
                 "range": lambda v: max(v) - min(v), "count": len}
        result = {op: round(funcs[op](nums), 6) for op in ops}
        text = ", ".join(f"{k} = {v:g}" for k, v in result.items())
        return ExecResult({"n": len(nums), "values": nums, "statistics": result,
                           "highlights": [f"Over {len(nums)} values: {text}"]}, text, 1.0)


# --------------------------------------------------------------------------- text transforms
_TEXT_OPS = [
    ("word_count", ("word count", "count the words", "count words", "how many words", "number of words")),
    ("char_count", ("character count", "how many characters", "count characters", "number of characters")),
    ("uppercase", ("uppercase", "upper case", "capital letters", "all caps")),
    ("lowercase", ("lowercase", "lower case")),
    ("title_case", ("title case", "titlecase")),
    ("reverse", ("reverse",)),
    ("sort", ("sort", "alphabetical", "alphabetically")),
    ("dedupe", ("duplicate", "dedupe", "unique")),
    ("emails", ("email",)),
    ("urls", ("url", "link")),
    ("numbers", ("extract the numbers", "extract numbers", "extract all numbers")),
    ("slugify", ("slug", "slugify")),
    ("strip_punct", ("remove punctuation", "strip punctuation")),
]


def _detect_text_op(text: str):
    low = text.lower()
    for op, vocab in _TEXT_OPS:
        if any(v in low for v in vocab):
            return op
    return None


class TextTransformer(Executor):
    key, name, tier, plugin = "text_transformer", "Text Transformer", 0, "core"
    description = "Counting, case changes, reversing, sorting, de-duplication, extraction and slugs."
    intents = frozenset({"transform_text"})
    default_latency_ms = 1.0

    def _target(self, spec, ctx):
        return payload_text(spec.text) or (ctx.upstream_text() if spec.depends_on else None)

    def feasibility(self, spec, ctx):
        return 1.0 if _detect_text_op(spec.text) and self._target(spec, ctx) else 0.0

    def run(self, spec, ctx):
        op, target = _detect_text_op(spec.text), self._target(spec, ctx)
        if not op or not target:
            raise CapabilityError("No supported text operation or target text")
        items = [x.strip() for x in re.split(r"[,\n]", target) if x.strip()]
        if op == "word_count":
            result = len(re.findall(r"\b\w+\b", target))
        elif op == "char_count":
            result = len(target)
        elif op == "uppercase":
            result = target.upper()
        elif op == "lowercase":
            result = target.lower()
        elif op == "title_case":
            result = target.title()
        elif op == "reverse":
            result = target[::-1]
        elif op == "sort":
            result = ", ".join(sorted(items if len(items) > 1 else target.split(), key=str.lower))
        elif op == "dedupe":
            seen, out = set(), []
            for x in (items if len(items) > 1 else target.split()):
                if x.lower() not in seen:
                    seen.add(x.lower())
                    out.append(x)
            result = ", ".join(out)
        elif op == "emails":
            result = re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", target)
        elif op == "urls":
            result = re.findall(r"https?://\S+|www\.\S+", target)
        elif op == "numbers":
            result = numbers(target)
        elif op == "slugify":
            norm = unicodedata.normalize("NFKD", target).encode("ascii", "ignore").decode()
            result = re.sub(r"[^a-z0-9]+", "-", norm.lower()).strip("-")
        else:
            result = re.sub(r"[^\w\s]", "", target)
        text = result if isinstance(result, str) else str(result)
        return ExecResult({"operation": op, "input": target, "result": result,
                           "highlights": [f"{op.replace('_', ' ')}: {text[:200]}"]}, text, 1.0)


# --------------------------------------------------------------------------- evidence narrator
class EvidenceNarrator(Executor):
    """Template-based natural-language summary of upstream results. Cheap but shallow, so it reports a
    modest confidence; under the adaptive policy the router escalates to an LLM when one is configured."""

    key, name, tier, plugin = "evidence_narrator", "Evidence Narrator (template NLG)", 0, "core"
    description = "Compiles a grounded narrative from the highlights produced by upstream analysis steps."
    intents = frozenset({"explain", "answer_question"})
    default_latency_ms = 2.0

    def feasibility(self, spec, ctx):
        has_evidence = any((v.get("output") or {}).get("highlights") for v in ctx.upstream.values())
        if not has_evidence:
            return 0.0
        return max(0.3, 0.9 - 0.5 * spec.complexity)

    def run(self, spec, ctx):
        bullets = []
        for key, value in ctx.upstream.items():
            for h in (value.get("output") or {}).get("highlights", [])[:4]:
                bullets.append(f"- [{key}] {h}")
        if not bullets:
            raise CapabilityError("No upstream evidence to narrate")
        text = (f"Findings relevant to: \"{spec.text}\"\n" + "\n".join(bullets) +
                "\nThese are the measured signals from the analysis steps; causal interpretation requires "
                "domain review.")
        return ExecResult({"evidence": bullets, "highlights": bullets[:3]}, text, ctx.settings.get("narrator_confidence", 0.6))


EXECUTORS = [Calculator(), UnitConverter(), DateTimeTool(), StatisticsTool(), TextTransformer(), EvidenceNarrator()]
