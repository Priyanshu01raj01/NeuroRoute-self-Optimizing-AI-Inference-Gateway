from app.core.schemas import RoutingMode
from app.optimizer.adaptive import AdaptiveOptimizer
from app.simulator.runner import run_benchmark, run_simulation
from app.simulator.workloads import WORKLOAD_CLASSES, WorkloadGenerator


def test_workload_generator_covers_classes_and_is_deterministic():
    a = [w.request.prompt for w in WorkloadGenerator(5).generate(300)]
    b = [w.request.prompt for w in WorkloadGenerator(5).generate(300)]
    assert a == b
    classes = {w.workload_class for w in WorkloadGenerator(5).generate(500)}
    assert classes == set(WORKLOAD_CLASSES)


async def test_simulation_metrics_are_consistent(registry, settings):
    _, s, records = await run_simulation(registry, AdaptiveOptimizer(settings), settings, num_requests=200, seed=3,
                                         mode=RoutingMode.AUTO, strategy="adaptive", static_model=None, workload_mix=None, failure=None)
    assert s["total_requests"] == len(records) == 200
    assert sum(s["model_distribution"].values()) == sum(1 for r in records if r["success"])
    assert abs(s["total_cost"] - sum(r["actual_cost"] for r in records)) < 1e-4
    assert s["p50_latency_ms"] <= s["p95_latency_ms"] <= s["p99_latency_ms"]
    assert sum(t["end"] - t["start"] + 1 for t in s["timeline"]) == 200
    assert 0 < s["avg_quality"] <= 1


async def test_failure_injection_triggers_fallback_and_breaker(registry, settings):
    _, s, records = await run_simulation(registry, AdaptiveOptimizer(settings), settings, num_requests=300, seed=9,
                                         mode=RoutingMode.AUTO, strategy="adaptive", static_model=None,
                                         workload_mix={"coding": 1.0}, failure={"model": "NeuroCode", "start": 0.3, "end": 0.7})
    window = records[90:210]
    assert any(r["fallback_used"] for r in window)
    assert all(r["selected_model"] != "NeuroCode" for r in window if r["success"])
    assert s["success_rate"] > 0.97
    assert s["health_end"]["NeuroCode"]["breaker_trips"] >= 1
    assert registry.get("NeuroCode").failure_mode.value == "none"  # live adapter untouched


async def test_benchmark_compares_static_and_adaptive(registry, settings):
    b = await run_benchmark(registry, settings, num_requests=300, seed=21, static_model="NeuroReason", workload_mix=None)
    res = b["results"]
    assert set(res) == {"adaptive", "static:NeuroFast", "static:NeuroBalanced", "static:NeuroReason", "static:NeuroCode"}
    assert all(r["total_requests"] == 300 for r in res.values())
    st = res["static:NeuroReason"]
    assert set(st["model_distribution"]) == {"NeuroReason"}  # static really is static
    assert len(res["adaptive"]["model_distribution"]) >= 3
    c = b["comparison"]
    assert c["total_cost"]["adaptive"] == res["adaptive"]["total_cost"] and c["total_cost"]["static"] == st["total_cost"]
    # The adaptive router should be far cheaper and faster than always using the premium model
    assert res["adaptive"]["total_cost"] < st["total_cost"] * 0.8
    assert res["adaptive"]["avg_latency_ms"] < st["avg_latency_ms"]
    # ...and better quality than always using the cheap model
    assert res["adaptive"]["avg_quality"] > res["static:NeuroFast"]["avg_quality"]


async def test_benchmark_is_reproducible(registry, settings):
    b1 = await run_benchmark(registry, settings, num_requests=100, seed=4, static_model="NeuroBalanced", workload_mix=None)
    b2 = await run_benchmark(registry, settings, num_requests=100, seed=4, static_model="NeuroBalanced", workload_mix=None)
    assert b1["comparison"] == b2["comparison"]
