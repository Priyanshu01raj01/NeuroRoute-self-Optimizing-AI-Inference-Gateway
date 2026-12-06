"""REST API (v1)."""
from __future__ import annotations

import asyncio
import time
import uuid

from fastapi import APIRouter, HTTPException, Query, Request

from app.core.container import AppState
from app.core.schemas import (
    TASK_TYPES,
    BenchmarkRequest,
    FailureModeIn,
    InferenceRequest,
    InferenceResponse,
    ModelSpecIn,
    SimulationRequest,
)
from app.simulator.runner import run_benchmark, run_simulation
from app.simulator.workloads import DEFAULT_MIX, WORKLOAD_CLASSES
from app.telemetry import metrics

router = APIRouter(prefix="/api/v1")
_sim_lock = asyncio.Lock()


def state(request: Request) -> AppState:
    return request.app.state.neuro


def _model_view(st: AppState, model_id: str, telemetry: dict | None = None) -> dict:
    a = st.registry.get(model_id)
    if a is None:
        raise HTTPException(404, f"model '{model_id}' not found")
    opt = st.optimizer
    lat_ratio, p95_ratio = opt.latency_ratio(model_id)
    learned = {}
    for task in TASK_TYPES:
        t = opt.task_stats(model_id, task)
        adj, n = opt.quality_adjustment(model_id, task)
        learned[task] = {
            "advertised_capability": round(a.spec.capability(task), 3),
            "observations": n,
            "observed_quality": round(t.quality, 4) if t and t.n else None,
            "quality_adjustment": round(adj, 4),
            "failures": t.failures if t else 0,
        }
    return {
        **a.describe(),
        "enabled": st.registry.is_enabled(model_id),
        "builtin": st.registry.is_builtin(model_id),
        "health": st.health.snapshot(model_id),
        "telemetry": (telemetry or {}).get(model_id, {"requests": 0}),
        "learned": {
            "reliability": round(opt.reliability(model_id), 4),
            "latency_ratio": round(lat_ratio, 3),
            "p95_latency_ratio": round(p95_ratio, 3),
            "per_task": learned,
        },
    }


# --- inference ----------------------------------------------------------------------------------
@router.post("/inference", response_model=InferenceResponse)
async def inference(body: InferenceRequest, request: Request) -> InferenceResponse:
    st = state(request)
    if len(body.prompt) > st.settings.max_prompt_chars:
        raise HTTPException(422, f"prompt exceeds {st.settings.max_prompt_chars} characters")
    if body.preferred_model and body.preferred_model not in st.registry:
        raise HTTPException(422, f"unknown preferred_model '{body.preferred_model}'")
    outcome = await st.engine.route(body, source="live")
    st.store.add_records([outcome.record])
    st.persist_learning()
    return outcome.response


# --- models -------------------------------------------------------------------------------------
@router.get("/models")
async def list_models(request: Request) -> dict:
    st = state(request)
    telem = metrics.per_model(st.store.all_records())
    return {"models": [_model_view(st, mid, telem) for mid in st.registry.ids()]}


@router.get("/models/{model_id}")
async def get_model(model_id: str, request: Request) -> dict:
    st = state(request)
    return _model_view(st, model_id, metrics.per_model(st.store.all_records()))


@router.post("/models/register", status_code=201)
async def register_model(spec: ModelSpecIn, request: Request) -> dict:
    st = state(request)
    if spec.model_id in st.registry and st.registry.is_builtin(spec.model_id):
        raise HTTPException(409, f"'{spec.model_id}' is a built-in model and cannot be replaced")
    try:
        st.register_model(spec)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return _model_view(st, spec.model_id)


@router.delete("/models/{model_id}")
async def delete_model(model_id: str, request: Request) -> dict:
    st = state(request)
    if model_id not in st.registry:
        raise HTTPException(404, f"model '{model_id}' not found")
    if st.registry.is_builtin(model_id):
        raise HTTPException(409, "built-in models can be disabled but not deleted")
    st.registry.unregister(model_id)
    st.store.delete_model(model_id)
    return {"deleted": model_id}


@router.post("/models/{model_id}/failure")
async def set_failure_mode(model_id: str, body: FailureModeIn, request: Request) -> dict:
    """Failure simulation: outage | flaky | slow | none."""
    st = state(request)
    a = st.registry.get(model_id)
    if a is None:
        raise HTTPException(404, f"model '{model_id}' not found")
    a.failure_mode = body.mode
    if body.mode.value == "none":
        st.health.reset(model_id)
    st.persist_model(model_id)
    st.persist_learning()
    return _model_view(st, model_id)


@router.post("/models/{model_id}/enable")
async def enable_model(model_id: str, request: Request) -> dict:
    st = state(request)
    if model_id not in st.registry:
        raise HTTPException(404, f"model '{model_id}' not found")
    st.registry.set_enabled(model_id, True)
    st.persist_model(model_id)
    return _model_view(st, model_id)


@router.post("/models/{model_id}/disable")
async def disable_model(model_id: str, request: Request) -> dict:
    st = state(request)
    if model_id not in st.registry:
        raise HTTPException(404, f"model '{model_id}' not found")
    st.registry.set_enabled(model_id, False)
    st.persist_model(model_id)
    return _model_view(st, model_id)


# --- health / metrics ---------------------------------------------------------------------------
@router.get("/health")
async def health(request: Request) -> dict:
    st = state(request)
    models = {}
    for a in st.registry.all():
        models[a.model_id] = {
            "enabled": st.registry.is_enabled(a.model_id),
            "reachable": await a.health_check(),
            "failure_mode": a.failure_mode.value,
            **st.health.snapshot(a.model_id),
        }
    healthy = sum(1 for m in models.values() if m["enabled"] and m["reachable"] and m["circuit_state"] != "open")
    return {"status": "ok" if healthy else "degraded", "healthy_models": healthy, "total_models": len(models),
            "time": time.time(), "models": models}


@router.get("/metrics")
async def get_metrics(request: Request, source: str | None = Query(None, pattern="^(live|simulation)$")) -> dict:
    st = state(request)
    records = st.store.all_records(source=source)
    s = metrics.summarize(records)
    s["per_model"] = metrics.per_model(records)
    s["source"] = source or "all"
    s["baseline_model"] = st.settings.baseline_model
    recent = records[-300:]
    s["latency_series"] = [
        {"i": i + 1, "latency_ms": r["latency_ms"], "model": r["selected_model"], "success": r["success"]} for i, r in enumerate(recent)
    ]
    return s


@router.get("/routing/history")
async def routing_history(request: Request, limit: int = Query(50, ge=1, le=500),
                          source: str | None = Query(None, pattern="^(live|simulation)$")) -> dict:
    return {"items": state(request).store.recent_records(limit, source)}


@router.get("/routing/{request_id}")
async def routing_detail(request_id: str, request: Request) -> dict:
    rec = state(request).store.get_record(request_id)
    if not rec:
        raise HTTPException(404, "request not found")
    return rec


@router.get("/events")
async def events(request: Request, limit: int = Query(30, ge=1, le=200)) -> dict:
    """Reliability events: fallbacks, failed requests and open circuit breakers."""
    st = state(request)
    recs = st.store.recent_records(1000)
    items = [
        {"request_id": r["request_id"], "created_at": r["created_at"], "source": r["source"], "task_type": r["task_type"],
         "initial_model": r["initial_model"], "selected_model": r["selected_model"], "fallback_used": r["fallback_used"],
         "success": r["success"], "error": r["error"], "prompt": r["prompt"][:120]}
        for r in recs if r["fallback_used"] or not r["success"]
    ][:limit]
    breakers = [{"model_id": mid, **st.health.snapshot(mid)} for mid in st.registry.ids()
                if st.health.state(mid) != "closed" or st.registry.get(mid).failure_mode.value != "none"]
    return {"events": items, "degraded_models": breakers}


# --- optimization -------------------------------------------------------------------------------
@router.get("/optimization")
async def optimization(request: Request) -> dict:
    st = state(request)
    opt = st.optimizer
    records = st.store.all_records()
    table = []
    for mid in st.registry.ids():
        a = st.registry.get(mid)
        for task in TASK_TYPES:
            t = opt.task_stats(mid, task)
            if not t or t.n == 0:
                continue
            adj, n = opt.quality_adjustment(mid, task)
            table.append({"model_id": mid, "task_type": task, "observations": n,
                          "advertised_capability": round(a.spec.capability(task), 3),
                          "observed_quality": round(t.quality, 4), "residual": round(t.residual, 4),
                          "applied_adjustment": round(adj, 4), "avg_cost": round(t.cost, 6), "avg_latency_ms": round(t.latency, 1)})
    return {
        "algorithm": "epsilon-greedy with decaying epsilon + shrinkage-estimated quality residuals per (model, task)",
        "total_observations": opt.total_observations,
        "explorations": opt.explorations,
        "epsilon_simulation": round(opt.epsilon(), 4),
        "epsilon_live": st.settings.exploration_epsilon_live,
        "prior_strength": st.settings.prior_strength,
        "models": {mid: {"reliability": round(opt.reliability(mid), 4), "latency_ratio": round(opt.latency_ratio(mid)[0], 3),
                         "observations": opt.models[mid].n if mid in opt.models else 0} for mid in st.registry.ids()},
        "learned": sorted(table, key=lambda r: (r["task_type"], r["model_id"])),
        "timeline": metrics.timeline(records, buckets=12),
        "routing_shift": metrics.routing_shift(records),
        "routing_by_task": metrics.routing_by_task(records),
    }


# --- simulation ---------------------------------------------------------------------------------
@router.get("/simulation/workloads")
async def workloads() -> dict:
    return {"classes": WORKLOAD_CLASSES, "default_mix": DEFAULT_MIX, "sizes": [100, 500, 1000]}


@router.post("/simulation/run")
async def simulation_run(body: SimulationRequest, request: Request) -> dict:
    st = state(request)
    if body.strategy == "static" and (not body.static_model or body.static_model not in st.registry):
        raise HTTPException(422, "static strategy requires a registered static_model")
    if body.failure_model and body.failure_model not in st.registry:
        raise HTTPException(422, f"unknown failure_model '{body.failure_model}'")
    if _sim_lock.locked():
        raise HTTPException(409, "a simulation is already running")
    async with _sim_lock:
        failure = ({"model": body.failure_model, "start": body.failure_start, "end": max(body.failure_start, body.failure_end)}
                   if body.failure_model else None)
        # record=False runs against a throwaway optimizer so live learning is untouched.
        opt = st.optimizer
        if not body.record:
            from app.optimizer.adaptive import AdaptiveOptimizer
            opt = AdaptiveOptimizer(st.settings)
            opt.load(st.optimizer.export())
        sim_id, summary, records = await run_simulation(
            st.registry, opt, st.settings, num_requests=body.num_requests, seed=body.seed, mode=body.mode,
            strategy=body.strategy, static_model=body.static_model, workload_mix=body.workload_mix, failure=failure,
        )
        summary["recorded"] = body.record
        if body.record:
            st.store.add_records(records, simulation_id=sim_id)
            st.persist_learning()
        st.store.save_simulation(sim_id, "simulation", body.model_dump(), summary)
        return summary


@router.post("/simulation/benchmark")
async def simulation_benchmark(body: BenchmarkRequest, request: Request) -> dict:
    st = state(request)
    if body.static_model not in st.registry:
        raise HTTPException(422, f"unknown static_model '{body.static_model}'")
    if _sim_lock.locked():
        raise HTTPException(409, "a simulation is already running")
    async with _sim_lock:
        result = await run_benchmark(st.registry, st.settings, num_requests=body.num_requests, seed=body.seed,
                                     static_model=body.static_model, workload_mix=body.workload_mix)
        bench_id = "bench_" + uuid.uuid4().hex[:10]
        result["benchmark_id"] = bench_id
        st.store.save_simulation(bench_id, "benchmark", body.model_dump(), result)
        return result


@router.get("/simulation/results")
async def simulation_results(request: Request, kind: str | None = Query(None, pattern="^(simulation|benchmark)$"),
                             limit: int = Query(10, ge=1, le=50)) -> dict:
    return {"items": state(request).store.list_simulations(limit, kind)}


# --- admin --------------------------------------------------------------------------------------
@router.post("/admin/reset")
async def admin_reset(request: Request) -> dict:
    """Clear telemetry, learned state and failure injections (demo convenience)."""
    st = state(request)
    if _sim_lock.locked():
        raise HTTPException(409, "a simulation is running")
    st.reset()
    return {"reset": True}
