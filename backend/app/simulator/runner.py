"""Simulation + static-vs-adaptive benchmark engine.

Every simulated request goes through the real pipeline: generate workload → analyze → route →
invoke (simulated adapter: latency, failures, quality) → cost → record → optimizer update.
Simulations run in virtual time (adapters don't sleep) so 1000 requests take a few seconds.
"""
from __future__ import annotations

import copy
import random
import time
import uuid
from typing import Any

from app.core.config import Settings
from app.core.schemas import FailureMode, InferenceRequest, RoutingMode
from app.models.registry import ModelRegistry
from app.optimizer.adaptive import AdaptiveOptimizer
from app.router.engine import RoutingEngine
from app.simulator.workloads import WorkloadGenerator
from app.telemetry import metrics
from app.telemetry.health import HealthTracker

VIRTUAL_INTERARRIVAL_S = 0.25


class VirtualClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


def clone_registry(registry: ModelRegistry) -> ModelRegistry:
    """Independent adapter copies so simulated failure injection never touches live models."""
    r = ModelRegistry()
    for a in registry.all():
        r.register(copy.copy(a), builtin=registry.is_builtin(a.model_id), enabled=registry.is_enabled(a.model_id))
    return r


async def run_workload(
    engine: RoutingEngine,
    workloads: list,
    *,
    seed: int,
    clock: VirtualClock,
    strategy: str = "adaptive",
    static_model: str | None = None,
    mode_override: RoutingMode | None = None,
    failure: dict[str, Any] | None = None,
    source: str = "simulation",
) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    records: list[dict[str, Any]] = []
    n = len(workloads)
    fail_adapter = engine.registry.get(failure["model"]) if failure else None
    original_mode = fail_adapter.failure_mode if fail_adapter else None
    try:
        for i, w in enumerate(workloads):
            if fail_adapter is not None:
                in_window = failure["start"] * n <= i < failure["end"] * n
                fail_adapter.failure_mode = FailureMode.OUTAGE if in_window else original_mode
            req: InferenceRequest = w.request
            if mode_override is not None and mode_override != RoutingMode.AUTO:
                req = req.model_copy(update={"mode": mode_override})
            out = await engine.route(
                req,
                time_scale=0.0,
                rng=rng,
                epsilon=engine.optimizer.epsilon(),
                static_model=static_model if strategy == "static" else None,
                allow_fallback=strategy != "static",
                source=source,
            )
            rec = out.record
            rec["workload_class"] = w.workload_class
            records.append(rec)
            clock.advance(VIRTUAL_INTERARRIVAL_S + rec["latency_ms"] / 1000 * 0.1)
    finally:
        if fail_adapter is not None:
            fail_adapter.failure_mode = original_mode
    return records


def summarize_run(records: list[dict[str, Any]]) -> dict[str, Any]:
    s = metrics.summarize(records, now=0)
    s.pop("requests_per_minute", None)
    s["per_model"] = metrics.per_model(records)
    s["timeline"] = metrics.timeline(records)
    s["routing_shift"] = metrics.routing_shift(records)
    s["routing_by_task"] = metrics.routing_by_task(records)
    return s


async def run_simulation(
    registry: ModelRegistry, optimizer: AdaptiveOptimizer, settings: Settings, *, num_requests: int, seed: int | None,
    mode: RoutingMode, strategy: str, static_model: str | None, workload_mix: dict[str, float] | None,
    failure: dict[str, Any] | None,
) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    seed = seed if seed is not None else random.randrange(1_000_000)
    sim_id = "sim_" + uuid.uuid4().hex[:10]
    clock = VirtualClock()
    engine = RoutingEngine(clone_registry(registry), optimizer, HealthTracker(settings, clock=clock), settings)
    workloads = WorkloadGenerator(seed, workload_mix).generate(num_requests)
    started = time.perf_counter()
    records = await run_workload(engine, workloads, seed=seed + 1, clock=clock, strategy=strategy,
                                 static_model=static_model, mode_override=mode, failure=failure)
    summary = summarize_run(records)
    summary.update({
        "simulation_id": sim_id, "seed": seed, "num_requests": num_requests, "strategy": strategy,
        "static_model": static_model, "wall_time_s": round(time.perf_counter() - started, 3),
        "epsilon_end": round(optimizer.epsilon(), 4), "failure_injection": failure,
        "health_end": {mid: engine.health.snapshot(mid) for mid in engine.registry.ids()},
    })
    return sim_id, summary, records


async def run_benchmark(
    registry: ModelRegistry, settings: Settings, *, num_requests: int, seed: int | None, static_model: str,
    workload_mix: dict[str, float] | None,
) -> dict[str, Any]:
    """Same generated workload, isolated state per strategy: adaptive (cold start) vs static baselines."""
    seed = seed if seed is not None else random.randrange(1_000_000)
    workloads = WorkloadGenerator(seed, workload_mix).generate(num_requests)
    results: dict[str, dict[str, Any]] = {}

    async def run(label: str, strategy: str, model: str | None):
        clock = VirtualClock()
        engine = RoutingEngine(clone_registry(registry), AdaptiveOptimizer(settings), HealthTracker(settings, clock=clock), settings)
        recs = await run_workload(engine, workloads, seed=seed + 1, clock=clock, strategy=strategy, static_model=model, source="benchmark")
        s = metrics.summarize(recs, now=0)
        s.pop("requests_per_minute", None)
        s["timeline"] = metrics.timeline(recs)
        s["per_model"] = metrics.per_model(recs)
        results[label] = s

    started = time.perf_counter()
    await run("adaptive", "adaptive", None)
    for mid in registry.ids():
        await run(f"static:{mid}", "static", mid)

    static_key = f"static:{static_model}" if f"static:{static_model}" in results else next(k for k in results if k.startswith("static:"))
    a, st = results["adaptive"], results[static_key]

    def delta(key: str, lower_is_better: bool) -> dict[str, Any]:
        av, sv = a[key], st[key]
        rel = (av - sv) / sv if sv else 0.0
        better = av < sv if lower_is_better else av > sv
        return {"adaptive": av, "static": sv, "relative_change": round(rel, 4), "adaptive_better": better}

    comparison = {
        "avg_latency_ms": delta("avg_latency_ms", True),
        "p95_latency_ms": delta("p95_latency_ms", True),
        "total_cost": delta("total_cost", True),
        "success_rate": delta("success_rate", False),
        "avg_quality": delta("avg_quality", False),
        "fallback_rate": delta("fallback_rate", True),
    }
    return {
        "seed": seed,
        "num_requests": num_requests,
        "static_model": static_key.split(":", 1)[1],
        "comparison": comparison,
        "results": results,
        "wall_time_s": round(time.perf_counter() - started, 3),
    }
