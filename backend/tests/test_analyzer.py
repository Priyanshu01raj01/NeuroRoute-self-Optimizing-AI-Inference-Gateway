import pytest

from app.core.schemas import InferenceRequest
from app.router.analyzer import HeuristicAnalyzer

A = HeuristicAnalyzer()


@pytest.mark.parametrize("prompt,task", [
    ("What is HTTP?", "question_answering"),
    ("Write a Python function that detects duplicate values in a list.", "coding"),
    ("Analyze a complex algorithmic problem.", "reasoning"),
    ("Summarize this article: revenue grew 10%.", "summarization"),
    ("Translate 'hello world' into French", "translation"),
    ("Write a haiku about autumn", "creative"),
    ("Classify the sentiment of this review: great food", "classification"),
    ("Compute the correlation and trend in this dataset of monthly sales", "data_analysis"),
    ("Hello there", "general"),
    ("word " * 8000, "long_context"),
])
def test_task_type(prompt, task):
    assert A.analyze(InferenceRequest(prompt=prompt)).task_type == task


def test_complexity_and_requirements_ordering():
    simple = A.analyze(InferenceRequest(prompt="What is HTTP?"))
    hard = A.analyze(InferenceRequest(prompt="Analyze a complex algorithmic problem."))
    code = A.analyze(InferenceRequest(prompt="Write a Python function that detects duplicate values in a list."))
    assert simple.complexity < 0.3 < hard.complexity
    assert hard.reasoning_requirement > 0.8 > simple.reasoning_requirement
    assert code.coding_requirement >= 0.6 > simple.coding_requirement
    for a in (simple, hard, code):
        for f in ("complexity", "reasoning_requirement", "coding_requirement", "quality_requirement",
                  "cost_sensitivity", "latency_sensitivity"):
            assert 0.0 <= getattr(a, f) <= 1.0


def test_constraints_raise_sensitivity():
    base = A.analyze(InferenceRequest(prompt="Explain DNS"))
    tight = A.analyze(InferenceRequest(prompt="Explain DNS", max_latency_ms=300, max_cost=0.0001))
    assert tight.latency_sensitivity > base.latency_sensitivity
    assert tight.cost_sensitivity > base.cost_sensitivity
