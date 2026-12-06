"""Model health tracking and circuit breaker.

States: closed (normal) → open (after N consecutive failures or a high error rate over the
recent window; the model is skipped by the router) → half_open (after a cooldown; one trial
request is allowed) → closed on success / open again on failure.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from app.core.config import Settings


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


@dataclass
class _ModelHealth:
    outcomes: deque = field(default_factory=lambda: deque(maxlen=50))  # (success, timeout, latency, ts)
    consecutive_failures: int = 0
    state: str = "closed"
    opened_at: float | None = None
    trips: int = 0
    last_error: str | None = None
    total: int = 0
    failures: int = 0


class HealthTracker:
    def __init__(self, settings: Settings, clock: Callable[[], float] = time.time):
        self.s = settings
        self.clock = clock
        self._m: dict[str, _ModelHealth] = {}

    def _get(self, model_id: str) -> _ModelHealth:
        return self._m.setdefault(model_id, _ModelHealth())

    def reset(self, model_id: str | None = None) -> None:
        if model_id is None:
            self._m.clear()
        else:
            self._m.pop(model_id, None)

    # --- circuit breaker ----------------------------------------------------------------------
    def state(self, model_id: str) -> str:
        h = self._get(model_id)
        if h.state == "open" and h.opened_at is not None and self.clock() - h.opened_at >= self.s.breaker_cooldown_s:
            h.state = "half_open"
        return h.state

    def allow(self, model_id: str) -> bool:
        return self.state(model_id) != "open"

    def record(self, model_id: str, success: bool, latency_ms: float, timeout: bool = False, error: str | None = None) -> None:
        h = self._get(model_id)
        now = self.clock()
        h.outcomes.append((success, timeout, latency_ms, now))
        h.total += 1
        if success:
            h.consecutive_failures = 0
            if h.state in ("half_open", "open"):
                h.state, h.opened_at = "closed", None
            return
        h.failures += 1
        h.consecutive_failures += 1
        h.last_error = error
        state = self.state(model_id)
        if state == "half_open":
            self._trip(h, now)
            return
        window = list(h.outcomes)[-self.s.breaker_window :]
        err_rate = sum(1 for o in window if not o[0]) / len(window)
        if h.consecutive_failures >= self.s.breaker_failure_threshold or (
            len(window) >= self.s.breaker_window // 2 and err_rate >= self.s.breaker_error_rate
        ):
            if state == "closed":
                self._trip(h, now)

    def _trip(self, h: _ModelHealth, now: float) -> None:
        h.state, h.opened_at = "open", now
        h.trips += 1

    # --- scores / snapshots ------------------------------------------------------------------
    def health_score(self, model_id: str) -> float:
        """1.0 = perfectly healthy. Recent error/timeout rates and breaker state lower it."""
        state = self.state(model_id)
        if state == "open":
            return 0.0
        h = self._get(model_id)
        cutoff = self.clock() - self.s.health_window_s
        window = [o for o in list(h.outcomes)[-20:] if o[3] >= cutoff]
        if not window:
            return 1.0 if state == "closed" else 0.5
        # Smoothed rates (+4 pseudo-successes) so a single blip doesn't mark a model unhealthy.
        err = sum(1 for o in window if not o[0]) / (len(window) + 4)
        tmo = sum(1 for o in window if o[1]) / (len(window) + 4)
        recent_streak = h.consecutive_failures if window and not window[-1][0] else 0
        score = max(0.0, 1.0 - 1.2 * err - 0.5 * tmo - 0.08 * min(recent_streak, 5))
        return score * (0.5 if state == "half_open" else 1.0)

    def snapshot(self, model_id: str) -> dict:
        h = self._get(model_id)
        state = self.state(model_id)
        window = list(h.outcomes)
        lats = [o[2] for o in window if o[0]]
        n = len(window)
        return {
            "circuit_state": state,
            "health_score": round(self.health_score(model_id), 3),
            "availability": round(1 - sum(1 for o in window if not o[0]) / n, 3) if n else 1.0,
            "error_rate": round(sum(1 for o in window if not o[0]) / n, 3) if n else 0.0,
            "timeout_rate": round(sum(1 for o in window if o[1]) / n, 3) if n else 0.0,
            "avg_latency_ms": round(sum(lats) / len(lats), 1) if lats else 0.0,
            "p95_latency_ms": round(percentile(lats, 0.95), 1) if lats else 0.0,
            "recent_failures": sum(1 for o in window[-20:] if not o[0]),
            "consecutive_failures": h.consecutive_failures,
            "breaker_trips": h.trips,
            "last_error": h.last_error,
            "window_size": n,
        }

    def export(self) -> dict:
        return {k: {"state": v.state, "opened_at": v.opened_at, "trips": v.trips, "consecutive_failures": v.consecutive_failures,
                    "outcomes": [list(o) for o in v.outcomes], "last_error": v.last_error} for k, v in self._m.items()}

    def load(self, data: dict) -> None:
        for k, v in (data or {}).items():
            h = self._get(k)
            h.state, h.opened_at, h.trips = v.get("state", "closed"), v.get("opened_at"), v.get("trips", 0)
            h.consecutive_failures = v.get("consecutive_failures", 0)
            h.last_error = v.get("last_error")
            for o in v.get("outcomes", []):
                h.outcomes.append(tuple(o))
