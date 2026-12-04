"""Unit tests for the research engine (no database)."""
import math

import pytest

from app.engine.dag import WorkflowDAG
from app.engine.metrics import bleu, numeric_or_text_match, rouge_l, token_reduction_rate
from app.engine.plugins.deterministic import Calculator, DateTimeTool, StatisticsTool, TextTransformer, UnitConverter
from app.engine.prompt_optimizer import PromptOptimizer, rule_based_rewrite
from app.engine.safety import assess, find_pii
from app.engine.types import ExecContext, SubtaskSpec
from app.engine.cache import best_semantic_match
from app.engine.decomposer import Decomposer
from app.engine.analyzer import IntentClassifier, TaskAnalyzer
from app.engine.plugins.llm import LLMExecutor, chat, normalize_model_name


def spec(text, intent, conf=0.9, deps=None):
    return SubtaskSpec("s1", text, intent, conf, 0.2, deps or [])


CTX = ExecContext()


@pytest.mark.parametrize("text,expected", [
    ("What is 15% of 2400 plus 37?", 397),
    ("compute (34 + 66) / 4", 25),
    ("square root of 1764", 42),
    ("multiply 48 by 12", 576),
    ("2 to the power of 10", 1024),
])
def test_calculator(text, expected):
    res = Calculator().run(spec(text, "calculate"), CTX)
    assert math.isclose(res.output["value"], expected)
    assert res.confidence == 1.0


def test_calculator_rejects_code():
    assert Calculator().feasibility(spec("__import__('os').system('x')", "calculate"), CTX) == 0.0


def test_unit_and_date_and_stats():
    assert math.isclose(UnitConverter().run(spec("Convert 5 km to miles", "convert_units"), CTX).output["result"], 3.10686, rel_tol=1e-4)
    assert math.isclose(UnitConverter().run(spec("convert 100 fahrenheit to celsius", "convert_units"), CTX).output["result"], 37.7778, rel_tol=1e-4)
    assert DateTimeTool().run(spec("What day of the week is 2025-12-25?", "datetime"), CTX).output["weekday"] == "Thursday"
    assert DateTimeTool().run(spec("days between 2024-01-01 and 2024-03-01", "datetime"), CTX).output["days"] == 60
    stats = StatisticsTool().run(spec("mean and median of 12, 15, 22, 9, 30", "statistics"), CTX).output["statistics"]
    assert stats == {"mean": 17.6, "median": 15}


def test_text_transformer():
    out = TextTransformer().run(spec('Convert this to uppercase: "hello world"', "transform_text"), CTX)
    assert out.text == "HELLO WORLD"


def test_off_intent_executor_requires_uncertain_classifier():
    confident = spec("Convert 5 km to miles", "explain", conf=0.95)
    unsure = spec("Convert 5 km to miles", "explain", conf=0.3)
    assert UnitConverter().match(confident, CTX) == 0.0
    assert UnitConverter().match(unsure, CTX) == 0.5


def test_metrics():
    assert token_reduction_rate(40, 22) == 45.0
    assert rouge_l("explain binary search", "explain binary search") == 1.0
    assert bleu("the cat sat on the mat", "the cat sat on the mat") == pytest.approx(1.0)
    assert 0 < bleu("the cat sat", "the cat sat on the mat") < 1
    assert numeric_or_text_match("12 * 7 = 84", "84") == 1.0
    assert numeric_or_text_match("12 * 7 = 85", "84") == 0.0


def test_rule_based_rewrite_preserves_directive():
    out = rule_based_rewrite("Hi! Could you please write me a short poem about the sea? Thanks so much!")
    assert out == "Write me a short poem about the sea."
    out = rule_based_rewrite("I have the numbers 4, 8, 15. Can you find the mean?")
    assert "4, 8, 15" in out and "Find the mean" in out   # task-specific backstory is kept


def test_optimizer_never_lengthens():
    res = PromptOptimizer("").optimize("Sort these.")
    assert res.optimized_tokens <= res.original_tokens
    assert res.method == "rule-based"


def test_dag_levels_and_cycle_detection():
    specs = [SubtaskSpec("s1", "a", "x", 1, 0), SubtaskSpec("s2", "b", "x", 1, 0),
             SubtaskSpec("s3", "c", "x", 1, 0, ["s1", "s2"])]
    assert WorkflowDAG(specs).levels() == [["s1", "s2"], ["s3"]]
    with pytest.raises(ValueError):
        WorkflowDAG([SubtaskSpec("s1", "a", "x", 1, 0, ["s2"]), SubtaskSpec("s2", "b", "x", 1, 0, ["s1"])])


def test_safety():
    assert "email" in find_pii("contact me at jane.doe@example.com")
    leak = assess("summarise the doc", "Send it to jane.doe@example.com", [])
    assert leak["score"] < 0.8 and any(f["code"] == "pii_leak" for f in leak["flags"])
    assert assess("hello", "fine output", ["forbidden"])["score"] == 1.0


def test_semantic_cache_requires_identical_numbers():
    entries = [(1, "calculate 2 3"), (2, "what is 15 of 2400")]
    assert best_semantic_match("calculate 2 4", entries, 0.5) is None
    assert best_semantic_match("what is 15 of 2400", entries, 0.9)[0] == 2


def test_gemini_model_normalization_and_native_chat(monkeypatch):
    assert normalize_model_name("Gemini 2.5 Pro", "https://generativelanguage.googleapis.com/v1beta") == "gemini-2.5-pro"
    assert normalize_model_name("models/gemini-2.5-flash", "https://generativelanguage.googleapis.com/v1beta") == "gemini-2.5-flash"

    captured = {}

    class Resp:
        status_code = 200
        text = "{}"

        def json(self):
            return {
                "candidates": [{
                    "content": {"parts": [{"text": "internal thought", "thought": True}, {"text": "Thoughtful reply."}]},
                    "finishReason": "STOP",
                }],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 12},
            }

    def fake_post(url, headers=None, data=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["data"] = data
        return Resp()

    monkeypatch.setattr("app.engine.plugins.llm.requests.post", fake_post)
    out = chat(
        {"base": "https://generativelanguage.googleapis.com/v1beta", "api_key": "AIza-test", "model": "Gemini 2.5 Pro"},
        [{"role": "system", "content": "Be helpful."}, {"role": "user", "content": "Hello"}],
    )
    assert captured["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-pro:generateContent"
    assert captured["headers"]["x-goog-api-key"] == "AIza-test"
    assert out["content"] == "Thoughtful reply."
    assert out["tokens_in"] == 50 and out["tokens_out"] == 12


def test_decomposer_preserves_context_and_code_guard():
    clf = IntentClassifier().fit(
        ["Calculate 15% of 200", "Find the mean of 1, 2, 3", "Write a python function", "What should I reply?"],
        ["calculate", "statistics", "generate", "answer_question"],
    )
    dec = Decomposer(TaskAnalyzer(clf, []))
    post = (
        "I saw a linkedin post from someone i was trying to contact. he posted this\n\n"
        "It looks simple. Almost effortless. Millions of data points. Data mapping.\n\n"
        "What do you think gets underestimated most? what do i reply to sound like a thoughtful comment"
    )
    plan = dec.plan(post)
    assert len(plan.subtasks) == 1
    assert "linkedin post" in plan.subtasks[0].text and "what do i reply" in plan.subtasks[0].text

    assert Calculator().feasibility(spec("Write a python function to calculate 15% of 2400", "calculate"), CTX) == 0.0
    assert StatisticsTool().feasibility(spec("Write python code for mean and stdev of 4, 8, 15", "statistics"), CTX) == 0.0


def test_llm_executor_preserves_backstory_when_rule_based_drops_context(monkeypatch):
    seen = {}

    class Resp:
        status_code = 200
        text = "{}"

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Here is a natural reply."}]}}]}

    def fake_post(url, headers=None, data=None, timeout=None):
        seen["payload"] = data
        return Resp()

    monkeypatch.setattr("app.engine.plugins.llm.requests.post", fake_post)
    prompt = "I have a meeting tomorrow morning. My team just shipped a release. What should I say?"
    ctx = ExecContext(
        settings={"optimize_llm_prompts": True, "llm_max_tokens": 800, "llm_confidence": 0.8},
        llm_config={"base": "https://generativelanguage.googleapis.com/v1beta", "api_key": "AIza-test", "model": "gemini-2.5-flash"},
        optimizer=PromptOptimizer(""),
    )
    res = LLMExecutor().run(spec(prompt, "answer_question"), ctx)
    assert res.text == "Here is a natural reply."
    assert "meeting tomorrow" in seen["payload"]
    assert res.meta["prompt_optimizer"]["applied"] is False
