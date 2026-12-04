"""Integration tests: Frontend API -> Flask -> pipeline -> DB -> response."""
from app.extensions import db
from app.models import ApprovalRequest, CacheEntry, RoutingStat, Task


def run(client, text, **kw):
    resp = client.post("/api/tasks", json={"input_text": text, **kw})
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["data"]


def test_multi_step_task_routes_deterministically(admin_client):
    t = run(admin_client, "Convert 5 km to miles, then calculate 12 * 7. Finally tell me what day of the week 2025-12-25 is.")
    assert t["status"] == "completed"
    assert [s["capability"]["key"] for s in t["subtasks"]] == ["unit_converter", "calculator", "datetime_tool"]
    assert t["evaluation"]["passed"] and t["evaluation"]["llm_calls"] == 0
    first = t["subtasks"][0]["decisions"][0]
    assert first["kind"] == "route" and first["candidates"], "decision log must include scored candidates"


def test_cache_hit_on_repeat(admin_client):
    run(admin_client, "Find the mean and median of 12, 15, 22, 9, 30")
    t = run(admin_client, "Find the mean and median of 12, 15, 22, 9, 30")
    assert t["subtasks"][0]["cache_hit"] is True
    assert CacheEntry.query.count() >= 1


def test_feedback_store_updates(admin_client):
    run(admin_client, "What is 18% of 2400?")
    stat = RoutingStat.query.filter_by(intent="calculate").first()
    assert stat is not None and stat.runs >= 1 and stat.successes >= 1


def test_no_capable_method_without_llm_fails_honestly(admin_client):
    t = run(admin_client, "Write a poem about the ocean")
    assert t["status"] == "failed"
    assert "LLM" in t["subtasks"][0]["error"]


def test_dataset_investigation_plan(admin_client, dataset_id):
    t = run(admin_client, "Analyze this customer dataset and identify why churn increased.", dataset_id=dataset_id)
    keys = [s["capability"]["key"] if s["capability"] else None for s in t["subtasks"]]
    assert keys[:3] == ["dataset_profiler", "anomaly_detector", "predictive_modeler"]
    assert keys[3] == "evidence_narrator"          # no LLM configured -> best available, flagged
    assert t["subtasks"][3]["depends_on"] == ["s2", "s3"]
    assert "note" in t["subtasks"][3]["output"]


def test_escalation_to_llm_when_configured(admin_client, dataset_id, fake_llm):
    t = run(admin_client, "Analyze this customer dataset and identify why churn increased.", dataset_id=dataset_id)
    final = t["subtasks"][3]
    assert final["capability"]["key"] == "llm_general"
    kinds = [d["kind"] for d in final["decisions"]]
    assert "escalate" in kinds or final["decisions"][0]["capability_key"] == "llm_general"
    assert fake_llm, "the LLM adapter must have been called"
    assert t["evaluation"]["llm_calls"] >= 1


def test_policies_differ(admin_client, fake_llm):
    fixed = run(admin_client, "What is 15% of 2400?", policy="fixed")
    always = run(admin_client, "What is 15% of 2400?", policy="always_llm")
    assert fixed["subtasks"][0]["capability"]["key"] == "calculator"
    assert always["subtasks"][0]["capability"]["key"] == "llm_general"


def test_pii_triggers_human_approval_and_resume(admin_client, fake_llm):
    t = run(admin_client, "Write a polite reply email to jane.doe@example.com declining the meeting")
    assert t["status"] == "awaiting_approval"
    approval = ApprovalRequest.query.filter_by(status="pending").one()
    resp = admin_client.patch(f"/api/approvals/{approval.id}", json={"decision": "approve"})
    assert resp.status_code == 200
    assert db.session.get(Task, t["id"]).status == "completed"


def test_validation_errors(admin_client):
    resp = admin_client.post("/api/tasks", json={"input_text": ""})
    assert resp.status_code == 400 and resp.get_json()["field"] == "input_text"
    resp = admin_client.post("/api/tasks", json={"input_text": "hello there", "policy": "nope"})
    assert resp.status_code == 400
    assert admin_client.get("/api/tasks/99999").status_code == 404


def test_experiment_runs_and_summarises(admin_client):
    resp = admin_client.post("/api/experiments", json={
        "name": "Smoke experiment", "variants": ["fixed", "adaptive"], "repeats": 1,
        "tasks": [{"input_text": "What is 12 * 7?", "expected_output": "84"}, {"input_text": "Convert 10 km to miles"}]})
    assert resp.status_code == 201
    exp_id = resp.get_json()["data"]["id"]
    resp = admin_client.post(f"/api/experiments/{exp_id}/run")
    assert resp.status_code == 202
    data = admin_client.get(f"/api/experiments/{exp_id}").get_json()["data"]
    assert data["status"] == "completed"
    assert data["summary"]["adaptive"]["runs"] == 2
    assert data["summary"]["fixed"]["mean_correctness"] == 1.0
    assert admin_client.get(f"/experiments/{exp_id}/report.pdf").data[:4] == b"%PDF"
    assert b"variant" in admin_client.get(f"/experiments/{exp_id}/runs.csv").data


def test_gemini_key_config_and_inline_context_task(app, admin_client, monkeypatch):
    app.config.update(
        GEMINI_API_KEY="AIza-test-key",
        GEMINI_MODEL="Gemini 2.5 Pro",
        LLM_API_BASE="https://generativelanguage.googleapis.com/v1beta",
    )
    called = []

    class GeminiResp:
        status_code = 200
        text = "{}"

        def json(self):
            return {
                "candidates": [{"content": {"parts": [{"text": "You could reply with a grounded observation about data quality."}]}}],
                "usageMetadata": {"promptTokenCount": 90, "candidatesTokenCount": 25},
            }

    def fake_post(url, headers=None, data=None, timeout=None):
        called.append(url)
        return GeminiResp()

    monkeypatch.setattr("app.engine.plugins.llm.requests.post", fake_post)
    prompt = (
        "I saw a linkedin post from a founder. He wrote:\n\n"
        "It looks simple. Millions of data points. Data mapping.\n\n"
        "what do i reply to sound thoughtful?"
    )
    t = run(admin_client, prompt)
    assert t["status"] == "completed"
    assert len(t["subtasks"]) == 1
    assert t["subtasks"][0]["capability"]["key"] == "llm_general"
    assert "grounded observation" in t["final_output"]
    assert called and "gemini-2.5-pro:generateContent" in called[0]
