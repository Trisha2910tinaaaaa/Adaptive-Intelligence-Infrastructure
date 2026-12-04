"""Tier 0 - deterministic pandas tools over an attached dataset (data-analytics plugin)."""
from __future__ import annotations

import difflib
import re

import numpy as np
import pandas as pd

from ..text_utils import words
from ..types import CapabilityError, ExecResult
from .base import Executor

AGGREGATIONS = {
    "mean": ("average", "mean", "avg"), "sum": ("sum", "total"), "max": ("max", "maximum", "highest", "largest", "top"),
    "min": ("min", "minimum", "lowest", "smallest"), "median": ("median",), "count": ("count", "how many", "number of"),
    "distribution": ("distribution", "breakdown", "value counts", "frequency"),
}
GROUP_RE = re.compile(r"\b(?:by|per|for each|grouped by|group by|across)\s+([\w ]{2,40}?)(?:\s*$|[?.,]|\s+(?:and|where|in)\b)", re.I)
TOP_RE = re.compile(r"\btop\s+(\d+)\b", re.I)
FILTER_RE = re.compile(r"\b(?:where|with|have|has)\s+([\w ]{2,30}?)\s*(>=|<=|>|<|=|==|is|equals?)\s*([\w.\-]+)", re.I)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def match_column(phrase: str, columns: list[str], cutoff: float = 0.8) -> str | None:
    phrase_n = _norm(phrase)
    by_norm = {_norm(c): c for c in columns}
    if phrase_n in by_norm:
        return by_norm[phrase_n]
    for n, c in sorted(by_norm.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(n)}\b", phrase_n):
            return c
    close = difflib.get_close_matches(phrase_n, list(by_norm), n=1, cutoff=cutoff)
    if close:
        return by_norm[close[0]]
    for w in words(phrase_n):
        close = difflib.get_close_matches(w, list(by_norm), n=1, cutoff=0.9)
        if close:
            return by_norm[close[0]]
    return None


def columns_in_text(text: str, columns: list[str]) -> list[str]:
    low = _norm(text)
    found = [c for c in columns if re.search(rf"\b{re.escape(_norm(c))}\b", low)]
    return sorted(found, key=lambda c: low.find(_norm(c)))


def profile_frame(df: pd.DataFrame) -> dict:
    cols = []
    for c in df.columns:
        s = df[c]
        info = {"name": str(c), "dtype": str(s.dtype), "missing": int(s.isna().sum()),
                "missing_pct": round(float(s.isna().mean() * 100), 2), "unique": int(s.nunique(dropna=True))}
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            d = s.describe()
            info.update({k: (None if pd.isna(d.get(k)) else round(float(d.get(k)), 4))
                         for k in ("mean", "std", "min", "max")})
        else:
            top = s.value_counts(dropna=True).head(3)
            info["top_values"] = {str(k): int(v) for k, v in top.items()}
        cols.append(info)
    return {"rows": int(len(df)), "columns": int(df.shape[1]), "column_profiles": cols,
            "duplicate_rows": int(df.duplicated().sum())}


class DatasetProfiler(Executor):
    key, name, tier, plugin = "dataset_profiler", "Dataset Profiler", 0, "data_analytics"
    description = "Shape, types, missing values, duplicates and per-column distributions of the attached dataset."
    intents = frozenset({"profile_data"})
    default_latency_ms = 15.0

    def feasibility(self, spec, ctx):
        return 1.0 if ctx.dataset is not None else 0.0

    def run(self, spec, ctx):
        if ctx.dataset is None:
            raise CapabilityError("No dataset attached")
        prof = profile_frame(ctx.dataset)
        missing = [c for c in prof["column_profiles"] if c["missing"]]
        numeric = [c["name"] for c in prof["column_profiles"] if "mean" in c]
        highlights = [f"{prof['rows']:,} rows x {prof['columns']} columns ({len(numeric)} numeric)",
                      f"{len(missing)} column(s) with missing values" + (
                          f"; worst: {max(missing, key=lambda c: c['missing'])['name']}" if missing else ""),
                      f"{prof['duplicate_rows']} duplicate row(s)"]
        prof["highlights"] = highlights
        return ExecResult(prof, "; ".join(highlights), 1.0)


def _parse_query(text: str, columns: list[str]):
    low = text.lower()
    agg = next((a for a, vocab in AGGREGATIONS.items() if any(re.search(rf"\b{re.escape(v)}\b", low) for v in vocab)), None)
    group = None
    g = GROUP_RE.search(text)
    if g:
        group = match_column(g.group(1), columns)
    mentioned = [c for c in columns_in_text(text, columns) if c != group]
    target = mentioned[0] if mentioned else None
    if target is None:
        # fuzzy single word match (e.g. "salary" vs "salaries")
        for w in words(low):
            c = match_column(w, [c for c in columns if c != group], cutoff=0.85)
            if c:
                target = c
                break
    flt = None
    f = FILTER_RE.search(text)
    if f:
        fcol = match_column(f.group(1), columns)
        if fcol:
            flt = (fcol, f.group(2).lower(), f.group(3))
    top = TOP_RE.search(text)
    return agg, target, group, flt, int(top.group(1)) if top else None


def _apply_filter(df, flt):
    col, op, raw = flt
    series = df[col]
    try:
        value = float(raw)
        series = pd.to_numeric(series, errors="coerce")
    except ValueError:
        value = raw.lower()
        series = series.astype(str).str.lower()
    ops = {">": series > value, "<": series < value, ">=": series >= value, "<=": series <= value}
    mask = ops.get(op, series == value)
    return df[mask]


class DatasetQuery(Executor):
    key, name, tier, plugin = "dataset_query", "Dataset Query Engine", 0, "data_analytics"
    description = "Aggregations (mean/sum/min/max/median/count), group-bys, filters and top-N over dataset columns."
    intents = frozenset({"query_data"})
    default_latency_ms = 10.0

    def feasibility(self, spec, ctx):
        if ctx.dataset is None:
            return 0.0
        agg, target, group, _, _ = _parse_query(spec.text, list(map(str, ctx.dataset.columns)))
        if agg and (target or group):
            return 1.0
        return 0.4 if (target or group) else 0.0

    def run(self, spec, ctx):
        df = ctx.dataset
        if df is None:
            raise CapabilityError("No dataset attached")
        columns = list(map(str, df.columns))
        agg, target, group, flt, top = _parse_query(spec.text, columns)
        if flt:
            df = _apply_filter(df, flt)
        if not agg:
            agg = "distribution" if target and not pd.api.types.is_numeric_dtype(df[target]) else "mean"
        if agg == "distribution" or (agg == "count" and target and not group and not pd.api.types.is_numeric_dtype(df[target])):
            col = target or group
            if not col:
                raise CapabilityError("No column identified for distribution")
            counts = df[col].value_counts(dropna=False).head(top or 15)
            table = [{"value": str(k), "count": int(v), "pct": round(float(v) / max(len(df), 1) * 100, 2)} for k, v in counts.items()]
            text = ", ".join(f"{r['value']}: {r['count']} ({r['pct']}%)" for r in table[:8])
            return ExecResult({"query": {"agg": "distribution", "column": col, "filter": flt}, "table": table,
                               "highlights": [f"Distribution of {col}: {text}"]}, f"Distribution of {col}: {text}", 1.0)
        if agg == "count" and not target:
            if group:
                counts = df.groupby(group, dropna=False).size().sort_values(ascending=False)
                table = [{"group": str(k), "value": int(v)} for k, v in counts.head(top or 25).items()]
                text = ", ".join(f"{r['group']}: {r['value']}" for r in table[:8])
            else:
                table, text = [{"value": int(len(df))}], f"{len(df):,} matching rows"
            return ExecResult({"query": {"agg": "count", "group": group, "filter": flt}, "table": table,
                               "highlights": [f"Count{' by ' + group if group else ''}: {text}"]}, text, 1.0)
        if not target:
            raise CapabilityError("No numeric column identified")
        values = pd.to_numeric(df[target], errors="coerce")
        if values.notna().sum() == 0:
            raise CapabilityError(f"Column '{target}' is not numeric")
        frame = df.assign(**{target: values})
        if top and not group:
            ordered = frame.sort_values(target, ascending=(agg == "min")).head(top)
            table = ordered.replace({np.nan: None}).to_dict(orient="records")
            text = f"Top {top} rows by {target}"
        elif group:
            series = frame.groupby(group, dropna=False)[target].agg(agg).sort_values(ascending=False)
            table = [{"group": str(k), "value": round(float(v), 4)} for k, v in series.head(top or 25).items()]
            text = f"{agg} of {target} by {group}: " + ", ".join(f"{r['group']}: {r['value']:g}" for r in table[:8])
        else:
            val = float(getattr(values, agg)())
            table = [{"value": round(val, 4)}]
            text = f"{agg} of {target} = {val:,.4g}"
        return ExecResult({"query": {"agg": agg, "column": target, "group": group, "filter": flt, "top": top},
                           "table": table, "highlights": [text]}, text, 1.0)


EXECUTORS = [DatasetProfiler(), DatasetQuery()]
