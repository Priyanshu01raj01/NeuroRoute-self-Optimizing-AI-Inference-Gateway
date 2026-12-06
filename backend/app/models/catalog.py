"""Default simulated model catalog.

`advertised` values are what the router sees. `sim` describes how each model *actually*
behaves in simulation; the differences are deliberate so the optimizer has something real to
learn: NeuroFast is weaker at summarization/creative work than advertised, NeuroBalanced is
better at long-context and summarization work but ~30% slower than advertised, NeuroReason is
weaker at creative writing, and NeuroCode is better at data analysis than advertised.
"""
from __future__ import annotations

from typing import Any

DEFAULT_MODELS: list[dict[str, Any]] = [
    {
        "model_id": "NeuroFast",
        "provider": "simulated",
        "description": "Low latency, low cost, limited reasoning.",
        "capabilities": {
            "general": 0.78, "question_answering": 0.80, "reasoning": 0.45, "coding": 0.50, "summarization": 0.66,
            "translation": 0.72, "creative": 0.60, "data_analysis": 0.50, "classification": 0.84, "long_context": 0.40,
        },
        "reasoning_strength": 0.40,
        "context_window": 16_000,
        "cost_per_1k_input": 0.0002,
        "cost_per_1k_output": 0.0006,
        "base_latency_ms": 110,
        "latency_per_output_token_ms": 0.6,
        "sim": {"quality_offsets": {"summarization": -0.16, "creative": -0.14, "question_answering": 0.04}, "failure_rate": 0.01},
    },
    {
        "model_id": "NeuroBalanced",
        "provider": "simulated",
        "description": "Medium latency and cost, broad capabilities.",
        "capabilities": {
            "general": 0.86, "question_answering": 0.86, "reasoning": 0.70, "coding": 0.74, "summarization": 0.82,
            "translation": 0.86, "creative": 0.80, "data_analysis": 0.76, "classification": 0.86, "long_context": 0.80,
        },
        "reasoning_strength": 0.66,
        "context_window": 128_000,
        "cost_per_1k_input": 0.002,
        "cost_per_1k_output": 0.006,
        "base_latency_ms": 320,
        "latency_per_output_token_ms": 1.5,
        "sim": {
            "quality_offsets": {"summarization": 0.06, "long_context": 0.09, "creative": 0.06},
            "latency_multiplier": 1.3,
            "failure_rate": 0.015,
        },
    },
    {
        "model_id": "NeuroReason",
        "provider": "simulated",
        "description": "High latency, high cost, strongest reasoning.",
        "capabilities": {
            "general": 0.90, "question_answering": 0.91, "reasoning": 0.96, "coding": 0.86, "summarization": 0.88,
            "translation": 0.86, "creative": 0.86, "data_analysis": 0.92, "classification": 0.88, "long_context": 0.86,
        },
        "reasoning_strength": 0.95,
        "context_window": 200_000,
        "cost_per_1k_input": 0.012,
        "cost_per_1k_output": 0.048,
        "base_latency_ms": 850,
        "latency_per_output_token_ms": 3.6,
        "timeout_ms": 10_000,
        "sim": {"quality_offsets": {"creative": -0.14, "summarization": -0.06}, "failure_rate": 0.02},
    },
    {
        "model_id": "NeuroCode",
        "provider": "simulated",
        "description": "Optimized for programming tasks.",
        "capabilities": {
            "general": 0.72, "question_answering": 0.74, "reasoning": 0.74, "coding": 0.95, "summarization": 0.66,
            "translation": 0.62, "creative": 0.55, "data_analysis": 0.80, "classification": 0.78, "long_context": 0.70,
        },
        "reasoning_strength": 0.74,
        "context_window": 64_000,
        "cost_per_1k_input": 0.0025,
        "cost_per_1k_output": 0.008,
        "base_latency_ms": 280,
        "latency_per_output_token_ms": 1.3,
        "sim": {"quality_offsets": {"data_analysis": 0.12}, "reasoning_offset": 0.04, "failure_rate": 0.01},
    },
]
