"""Executor registry. Adding a domain plugin = adding a module with an EXECUTORS list here and a
Plugin/Capability row (seeded automatically from ``Executor.meta()``)."""
from . import data_tools, deterministic, llm, ml, small_models
from .base import Executor

EXECUTORS: dict[str, Executor] = {
    e.key: e
    for module in (deterministic, data_tools, ml, small_models, llm)
    for e in module.EXECUTORS
}

PLUGINS = {
    "core": {"name": "Core Tools", "description": "Domain-independent deterministic tools and the general LLM.",
             "keywords": []},
    "data_analytics": {"name": "Data Analytics", "description": "Dataset profiling, querying, anomaly detection, "
                       "segmentation, forecasting and driver analysis.",
                       "keywords": ["dataset", "data", "column", "rows", "csv", "churn", "sales", "revenue", "customers",
                                    "anomaly", "outlier", "cluster", "segment", "forecast", "trend", "predict", "average",
                                    "records", "transactions", "metric"]},
    "research": {"name": "Research & Text", "description": "Prompt optimisation (base paper), summarisation and "
                 "keyphrase extraction.",
                 "keywords": ["prompt", "summarize", "summarise", "summary", "keywords", "article", "paper", "abstract",
                              "text", "passage", "document", "tokens", "compress"]},
    "software_engineering": {"name": "Software Engineering", "description": "Code generation and explanation "
                             "(served by the LLM tier).",
                             "keywords": ["code", "python", "function", "sql", "api", "bug", "debug", "class", "test",
                                          "javascript", "query", "algorithm", "flask", "database"]},
    "finance": {"name": "Finance", "description": "Financial calculations and analyses using core tools.",
                "keywords": ["interest", "loan", "emi", "profit", "loss", "price", "cost", "budget", "investment",
                             "tax", "percent", "discount", "salary", "revenue"]},
    "education": {"name": "Education", "description": "Explanations, lesson material and Q&A.",
                  "keywords": ["explain", "concept", "lesson", "student", "teach", "learn", "definition", "quiz",
                               "exam", "photosynthesis", "theorem"]},
}

__all__ = ["EXECUTORS", "PLUGINS", "Executor"]
