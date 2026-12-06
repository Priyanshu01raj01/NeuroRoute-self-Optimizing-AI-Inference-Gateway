"""Aggregations over inference records (shared by the metrics API, simulations and benchmarks)."""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from typing import Any

from app.telemetry.health import percentile


def _r(x: float, n: int = 4) -> float:
    return round(float(x), n)


def summarize(records: list[dict[str, Any]], now: float | None = None) -> dict[str, Any]:
    n = len(records)
    if n == 0:
        return {
            "total_requests": 0, "requests_per_minute": 0.0, "avg_latency_ms": 0.0, "p50_latency_ms": 0.0,
            "p95_latency_ms": 0.0, "p99_latency_ms": 0.0, "success_rate": 0.0, "fallback_rate": 0.0,
            "exploration_rate": 0.0, "avg_quality": 0.0, "total_cost": 0.0, "baseline_cost": 0.0,
            "cost_saved": 0.0, "cost_saved_pct": 0.0, "avg_cost": 0.0, "model_distribution": {}, "task_distribution": {},
        }
    ok = [r for r in records if r["success"]]
    lats = [r["latency_ms"] for r in records]
    quals = [r["quality"] for r in ok if r.get("quality") is not None]
    total_cost = sum(r["actual_cost"] for r in records)
    baseline = sum(r["baseline_cost"] for r in records)
    now = now or time.time()
    # Throughput reflects real traffic; simulated batches (virtual time) would distort it.
    rpm = sum(1 for r in records if r["created_at"] >= now - 60 and r.get("source") != "simulation")
    return {
        "total_requests": n,
        "requests_per_minute": float(rpm),
        "avg_latency_ms": _r(sum(lats) / n, 1),
        "p50_latency_ms": _r(percentile(lats, 0.50), 1),
        "p95_latency_ms": _r(percentile(lats, 0.95), 1),
        "p99_latency_ms": _r(percentile(lats, 0.99), 1),
        "success_rate": _r(len(ok) / n),
        "fallback_rate": _r(sum(1 for r in records if r["fallback_used"]) / n),
        "exploration_rate": _r(sum(1 for r in records if r.get("exploration")) / n),
        "avg_quality": _r(sum(quals) / len(quals)) if quals else 0.0,
        "total_cost": _r(total_cost, 6),
        "baseline_cost": _r(baseline, 6),
        "cost_saved": _r(baseline - total_cost, 6),
        "cost_saved_pct": _r((baseline - total_cost) / baseline) if baseline > 0 else 0.0,
        "avg_cost": _r(total_cost / n, 6),
        "model_distribution": dict(Counter(r["selected_model"] for r in ok)),
        "task_distribution": dict(Counter(r["task_type"] for r in records)),
    }


def per_model(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-model telemetry. Attribution is by the model that finally served (or failed) the request."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        groups[r["selected_model"] if r["success"] else r["initial_model"]].append(r)
    out = {}
    for mid, rs in groups.items():
        ok = [r for r in rs if r["success"]]
        lats = [r["latency_ms"] for r in ok]
        quals = [r["quality"] for r in ok if r.get("quality") is not None]
        out[mid] = {
            "requests": len(rs),
            "successes": len(ok),
            "success_rate": _r(len(ok) / len(rs)),
            "avg_latency_ms": _r(sum(lats) / len(lats), 1) if lats else 0.0,
            "p95_latency_ms": _r(percentile(lats, 0.95), 1) if lats else 0.0,
            "avg_quality": _r(sum(quals) / len(quals)) if quals else None,
            "total_cost": _r(sum(r["actual_cost"] for r in rs), 6),
            "avg_cost": _r(sum(r["actual_cost"] for r in ok) / len(ok), 6) if ok else 0.0,
        }
    return out


def timeline(records: list[dict[str, Any]], buckets: int = 10, min_bucket: int = 10) -> list[dict[str, Any]]:
    """Split records (in order) into sequential windows and summarise each: shows learning over time."""
    n = len(records)
    if n == 0:
        return []
    size = max(min_bucket, -(-n // buckets))
    out = []
    for i in range(0, n, size):
        chunk = records[i : i + size]
        s = summarize(chunk, now=0)
        total_ok = sum(s["model_distribution"].values()) or 1
        out.append({
            "window": len(out) + 1,
            "start": i + 1,
            "end": i + len(chunk),
            "avg_quality": s["avg_quality"],
            "avg_cost": s["avg_cost"],
            "avg_latency_ms": s["avg_latency_ms"],
            "p95_latency_ms": s["p95_latency_ms"],
            "success_rate": s["success_rate"],
            "fallback_rate": s["fallback_rate"],
            "exploration_rate": s["exploration_rate"],
            "cost_saved_pct": s["cost_saved_pct"],
            "model_share": {k: _r(v / total_ok, 3) for k, v in s["model_distribution"].items()},
        })
    return out


def routing_by_task(records: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    out: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        if r["success"]:
            out[r["task_type"]][r["selected_model"]] += 1
    return {k: dict(v) for k, v in out.items()}


def routing_shift(records: list[dict[str, Any]], fraction: float = 0.25) -> list[dict[str, Any]]:
    """Per task: dominant model in the first vs the last `fraction` of requests."""
    n = len(records)
    if n < 8:
        return []
    k = max(1, int(n * fraction))
    early, late = routing_by_task(records[:k]), routing_by_task(records[-k:])
    rows = []
    for task in sorted(set(early) | set(late)):
        e, l = early.get(task, {}), late.get(task, {})
        e_top = max(e, key=e.get) if e else None
        l_top = max(l, key=l.get) if l else None
        e_records = [r for r in records[:k] if r["task_type"] == task and r["success"]]
        l_records = [r for r in records[-k:] if r["task_type"] == task and r["success"]]

        def avg(rs, key):
            vals = [r[key] for r in rs if r.get(key) is not None]
            return _r(sum(vals) / len(vals), 6) if vals else None

        rows.append({
            "task_type": task,
            "early_top_model": e_top, "late_top_model": l_top, "changed": e_top != l_top,
            "early_distribution": e, "late_distribution": l,
            "early_quality": avg(e_records, "quality"), "late_quality": avg(l_records, "quality"),
            "early_cost": avg(e_records, "actual_cost"), "late_cost": avg(l_records, "actual_cost"),
            "early_latency": avg(e_records, "latency_ms"), "late_latency": avg(l_records, "latency_ms"),
        })
    return rows
