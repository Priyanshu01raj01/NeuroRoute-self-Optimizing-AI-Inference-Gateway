"""Adaptive optimizer: learns from inference outcomes and feeds corrections back into scoring.

What it is (deliberately simple and inspectable):

* Quality: for every (model, task_type) it keeps a running mean of the *residual*
  `observed_quality - prior_expected_quality`. The router adds a shrunk residual
  `n / (n + k) * residual` to its prior, so with few observations the advertised metadata
  dominates and with many observations the evidence dominates (a Bayesian-style shrinkage
  estimate). Mean → EWMA after warm-up so it tracks drift.
* Reliability: per-model success/failure counts on top of a Beta prior, with exponential
  decay so old failures fade.
* Latency: per-model ratio of observed / advertised latency (EWMA + recent window for p95).
* Exploration: epsilon-greedy with a decaying epsilon. When exploring, the router picks a
  random *safe* alternative (eligible, within a score margin of the best), never a model that
  violates hard constraints.

It is a contextual-bandit-inspired heuristic, not a full reinforcement-learning system.
"""
from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field

from app.core.config import Settings
from app.telemetry.health import percentile


@dataclass
class TaskStats:
    n: int = 0
    residual: float = 0.0  # mean (then EWMA) of observed - prior quality
    quality: float = 0.0  # mean observed quality (for display)
    cost: float = 0.0
    latency: float = 0.0
    successes: int = 0
    failures: int = 0


@dataclass
class ModelStats:
    successes: float = 0.0  # decayed counts
    failures: float = 0.0
    n: int = 0
    latency_ratio: float = 1.0
    ratios: deque = field(default_factory=lambda: deque(maxlen=200))
    tasks: dict[str, TaskStats] = field(default_factory=dict)


class AdaptiveOptimizer:
    PRIOR_SUCCESS = 0.97
    DECAY = 0.995

    def __init__(self, settings: Settings):
        self.s = settings
        self.models: dict[str, ModelStats] = {}
        self.total_observations = 0
        self.explorations = 0

    # --- reading ------------------------------------------------------------------------------
    def _m(self, model_id: str) -> ModelStats:
        return self.models.setdefault(model_id, ModelStats())

    def task_stats(self, model_id: str, task: str) -> TaskStats | None:
        m = self.models.get(model_id)
        return m.tasks.get(task) if m else None

    def quality_adjustment(self, model_id: str, task: str) -> tuple[float, int]:
        t = self.task_stats(model_id, task)
        if not t or t.n == 0:
            return 0.0, 0
        w = t.n / (t.n + self.s.prior_strength)
        return w * t.residual, t.n

    def reliability(self, model_id: str) -> float:
        m = self.models.get(model_id)
        k = self.s.prior_strength
        a, b = self.PRIOR_SUCCESS * k, (1 - self.PRIOR_SUCCESS) * k
        if m:
            a, b = a + m.successes, b + m.failures
        return a / (a + b)

    def latency_ratio(self, model_id: str) -> tuple[float, float]:
        """(expected ratio, p95 ratio) of observed vs advertised latency."""
        m = self.models.get(model_id)
        if not m or len(m.ratios) < 3:
            return 1.0, 1.35
        w = len(m.ratios) / (len(m.ratios) + self.s.prior_strength)
        mean = 1.0 + w * (m.latency_ratio - 1.0)
        p95 = max(mean, percentile(list(m.ratios), 0.95))
        return mean, w * p95 + (1 - w) * 1.35

    def epsilon(self) -> float:
        s = self.s
        return s.exploration_epsilon_min + (s.exploration_epsilon_start - s.exploration_epsilon_min) * math.exp(
            -self.total_observations / s.exploration_decay_obs
        )

    def should_explore(self, rng: random.Random, epsilon: float) -> bool:
        return rng.random() < epsilon

    # --- writing ------------------------------------------------------------------------------
    def record_failure(self, model_id: str, task: str) -> None:
        m = self._m(model_id)
        m.successes *= self.DECAY
        m.failures = m.failures * self.DECAY + 1
        m.tasks.setdefault(task, TaskStats()).failures += 1

    def record_success(
        self, model_id: str, task: str, quality: float | None, prior_quality: float, latency_ms: float,
        advertised_latency_ms: float, cost: float,
    ) -> None:
        m = self._m(model_id)
        m.successes = m.successes * self.DECAY + 1
        m.failures *= self.DECAY
        m.n += 1
        self.total_observations += 1
        ratio = latency_ms / max(advertised_latency_ms, 1.0)
        m.ratios.append(ratio)
        m.latency_ratio = ratio if m.n == 1 else (1 - self.s.ewma_alpha) * m.latency_ratio + self.s.ewma_alpha * ratio

        t = m.tasks.setdefault(task, TaskStats())
        t.n += 1
        t.successes += 1
        alpha = max(1.0 / t.n, self.s.ewma_alpha)
        if quality is not None:
            t.residual += alpha * ((quality - prior_quality) - t.residual)
            t.quality += alpha * (quality - t.quality)
        t.cost += alpha * (cost - t.cost)
        t.latency += alpha * (latency_ms - t.latency)

    # --- persistence --------------------------------------------------------------------------
    def export(self) -> dict:
        return {
            "total_observations": self.total_observations,
            "explorations": self.explorations,
            "models": {
                mid: {
                    "successes": m.successes, "failures": m.failures, "n": m.n, "latency_ratio": m.latency_ratio,
                    "ratios": list(m.ratios), "tasks": {k: vars(v) for k, v in m.tasks.items()},
                }
                for mid, m in self.models.items()
            },
        }

    def load(self, data: dict | None) -> None:
        self.models.clear()
        if not data:
            self.total_observations = self.explorations = 0
            return
        self.total_observations = int(data.get("total_observations", 0))
        self.explorations = int(data.get("explorations", 0))
        for mid, d in data.get("models", {}).items():
            m = ModelStats(successes=d["successes"], failures=d["failures"], n=d["n"], latency_ratio=d["latency_ratio"])
            m.ratios.extend(d.get("ratios", []))
            m.tasks = {k: TaskStats(**v) for k, v in d.get("tasks", {}).items()}
            self.models[mid] = m

    def reset(self) -> None:
        self.load(None)
