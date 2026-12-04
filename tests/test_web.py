"""Auth, authorization, uploads, CRUD and page rendering."""
import io

import pytest

from app.models import Dataset, User
from .conftest import churn_csv


def test_public_pages(client):
    for url in ("/", "/architecture", "/login", "/register"):
        resp = client.get(url)
        assert resp.status_code == 200, url
        assert "Content-Security-Policy" in resp.headers


def test_protected_pages_redirect_to_login(client):
    resp = client.get("/dashboard")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]
    assert client.get("/api/tasks").status_code == 401


def test_register_validation_and_first_admin(client):
    resp = client.post("/register", data={"name": "A", "email": "bad", "password": "short", "confirm": "x"})
    assert resp.status_code == 400
    client.post("/register", data={"name": "First User", "email": "first@example.com", "password": "secret123", "confirm": "secret123"})
    assert User.query.filter_by(email="first@example.com").one().role == "admin"


def test_duplicate_email_and_login(client, admin_client):
    other = client.application.test_client()
    resp = other.post("/register", data={"name": "Dup", "email": "admin@example.com", "password": "secret123", "confirm": "secret123"})
    assert resp.status_code == 400 and b"already exists" in resp.data
    assert other.post("/login", data={"email": "admin@example.com", "password": "wrong999"}).status_code == 400
    assert other.post("/login", data={"email": "admin@example.com", "password": "secret123"}).status_code == 302


def test_open_redirect_blocked(client, admin_client):
    other = client.application.test_client()
    resp = other.post("/login?next=https://evil.example", data={"email": "admin@example.com", "password": "secret123"})
    assert resp.headers["Location"].endswith("/dashboard")


@pytest.mark.usefixtures("dataset_id")
def test_all_app_pages_render(admin_client):
    admin_client.post("/api/tasks", json={"input_text": "Convert 5 km to miles, then calculate 12 * 7"})
    admin_client.post("/api/optimizer/optimize", json={"prompt": "Hi! Could you please explain recursion? Thanks!"})
    exp = admin_client.post("/api/experiments", json={"name": "Page test", "variants": ["fixed"], "tasks": [{"input_text": "What is 2 + 2?"}]})
    exp_id = exp.get_json()["data"]["id"]
    ds_id = Dataset.query.first().id
    for url in ("/dashboard", "/run", "/tasks", "/tasks?q=miles&status=completed", "/tasks/1", "/optimizer", "/datasets",
                f"/datasets/{ds_id}", "/registry", "/experiments", "/experiments/new", f"/experiments/{exp_id}",
                f"/experiments/{exp_id}/edit", "/approvals", "/approvals?status=all", "/settings"):
        resp = admin_client.get(url)
        assert resp.status_code == 200, url
    assert admin_client.get("/tasks/1/report.pdf").data[:4] == b"%PDF"
    assert b"id,title" in admin_client.get("/tasks/export.csv").data
    assert admin_client.get("/does-not-exist").status_code == 404
    run_html = admin_client.get("/run").data.decode("utf-8")
    assert "Automatic dynamic routing" in run_html
    assert 'id="query-output"' in run_html
    assert 'name="policy"' not in run_html
    detail_html = admin_client.get("/tasks/1").data.decode("utf-8")
    assert 'id="request-final-output"' in detail_html


def test_upload_validation(admin_client):
    post = lambda data, name: admin_client.post("/api/datasets", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")
    assert post(b"a,b\n1,2\n", "x.exe").status_code == 400
    assert post(b"", "empty.csv").status_code == 400
    assert post(churn_csv(), "c.csv").status_code == 201
    dup = post(churn_csv(), "c2.csv")
    assert dup.status_code == 409 and "already uploaded" in dup.get_json()["error"]


def test_dataset_crud_and_ownership(admin_client, researcher_client, dataset_id):
    assert researcher_client.get(f"/datasets/{dataset_id}").status_code == 404      # not the owner
    assert researcher_client.delete(f"/api/datasets/{dataset_id}").status_code == 404
    resp = admin_client.patch(f"/api/datasets/{dataset_id}", json={"name": "Renamed"})
    assert resp.get_json()["data"]["name"] == "Renamed"
    assert admin_client.get(f"/api/datasets/{dataset_id}/preview").get_json()["data"]["columns"][0] == "customer_id"
    assert admin_client.delete(f"/api/datasets/{dataset_id}").status_code == 200
    assert Dataset.query.count() == 0


def test_admin_only_endpoints(researcher_client):
    assert researcher_client.put("/api/settings", json={"confidence_threshold": 0.5}).status_code == 403
    assert researcher_client.patch("/api/capabilities/1", json={"enabled": False}).status_code == 403
    assert researcher_client.delete("/api/cache").status_code == 403


def test_settings_update_validation(admin_client):
    assert admin_client.put("/api/settings", json={"confidence_threshold": 0.55}).status_code == 200
    resp = admin_client.put("/api/settings", json={"confidence_threshold": 7})
    assert resp.status_code == 400 and "<=" in resp.get_json()["error"]
    assert admin_client.put("/api/settings", json={"unknown_key": 1}).status_code == 400


def test_task_feedback_and_intent_correction(admin_client):
    t = admin_client.post("/api/tasks", json={"input_text": "What is 3 + 4?"}).get_json()["data"]
    sid = t["subtasks"][0]["id"]
    assert admin_client.post(f"/api/subtasks/{sid}/feedback", json={"value": 1}).status_code == 200
    assert admin_client.post(f"/api/subtasks/{sid}/feedback", json={"value": 5}).status_code == 400
    assert admin_client.post(f"/api/subtasks/{sid}/intent", json={"intent": "calculate"}).status_code == 200
    assert admin_client.post(f"/api/subtasks/{sid}/intent", json={"intent": "nonsense"}).status_code == 400
    assert admin_client.delete(f"/api/tasks/{t['id']}").status_code == 200


def test_optimizer_endpoints(admin_client):
    r = admin_client.post("/api/optimizer/optimize", json={"prompt": "Hi there! Can you please tell me what a hash map is? Thanks!"}).get_json()["data"]
    assert r["optimized_tokens"] < r["original_tokens"] and r["trr"] > 0
    assert r["similarity_metric"] in ("TF-IDF cosine", "BERTScore F1")
    csv = b"verbose,concise,domain\n\"Could you please write a haiku about rain? Thanks!\",Write a haiku about rain.,Creative\n"
    b = admin_client.post("/api/optimizer/batch", data={"file": (io.BytesIO(csv), "p.csv")}, content_type="multipart/form-data")
    assert b.status_code == 201 and b.get_json()["data"]["summary"]["by_domain"][0]["domain"] == "Creative"
    bad = admin_client.post("/api/optimizer/batch", data={"file": (io.BytesIO(b"x,y\n1,2\n"), "p.csv")}, content_type="multipart/form-data")
    assert bad.status_code == 400 and "verbose" in bad.get_json()["error"]


def test_profile_and_password(admin_client):
    assert admin_client.patch("/api/profile", json={"name": "Ada Lovelace"}).status_code == 200
    assert admin_client.put("/api/profile/password", json={"current": "wrong", "new": "newpass123", "confirm": "newpass123"}).status_code == 400
    assert admin_client.put("/api/profile/password", json={"current": "secret123", "new": "newpass123", "confirm": "newpass123"}).status_code == 200
