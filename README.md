# Adaptive Intelligence Infrastructure (AII)

**A resource-aware, domain-agnostic framework for intelligent task orchestration, model routing and AI evaluation.**

AII does not send every task to a large language model. It analyses a task, decomposes it into a
dependency-aware workflow, routes each step to the **cheapest capable method** (deterministic tool →
classical ML → small model → LLM), executes the workflow with escalation, retries and human approval,
evaluates the result on several dimensions, and feeds the evaluation back into future routing.

The base paper, *Prompt Optimization Using Instruction-Tuned Small Language Models for Cost-Efficient LLM
Deployment* (Chirasani et al., ETAACT 2026), is integrated as the small-model tier and as middleware that
rewrites every prompt before it reaches an LLM.

> Final-year project · Department of CSE, TKR College of Engineering & Technology (Autonomous) · Batch D3
> Trisha Soni (23K91A05Q4), Sankoju Ujwal (23K91A05M2), Sriramoju Harshavardhan (24K95A0522), Vadde Ravi (23K91A05Q7)
> Guide: N. Padmavathi

---

## Contents
1. [Features](#features) · 2. [Technology stack](#technology-stack) · 3. [Architecture](#architecture) ·
4. [Requirements](#system-requirements) · 5. [Installation](#installation) · 6. [Environment](#environment-setup) ·
7. [Database](#database-setup) · 8. [Running](#running-the-application) · 9. [Project structure](#project-structure) ·
10. [API](#api-documentation) · 11. [Usage](#usage) · 12. [Testing](#testing) · 13. [Research notes](#research-mapping-and-honesty-notes) ·
14. [Troubleshooting](#troubleshooting) · 15. [Future work](#future-enhancements)

## Features

| Area | What is implemented |
|---|---|
| **Task analysis** | Intent classification (TF-IDF word + char n-grams → logistic regression, trained from DB examples and retrained on user corrections), domain detection from plugin vocabularies, interpretable complexity score |
| **Universal Orchestrator** | Segmentation (lists, sentences, sequencing connectors, protected quotes and payloads), context merging, anaphora-based dependencies, dataset-investigation plan (profile → anomalies ∥ drivers → explanation), NetworkX DAG, parallel execution of independent steps |
| **Intelligent Efficiency Router** | Utility = w_q·E[quality] − w_c·cost − w_l·latency − w_t·tier, with Laplace-smoothed feedback history; policies **adaptive**, **fixed rules** (Baseline B) and **always-LLM** (Baseline A); confidence-based escalation; retries and fallbacks; semantic/result cache that never matches different numbers |
| **Execution tiers (16 capabilities)** | T0: calculator (AST sandbox), unit converter, date calculator, statistics, text transforms, dataset profiler, dataset query engine, evidence narrator · T1: Isolation Forest, K-Means, linear trend forecaster, Random-Forest driver analysis · T2: prompt optimizer (base paper), TextRank summariser, keyphrase extractor · T3: Google Gemini LLM (with optional OpenAI-compatible override) |
| **Human-in-the-loop** | Steps that would send personal data (email, phone, card, Aadhaar, SSN) to an external LLM pause for admin approval; approving resumes the workflow, and rejecting re-routes to non-LLM methods |
| **Universal AI Evaluator** | Quality, repeat-run reliability, perturbation robustness, safety (PII leakage, prompt injection, blocked terms), latency, CPU time, RSS growth, token cost, LLM-call counts, pass/fail plus re-routing of low-quality terminal steps |
| **Feedback store** | Per-capability × intent success statistics updated by every run and by thumbs-up/down feedback |
| **Prompt optimizer lab** | Single prompts: TRR (Eq. 2), ROUGE-L, BLEU, similarity, an Eq. 3 savings calculator and response-level consistency (Algorithm 1). Batch CSV evaluation with per-domain tables (Table I/II style) |
| **Experiments** | Benchmark suites × variants (Baseline A, Baseline B, adaptive, three ablations) × repeats, run in the background with progress, comparison charts, PDF and CSV reports |
| **Datasets** | CSV/TSV upload (type/size/binary/duplicate validation, stored outside `/static`), profile, preview, rename, delete |
| **Observability** | Dashboard KPIs, 14-day activity, tier distribution, latency by tier, quality trend, activity feed and a full decision log per step |
| **Accounts** | Registration/login, hashed passwords, roles (first user is admin), profile, password change, user management |
| **UI/UX** | Tailwind design tokens (dark + light), GSAP page entrance and SplitText headings, ScrollTrigger reveals and a scroll-scrubbed pipeline timeline, Lenis smooth scroll, a Three.js "routing field" hero, spring micro-interactions, spotlight cards, magnetic buttons, animated tabs, page transitions, `prefers-reduced-motion` support, responsive tables and drawer navigation |

## Technology stack

* **Backend:** Python 3.11, Flask 3, Flask-SQLAlchemy (SQLAlchemy 2), Flask-Login, Flask-WTF (CSRF)
* **Engine:** NumPy, pandas, scikit-learn, NetworkX, requests (LLM adapter), ReportLab (PDF), psutil
* **Database:** SQLite (WAL mode) by default; any SQLAlchemy URL (e.g. PostgreSQL) via `DATABASE_URL`
* **Frontend:** Jinja2, Tailwind CSS 3 (compiled), vanilla ES modules, GSAP + ScrollTrigger, Lenis, Three.js, Chart.js (all vendored for offline use)
* **Optional ML:** PyTorch + Transformers (Flan-T5 checkpoint), bert-score

> The PPT lists FastAPI/React/PostgreSQL/Redis as a stack "to be finalized during implementation".
> This implementation follows the project brief instead: Flask + Jinja + Tailwind + GSAP, with no React.

## Architecture

```
User ─► Jinja pages + ES modules ─► Flask blueprints (pages + /api JSON)
        └─ services/pipeline.py ─► engine/analyzer ─► engine/decomposer + dag (Universal Orchestrator)
                                 ─► engine/router (Intelligent Efficiency Router)
                                 ─► engine/executor (parallel levels, escalation, retries, approvals)
                                 │     └─ engine/plugins: deterministic · data_tools · ml · small_models · llm
                                 ─► engine/evaluator (+ safety, metrics)  ─► PASS? no → re-route
                                 ─► SQLAlchemy models (tasks, subtasks, decisions, evaluations, feedback store, cache)
        ◄─ JSON / HTML response ◄─┘
```

`app/engine` is pure Python and never touches the database, so it is unit-testable. `app/services` handles
persistence and orchestration across requests.

## System requirements

* Python 3.11+ (tested on 3.11, Windows 11)
* ~300 MB of disk space for Python packages
* Node.js 18+ only if you want to **rebuild** the CSS or re-vendor JS. The built `app/static/css/app.css` and `app/static/vendor/*` are included.
* Optional: a GPU to fine-tune Flan-T5; an API key for any OpenAI-compatible LLM, or a local Ollama install

## Installation

```bash
cd aii
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# optional (Flan-T5 + BERTScore):  pip install -r requirements-ml.txt
# optional front-end rebuild:       npm install && npm run build
```

## Environment setup

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

* `SECRET_KEY`: required in production. In development, a key is generated in `instance/.dev_secret_key`.
* `GEMINI_API_KEY`, `GEMINI_MODEL`: enable the Google Gemini LLM tier (defaults to `gemini-2.5-flash` when `GEMINI_API_KEY` is set; optional `LLM_API_BASE` / `LLM_API_KEY` / `LLM_MODEL` override for Ollama/custom endpoints). Without a key, tiers 0–2 work fully and steps that need an LLM fail honestly with an explanation.
* `LLM_PRICE_INPUT_PER_1K` / `LLM_PRICE_OUTPUT_PER_1K`: your provider's real prices, used for cost tracking. No price is ever assumed.
* `PROMPT_OPTIMIZER_MODEL`: path to a fine-tuned Flan-T5 checkpoint (see below).

## Database setup

Nothing to do. On first start the app creates all tables and seeds reference data (plugins, 16 capability
profiles, router/evaluator settings and the intent-classifier seed examples). Useful commands:

```bash
flask --app run seed          # re-seed reference data (idempotent)
flask --app run create-admin  # create an administrator from the CLI
```

Otherwise, the **first account registered** through the UI becomes the administrator.

## Running the application

```bash
python run.py                 # http://127.0.0.1:5001
```

For production, use a WSGI server (e.g. `pip install waitress` then `waitress-serve --port=8000 run:app`), set
`FLASK_ENV_NAME=production`, a strong `SECRET_KEY` and `SESSION_COOKIE_SECURE=true` behind HTTPS.

Demo data (synthetic, clearly labelled): `python scripts/make_demo_dataset.py demo_churn_synthetic.csv`, then upload it on **Datasets**.

## Project structure

```
aii/
├── app/
│   ├── __init__.py            app factory, security headers, error handlers, CLI
│   ├── extensions.py          db, login manager, CSRF
│   ├── models/                users, registry (plugins/capabilities/settings/intents), tasks, feedback, datasets, experiments, prompts, activity
│   ├── engine/                research engine (no DB)
│   │   ├── analyzer.py        intent classifier, domain, complexity
│   │   ├── decomposer.py      Universal Orchestrator decomposition
│   │   ├── dag.py             NetworkX workflow DAG
│   │   ├── router.py          Intelligent Efficiency Router
│   │   ├── executor.py        escalation / retries / fallbacks / approval gate / parallelism
│   │   ├── evaluator.py       Universal AI Evaluator
│   │   ├── metrics.py         TRR, ROUGE-L, BLEU, similarity (base paper metrics)
│   │   ├── prompt_optimizer.py  base paper optimizer (Flan-T5 or rule-based fallback)
│   │   ├── safety.py · cache.py · text_utils.py · types.py
│   │   ├── plugins/           deterministic · data_tools · ml · small_models · llm
│   │   └── data/seed_intents.json
│   ├── services/              pipeline, datasets, optimizer lab, experiments, dashboard, reports, settings, seed, runtime
│   ├── routes/                main, auth, dashboard, tasks, optimizer, datasets, registry, experiments, approvals, settings
│   ├── utils/                 http helpers, validation, errors, template helpers
│   ├── templates/             base, layouts/, components/, pages/
│   └── static/                css/app.css (built), js/ (main, api, animations, navigation, forms, components/, pages/), vendor/, images/
├── assets/tailwind.css        design tokens + component layer (source)
├── scripts/                   train_prompt_optimizer.py, make_demo_dataset.py, vendor.js
├── tests/                     pytest suite (engine, pipeline, web)
├── config.py · run.py · requirements*.txt · package.json · tailwind.config.js · .env.example
```

## API documentation

All endpoints return `{"ok": true, "data": ...}` or `{"ok": false, "error": "...", "field": "..."}`.
They require a session (log in first). State-changing calls need the `X-CSRFToken` header, taken from the
`csrf-token` meta tag.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/analyze` | Preview analysis + decomposition `{input_text, dataset_id?}` (no execution) |
| POST | `/api/tasks` | Run a task `{input_text, dataset_id?, policy: adaptive\|fixed\|always_llm, options: {cache, escalation, feedback}}` |
| GET | `/api/tasks?q=&status=&policy=&domain=&sort=&page=` | Search / filter / paginate tasks |
| GET / DELETE | `/api/tasks/<id>` | Full trace / delete |
| POST | `/api/tasks/<id>/rerun` | Re-run with `{policy}` |
| POST | `/api/subtasks/<id>/feedback` | `{value: 1\|-1}` → feedback store |
| POST | `/api/subtasks/<id>/intent` | `{intent}` → new classifier training example |
| POST | `/api/optimizer/optimize` | `{prompt, check_consistency?}` |
| GET | `/api/optimizer/history` · DELETE `/api/optimizer/<id>` | History |
| POST | `/api/optimizer/batch` (multipart `file`) | Batch CSV evaluation; GET/DELETE `/api/optimizer/batches/<id>` |
| POST / GET | `/api/datasets` (multipart `file`, `name`, `description`) | Upload / list |
| GET | `/api/datasets/<id>/preview` · PATCH / DELETE `/api/datasets/<id>` | Preview / edit / delete |
| POST | `/api/experiments` · PUT / GET / DELETE `/api/experiments/<id>` | CRUD `{name, description, variants[], repeats, tasks[{input_text, expected_output?, dataset_id?}]}` |
| POST | `/api/experiments/<id>/run` | Start in background (poll GET for progress) |
| PATCH | `/api/approvals/<id>` (admin) | `{decision: approve\|reject, note?}` |
| PATCH | `/api/capabilities/<id>` · `/api/plugins/<id>` (admin) | Enable/disable, pricing, latency, keywords |
| DELETE | `/api/routing-stats` · `/api/cache` (admin) | Reset feedback store / clear cache |
| PUT | `/api/settings` (admin) | Router and evaluator policy values (validated ranges) |
| PATCH / DELETE | `/api/profile` · PUT `/api/profile/password` | Account |
| PATCH / DELETE | `/api/users/<id>` (admin) | Role / active / delete |
| GET | `/api/dashboard` | Dashboard aggregates |

File downloads: `/tasks/<id>/report.pdf`, `/tasks/export.csv`, `/experiments/<id>/report.pdf`,
`/experiments/<id>/runs.csv`, `/optimizer/batches/<id>.csv`.

## Usage

1. **Register.** The first account becomes the admin.
2. **Run a task.** Try "Convert 5 km to miles, then calculate 18% of 2400. Finally tell me what day of the week 2026-12-25 is." Every step routes to a deterministic tool, and the DAG and decision log show why.
3. **Upload a dataset** and ask "Analyze this customer dataset and identify why churn increased." The plan expands to profile → anomalies ∥ driver model → explanation. Without an LLM the explanation comes from the template narrator and is flagged as below threshold; with an LLM configured it escalates.
4. **Prompt optimizer:** paste a verbose prompt and read TRR / ROUGE-L / BLEU / similarity; upload a CSV for batch results.
5. **Experiments:** compare Baseline A / Baseline B / adaptive and ablations, then export the PDF/CSV reports.
6. **Registry / Settings:** tune weights and thresholds, enter real LLM prices, and inspect the feedback store.

## Testing

```bash
python -m pytest -q
```

The suite covers engine units (calculator sandbox, converters, metrics, rewriter, DAG, safety, cache guard),
integration (multi-step routing, cache, feedback store, dataset plan, LLM escalation with a mocked endpoint,
policies, PII approval and resume, experiments + reports) and the web layer (auth, open-redirect protection,
authorization, upload validation, CRUD/ownership, settings validation and rendering of every page).

## Research mapping and honesty notes

* **From the base paper:** problem definition, the Flan-T5 training configuration (10 epochs, batch 16, lr 1e-4), TRR (Eq. 2), cost savings (Eq. 3), ROUGE-L/BLEU/BERTScore and the response-level consistency check of Algorithm 1 (S > 0.85). The landing page cites the paper's reported figures (44.9% TRR, BERTScore 0.9337, 77% consistency) **as the paper's**.
* **Not provided:** the PromptRewrite-1200 dataset and the trained weights. Until you train a checkpoint with `scripts/train_prompt_optimizer.py` and set `PROMPT_OPTIMIZER_MODEL`, the optimizer uses a documented **rule-based fallback**. The UI always shows which method and tokenizer produced a result. Its scores are this installation's measurements, not the paper's results.
* **Engineering decisions:** intent seed examples were written for this project; LLM confidence is a configurable prior (APIs return no calibrated confidence); memory is reported as process RSS growth; BERTScore is used only when installed and enabled, and TF-IDF cosine is used and labelled otherwise.
* **No fabricated numbers:** every dashboard, evaluation and experiment number is computed from runs on your installation.

## Troubleshooting

| Problem | Fix |
|---|---|
| "No LLM is configured" | Set `GEMINI_API_KEY` (and optional `GEMINI_MODEL`, or a localhost `LLM_API_BASE` for Ollama) in `.env` and restart |
| Steps fail with "an LLM may be required" | Open-ended generation has no non-LLM method by design. Configure an LLM |
| Prompt optimizer shows "rule-based" | Expected without a checkpoint; see `PROMPT_OPTIMIZER_MODEL` and the load error on Settings → System |
| Styles look unstyled after editing templates | Rebuild CSS: `npm install && npm run build:css` |
| `SECRET_KEY must be set` | Production mode requires `SECRET_KEY` in `.env` |
| "database is locked" | SQLite under heavy concurrency; use PostgreSQL via `DATABASE_URL` |
| Experiment stuck as failed "Interrupted" | The server restarted mid-run; click Re-run |

## Future enhancements

* Train and ship the Flan-T5 optimizer on a real prompt corpus; enable BERTScore by default
* Learned routing policy (contextual bandit) on top of the feedback store
* Redis-backed cache and task queue (Celery/RQ) for long experiments
* OpenTelemetry / Prometheus export, MLflow experiment tracking
* More domain plugins (finance calculators, SQL execution sandbox, code execution)
* Docker image and Kubernetes manifests
