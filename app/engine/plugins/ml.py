"""Tier 1 - classical machine learning (scikit-learn). Every confidence value is derived from a
measurement on the user's own data (stability, silhouette, R^2, cross-validation) - never invented."""
from __future__ import annotations

import re
from itertools import combinations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest, RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import silhouette_score
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_score
from sklearn.preprocessing import StandardScaler

from ..text_utils import numbers
from ..types import CapabilityError, ExecResult
from .base import Executor
from .data_tools import columns_in_text, match_column

MAX_ROWS = 20000
SEED = 42


def numeric_frame(df: pd.DataFrame, limit_cols: int = 30) -> pd.DataFrame:
    num = df.select_dtypes(include=[np.number]).copy()
    id_like = [c for c in num.columns if re.search(r"(^|_)id$", str(c).lower()) or num[c].nunique() == len(num)]
    num = num.drop(columns=id_like)
    num = num.loc[:, num.std(numeric_only=True).fillna(0) > 0]
    return num.iloc[:, :limit_cols]


def _sample(df: pd.DataFrame) -> pd.DataFrame:
    return df.sample(MAX_ROWS, random_state=SEED) if len(df) > MAX_ROWS else df


class AnomalyDetector(Executor):
    key, name, tier, plugin = "anomaly_detector", "Isolation Forest Anomaly Detector", 1, "data_analytics"
    description = ("Isolation Forest over numeric columns (or a number list). Confidence = mean pairwise Jaccard "
                   "stability of the anomaly set across three random seeds.")
    intents = frozenset({"detect_anomalies"})
    default_latency_ms = 250.0

    def _data(self, spec, ctx):
        if ctx.dataset is not None:
            num = numeric_frame(ctx.dataset)
            if num.shape[1] >= 1 and len(num.dropna()) >= 10:
                return num.dropna(), "dataset"
        vals = numbers(spec.text)
        if len(vals) >= 8:
            return pd.DataFrame({"value": vals}), "text"
        return None, None

    def feasibility(self, spec, ctx):
        data, _ = self._data(spec, ctx)
        return 1.0 if data is not None else 0.0

    def run(self, spec, ctx):
        data, source = self._data(spec, ctx)
        if data is None:
            raise CapabilityError("Need a dataset with numeric columns or at least 8 numbers")
        data = _sample(data)
        X = StandardScaler().fit_transform(data.values)
        sets, scores = [], None
        for seed in (0, 1, 2):
            model = IsolationForest(n_estimators=200, contamination="auto", random_state=seed).fit(X)
            pred = model.predict(X)
            sets.append(set(np.where(pred == -1)[0]))
            if seed == 0:
                scores = -model.score_samples(X)
        jacc = [len(a & b) / len(a | b) if (a | b) else 1.0 for a, b in combinations(sets, 2)]
        stability = float(np.mean(jacc))
        anomalies = sorted(sets[0], key=lambda i: -scores[i])
        med = data.median()
        mad = (data - med).abs().median().replace(0, np.nan)
        top_rows = []
        for i in anomalies[:10]:
            row = data.iloc[i]
            z = ((row - med) / mad).abs().sort_values(ascending=False)
            drivers = [f"{c}={row[c]:g}" for c in z.index[:2] if pd.notna(z[c])]
            top_rows.append({"row": int(data.index[i]), "score": round(float(scores[i]), 4), "drivers": drivers})
        share = len(anomalies) / len(data) * 100
        driver_counts = pd.Series([d.split("=")[0] for r in top_rows for d in r["drivers"]]).value_counts()
        highlights = [f"{len(anomalies)} anomalous records out of {len(data):,} ({share:.1f}%)",
                      f"Detection stability across seeds (Jaccard): {stability:.2f}"]
        if len(driver_counts):
            highlights.append("Columns most often deviating in top anomalies: " + ", ".join(driver_counts.index[:3]))
        return ExecResult({"source": source, "n_rows": int(len(data)), "n_anomalies": len(anomalies),
                           "anomaly_pct": round(share, 2), "stability": round(stability, 4),
                           "columns": list(map(str, data.columns)), "top_anomalies": top_rows,
                           "highlights": highlights}, "; ".join(highlights), round(stability, 4))


class Clusterer(Executor):
    key, name, tier, plugin = "clusterer", "K-Means Segmenter", 1, "data_analytics"
    description = "K-Means over standardised numeric columns; k chosen by silhouette (2-6). Confidence maps silhouette to [0.4, 1]."
    intents = frozenset({"cluster_data"})
    default_latency_ms = 400.0

    def feasibility(self, spec, ctx):
        if ctx.dataset is None:
            return 0.0
        num = numeric_frame(ctx.dataset)
        return 1.0 if num.shape[1] >= 2 and len(num.dropna()) >= 20 else 0.0

    def run(self, spec, ctx):
        if ctx.dataset is None:
            raise CapabilityError("No dataset attached")
        data = _sample(numeric_frame(ctx.dataset).dropna())
        if data.shape[1] < 2 or len(data) < 20:
            raise CapabilityError("Need >= 2 numeric columns and >= 20 complete rows")
        X = StandardScaler().fit_transform(data.values)
        sample_idx = np.random.default_rng(SEED).choice(len(X), size=min(len(X), 3000), replace=False)
        best = None
        for k in range(2, min(6, len(X) - 1) + 1):
            km = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit(X)
            sil = silhouette_score(X[sample_idx], km.labels_[sample_idx])
            if best is None or sil > best[1]:
                best = (km, sil, k)
        km, sil, k = best
        labels = pd.Series(km.labels_, index=data.index)
        profiles = []
        overall = data.mean()
        for c in range(k):
            part = data[labels == c]
            diff = ((part.mean() - overall) / data.std().replace(0, np.nan)).dropna().sort_values(key=abs, ascending=False)
            profiles.append({"cluster": c, "size": int(len(part)), "share_pct": round(len(part) / len(data) * 100, 1),
                             "distinctive": [f"{col} {'high' if v > 0 else 'low'} ({v:+.2f} sd)" for col, v in diff.head(3).items()]})
        confidence = round(0.4 + 0.6 * max(0.0, float(sil)), 4)
        highlights = [f"{k} segments found (silhouette {sil:.2f})"] + [
            f"Segment {p['cluster']} ({p['share_pct']}%): {', '.join(p['distinctive'][:2])}" for p in profiles[:3]]
        return ExecResult({"k": k, "silhouette": round(float(sil), 4), "profiles": profiles,
                           "highlights": highlights}, "; ".join(highlights), confidence)


class TrendForecaster(Executor):
    key, name, tier, plugin = "trend_forecaster", "Linear Trend Forecaster", 1, "data_analytics"
    description = "Ordinary least squares trend over a sequence; forecasts N steps. Confidence = in-sample R^2."
    intents = frozenset({"forecast"})
    default_latency_ms = 20.0

    def _series(self, spec, ctx):
        vals = numbers(spec.text)
        horizon_m = re.search(r"next\s+(\d+)", spec.text, re.I)
        horizon = int(horizon_m.group(1)) if horizon_m else 3
        if horizon_m:
            vals = [v for v in vals if v != float(horizon_m.group(1))] if len(vals) > 4 else vals
        if len(vals) >= 4:
            return np.array(vals, dtype=float), "values from request", min(horizon, 24)
        if ctx.dataset is not None:
            cols = [c for c in columns_in_text(spec.text, list(map(str, ctx.dataset.columns)))
                    if pd.api.types.is_numeric_dtype(ctx.dataset[c])]
            if cols:
                s = pd.to_numeric(ctx.dataset[cols[0]], errors="coerce").dropna()
                if len(s) >= 4:
                    return s.values.astype(float), f"column '{cols[0]}'", min(horizon, 24)
        return None, None, horizon

    def feasibility(self, spec, ctx):
        series, _, _ = self._series(spec, ctx)
        return 1.0 if series is not None else 0.0

    def run(self, spec, ctx):
        y, source, horizon = self._series(spec, ctx)
        if y is None:
            raise CapabilityError("Need at least 4 sequential values")
        x = np.arange(len(y)).reshape(-1, 1)
        model = LinearRegression().fit(x, y)
        r2 = float(model.score(x, y))
        future = model.predict(np.arange(len(y), len(y) + horizon).reshape(-1, 1))
        slope = float(model.coef_[0])
        text = (f"Trend {'+' if slope >= 0 else ''}{slope:.4g} per step (R^2 {r2:.2f}); next {horizon}: "
                + ", ".join(f"{v:.4g}" for v in future))
        return ExecResult({"source": source, "n": int(len(y)), "slope": slope, "intercept": float(model.intercept_),
                           "r2": round(r2, 4), "forecast": [round(float(v), 4) for v in future],
                           "history": [float(v) for v in y[-50:]], "highlights": [text]},
                          text, round(max(0.0, min(1.0, r2)), 4))


class PredictiveModeler(Executor):
    key, name, tier, plugin = "predictive_modeler", "Random Forest Driver Analysis", 1, "data_analytics"
    description = ("Trains a Random Forest on the dataset to predict a target column. Reports cross-validated "
                   "balanced accuracy (classification) or R^2 (regression) and impurity feature importances.")
    intents = frozenset({"predict"})
    default_latency_ms = 1500.0

    def _target(self, spec, ctx):
        if ctx.dataset is None:
            return None
        cols = list(map(str, ctx.dataset.columns))
        if spec.params.get("target") in cols:
            return spec.params["target"]
        m = re.search(r"\b(?:predict|drivers? of|forecast|model|influenc\w* on|affect\w*)\s+(?:the\s+)?([\w ]{2,30})", spec.text, re.I)
        if m:
            col = match_column(m.group(1), cols)
            if col:
                return col
        mentioned = columns_in_text(spec.text, cols)
        return mentioned[0] if mentioned else None

    def feasibility(self, spec, ctx):
        target = self._target(spec, ctx)
        return 1.0 if target and ctx.dataset[target].nunique(dropna=True) >= 2 and len(ctx.dataset) >= 30 else 0.0

    def run(self, spec, ctx):
        target = self._target(spec, ctx)
        if not target:
            raise CapabilityError("Could not identify a target column in the dataset")
        df = _sample(ctx.dataset.dropna(subset=[target]))
        y_raw = df[target]
        X = df.drop(columns=[target])
        drop = [c for c in X.columns if re.search(r"(^|_)id$", str(c).lower())
                or (not pd.api.types.is_numeric_dtype(X[c]) and X[c].nunique() > min(50, 0.5 * len(X)))]
        X = X.drop(columns=drop)
        X = pd.get_dummies(X, dummy_na=False, drop_first=False)
        X = X.apply(pd.to_numeric, errors="coerce").fillna(X.median(numeric_only=True)).fillna(0)
        if X.shape[1] == 0:
            raise CapabilityError("No usable feature columns")
        is_class = (not pd.api.types.is_numeric_dtype(y_raw)) or y_raw.nunique() <= 10
        folds = 5 if len(df) >= 100 else 3
        if is_class:
            y = y_raw.astype(str)
            if y.value_counts().min() < folds:
                folds = max(2, int(y.value_counts().min()))
            model = RandomForestClassifier(n_estimators=200, random_state=SEED, n_jobs=1, class_weight="balanced")
            cv = StratifiedKFold(folds, shuffle=True, random_state=SEED)
            scores = cross_val_score(model, X, y, cv=cv, scoring="balanced_accuracy")
            metric = "balanced_accuracy"
        else:
            y = pd.to_numeric(y_raw, errors="coerce")
            model = RandomForestRegressor(n_estimators=200, random_state=SEED, n_jobs=1)
            scores = cross_val_score(model, X, y, cv=KFold(folds, shuffle=True, random_state=SEED), scoring="r2")
            metric = "r2"
        model.fit(X, y)
        imp = pd.Series(model.feature_importances_, index=X.columns).sort_values(ascending=False)
        # Collapse one-hot columns back to their source column for readability.
        source = {c: next((o for o in df.columns if str(c) == str(o) or str(c).startswith(f"{o}_")), c) for c in imp.index}
        grouped = imp.groupby(lambda c: source[c]).sum().sort_values(ascending=False)
        top = [{"feature": str(k), "importance": round(float(v), 4)} for k, v in grouped.head(8).items()]
        score = float(np.mean(scores))
        highlights = [f"Model for '{target}': cross-validated {metric.replace('_', ' ')} {score:.3f} (+/- {np.std(scores):.3f}, {folds}-fold)",
                      "Strongest drivers: " + ", ".join(f"{t['feature']} ({t['importance']:.2f})" for t in top[:4])]
        if is_class:
            dist = y.value_counts(normalize=True).head(4)
            highlights.append("Class balance: " + ", ".join(f"{k} {v * 100:.1f}%" for k, v in dist.items()))
        return ExecResult({"target": target, "task": "classification" if is_class else "regression",
                           "metric": metric, "cv_scores": [round(float(s), 4) for s in scores],
                           "cv_mean": round(score, 4), "n_rows": int(len(df)), "n_features": int(X.shape[1]),
                           "dropped_columns": list(map(str, drop)), "importances": top, "highlights": highlights},
                          "; ".join(highlights), round(max(0.0, min(1.0, score)), 4))


EXECUTORS = [AnomalyDetector(), Clusterer(), TrendForecaster(), PredictiveModeler()]
