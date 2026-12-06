"""Weighted multi-factor model scoring.

score = Σ weight_f · factor_f  −  Σ penalties

factors (each in [0, 1]):
  quality      expected quality vs the request's quality requirement (satisficing: shortfalls
               are penalised hard, surplus quality above the requirement counts less)
  reliability  learned success probability (Beta prior + decayed observations)
  latency      1 / (1 + expected_latency / latency_ref)
  cost         1 / (1 + estimated_cost / cost_ref)
  health       live health score from the health tracker / circuit breaker

penalties:
  latency_budget  expected p95 latency exceeds max_latency_ms
  cost_budget     estimated cost exceeds max_cost

Weights come from the routing mode. AUTO derives them from the request analysis.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.schemas import RequestAnalysis, RoutingMode

FACTORS = ("quality", "reliability", "latency", "cost", "health")

MODE_WEIGHTS: dict[RoutingMode, dict[str, float]] = {
    RoutingMode.BALANCED: {"quality": 0.42, "reliability": 0.13, "latency": 0.20, "cost": 0.20, "health": 0.05},
    RoutingMode.LOW_LATENCY: {"quality": 0.22, "reliability": 0.13, "latency": 0.50, "cost": 0.10, "health": 0.05},
    RoutingMode.LOW_COST: {"quality": 0.22, "reliability": 0.13, "latency": 0.10, "cost": 0.50, "health": 0.05},
    RoutingMode.HIGH_QUALITY: {"quality": 0.68, "reliability": 0.14, "latency": 0.05, "cost": 0.05, "health": 0.08},
}


@dataclass
class ScoringConfig:
    latency_ref_ms: float = 1_000.0
    cost_ref: float = 0.005
    surplus_quality_slope: float = 0.6
    shortfall_quality_slope: float = 1.0
    budget_penalty_base: float = 0.10
    budget_penalty_scale: float = 0.35


def weights_for(mode: RoutingMode, a: RequestAnalysis) -> dict[str, float]:
    if mode != RoutingMode.AUTO:
        return dict(MODE_WEIGHTS[mode])
    raw = {
        "quality": 0.2 + 0.8 * a.quality_requirement**2,
        "reliability": 0.12,
        "latency": 0.05 + 0.30 * a.latency_sensitivity,
        "cost": 0.05 + 0.30 * a.cost_sensitivity,
        "health": 0.06,
    }
    total = sum(raw.values())
    return {k: round(v / total, 4) for k, v in raw.items()}


def quality_factor(q: float, required: float, cfg: ScoringConfig, surplus_slope: float | None = None) -> float:
    slope = cfg.surplus_quality_slope if surplus_slope is None else surplus_slope
    if q >= required:
        return min(1.0, required + slope * (q - required))
    return max(0.0, q - cfg.shortfall_quality_slope * (required - q))


def latency_factor(latency_ms: float, cfg: ScoringConfig) -> float:
    return 1.0 / (1.0 + latency_ms / cfg.latency_ref_ms)


def cost_factor(cost: float, cfg: ScoringConfig) -> float:
    return 1.0 / (1.0 + cost / cfg.cost_ref)


def budget_penalty(value: float, budget: float | None, cfg: ScoringConfig) -> float:
    if budget is None or value <= budget:
        return 0.0
    return cfg.budget_penalty_base + cfg.budget_penalty_scale * min(2.0, (value - budget) / budget)
