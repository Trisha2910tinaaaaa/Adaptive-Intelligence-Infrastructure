"""Dataset upload, validation, storage and loading. Files live in instance/uploads (never served directly)."""
from __future__ import annotations

import hashlib
import io
import json
import threading
import uuid
from collections import OrderedDict
from pathlib import Path

import pandas as pd
from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import Dataset, log_activity
from ..utils.errors import ValidationError

_cache: "OrderedDict[str, pd.DataFrame]" = OrderedDict()
_cache_lock = threading.Lock()
MAX_CACHED = 8


def _upload_dir() -> Path:
    path = Path(current_app.config["UPLOAD_DIR"])
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_table(raw: bytes, ext: str) -> pd.DataFrame:
    sep = "\t" if ext == "tsv" else None
    try:
        df = pd.read_csv(io.BytesIO(raw), sep=sep, engine="python", encoding_errors="replace")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError, ValueError) as exc:
        raise ValidationError(f"Could not parse the file as {ext.upper()}: {exc}") from None
    if df.empty or df.shape[1] == 0:
        raise ValidationError("The file contains no data rows.")
    df.columns = [str(c).strip() or f"column_{i}" for i, c in enumerate(df.columns)]
    if len(set(df.columns)) != len(df.columns):
        raise ValidationError("Column names must be unique.")
    return df


def column_summary(df: pd.DataFrame) -> list[dict]:
    return [{"name": c, "dtype": str(df[c].dtype), "missing": int(df[c].isna().sum()),
             "unique": int(df[c].nunique(dropna=True))} for c in df.columns]


def save_upload(user, file: FileStorage | None, name: str, description: str = "") -> Dataset:
    if file is None or not file.filename:
        raise ValidationError("Choose a CSV or TSV file to upload.", field="file")
    original = secure_filename(file.filename) or "dataset.csv"
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in current_app.config["ALLOWED_DATASET_EXTENSIONS"]:
        raise ValidationError("Only .csv and .tsv files are supported.", field="file")
    raw = file.read()
    if not raw:
        raise ValidationError("The uploaded file is empty.", field="file")
    if len(raw) > current_app.config["MAX_CONTENT_LENGTH"]:
        raise ValidationError("The file exceeds the maximum upload size.", field="file")
    if b"\x00" in raw[:4096]:
        raise ValidationError("The file looks binary, not a text CSV.", field="file")
    digest = hashlib.sha256(raw).hexdigest()
    dup = Dataset.query.filter_by(user_id=user.id, sha256=digest).first()
    if dup:
        raise ValidationError(f"You already uploaded this file as '{dup.name}'.", field="file", status=409)
    df = read_table(raw, ext)
    stored = f"{uuid.uuid4().hex}.{ext}"
    (_upload_dir() / stored).write_bytes(raw)
    ds = Dataset(user_id=user.id, name=(name or original.rsplit(".", 1)[0])[:160], original_name=original,
                 stored_name=stored, sha256=digest, size_bytes=len(raw), n_rows=int(len(df)),
                 n_cols=int(df.shape[1]), columns=column_summary(df), description=description[:2000])
    db.session.add(ds)
    db.session.flush()
    log_activity(user.id, "dataset", f"Uploaded dataset '{ds.name}' ({ds.n_rows:,} rows)", f"/datasets/{ds.id}")
    db.session.commit()
    return ds


def load_dataframe(ds: Dataset) -> pd.DataFrame:
    with _cache_lock:
        if ds.stored_name in _cache:
            _cache.move_to_end(ds.stored_name)
            return _cache[ds.stored_name]
    path = _upload_dir() / ds.stored_name
    if not path.exists():
        raise ValidationError("The dataset file is missing from storage.", status=410)
    df = read_table(path.read_bytes(), ds.stored_name.rsplit(".", 1)[-1])
    with _cache_lock:
        _cache[ds.stored_name] = df
        while len(_cache) > MAX_CACHED:
            _cache.popitem(last=False)
    return df


def preview(ds: Dataset, rows: int = 50) -> dict:
    df = load_dataframe(ds).head(rows)
    return {"columns": list(df.columns), "rows": json.loads(df.to_json(orient="values", date_format="iso"))}


def delete_dataset(ds: Dataset, user) -> None:
    path = _upload_dir() / ds.stored_name
    with _cache_lock:
        _cache.pop(ds.stored_name, None)
    log_activity(user.id, "dataset", f"Deleted dataset '{ds.name}'")
    db.session.delete(ds)
    db.session.commit()
    if path.exists():
        path.unlink()
