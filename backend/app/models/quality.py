"""Shared expected-quality model.

The router uses this with a model's *advertised* metadata to form a prior; the simulator uses
it with the model's *hidden true* characteristics (+ noise) to produce a ground-truth quality
score. The optimizer closes the gap between the two from observations.
"""
from __future__ import annotations

from app.core.schemas import RequestAnalysis


def clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def expected_quality(capability: float, reasoning_strength: float, coding_ability: float, a: RequestAnalysis) -> float:
    q = capability * (1 - 0.35 * a.complexity * (1 - reasoning_strength))
    q -= 0.5 * max(0.0, a.reasoning_requirement - reasoning_strength)
    q -= 0.4 * max(0.0, a.coding_requirement - coding_ability)
    return clip01(q)
