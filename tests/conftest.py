import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from flask import g
from flask.testing import FlaskClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import User  # noqa: E402


class IsolatedClient(FlaskClient):
    """The fixture keeps one app context open (so tests can query models). Flask then reuses that
    context - and its `g` - for every request, which would leak Flask-Login's cached user between
    clients. Clear per-request caches before each request to mimic real, independent requests."""

    def open(self, *args, **kwargs):
        for key in ("_login_user", "_aii_settings"):
            g.pop(key, None)
        return super().open(*args, **kwargs)


@pytest.fixture()
def app(tmp_path):
    app = create_app("testing")
    app.test_client_class = IsolatedClient
    app.config["UPLOAD_DIR"] = tmp_path / "uploads"
    with app.app_context():
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _register(client, name, email, password="secret123"):
    return client.post("/register", data={"name": name, "email": email, "password": password, "confirm": password})


@pytest.fixture()
def admin_client(client):
    resp = _register(client, "Ada Admin", "admin@example.com")
    assert resp.status_code == 302
    return client


@pytest.fixture()
def researcher_client(app, admin_client):
    """A second, non-admin user on a separate client (the admin exists first)."""
    other = app.test_client()
    _register(other, "Rita Researcher", "rita@example.com")
    assert User.query.filter_by(email="rita@example.com").one().role == "researcher"
    return other


def churn_csv(n: int = 240) -> bytes:
    """Synthetic data generated only for automated tests."""
    rng = np.random.default_rng(7)
    df = pd.DataFrame({
        "customer_id": range(n),
        "tenure": rng.integers(1, 72, n),
        "monthly_charges": rng.normal(70, 20, n).round(2),
        "contract": rng.choice(["monthly", "yearly", "two-year"], n),
        "support_calls": rng.poisson(2, n),
    })
    df["churn"] = np.where(((df.contract == "monthly") & (df.support_calls > 2)) | (df.tenure < 6), "yes", "no")
    return df.to_csv(index=False).encode()


@pytest.fixture()
def dataset_id(admin_client):
    resp = admin_client.post("/api/datasets", data={"file": (io.BytesIO(churn_csv()), "churn.csv"), "name": "Churn"},
                             content_type="multipart/form-data")
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["data"]["id"]


class FakeLLMResponse:
    def __init__(self, content="Synthesised answer from the fake LLM.", status=200):
        self.status_code = status
        self._content = content
        self.text = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}}], "usage": {"prompt_tokens": 120, "completion_tokens": 40}}


@pytest.fixture()
def fake_llm(app, monkeypatch):
    """Configure an LLM and intercept HTTP calls (no network, no keys)."""
    app.config.update(LLM_MODEL="fake-model", LLM_API_KEY="test-key", LLM_API_BASE="https://llm.invalid/v1")
    calls = []

    def fake_post(url, headers=None, data=None, timeout=None):
        calls.append({"url": url, "data": data})
        return FakeLLMResponse()

    monkeypatch.setattr("app.engine.plugins.llm.requests.post", fake_post)
    return calls
