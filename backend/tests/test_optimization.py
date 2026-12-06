"""Historical performance must change future routing."""
from app.core.schemas import RoutingMode
from app.models.registry import ModelRegistry, build_adapter, default_payloads
from app.optimizer.adaptive import AdaptiveOptimizer
from app.simulator.runner import run_simulation

CODING = "Write a Python function that detects duplicate values in a list."


async def test_poor_observed_quality_moves_traffic_away(engine, route):
    assert (await route(CODING)).response.selected_model == "NeuroCode"
    a = engine.analyzer.analyze(__import__("app.core.schemas", fromlist=["InferenceRequest"]).InferenceRequest(prompt=CODING))
    prior = engine.prior_quality(engine.registry.get("NeuroCode"), a)
    for _ in range(30):
        engine.optimizer.record_success("NeuroCode", "coding", quality=0.35, prior_quality=prior, latency_ms=700,
                                        advertised_latency_ms=700, cost=0.003)
    out = await route(CODING)
    assert out.response.selected_model != "NeuroCode"
    code = next(c for c in out.candidates if c.model_id == "NeuroCode")
    assert code.learned_observations >= 30 and code.expected_quality < prior


async def test_repeated_failures_lower_reliability(engine):
    r0 = engine.optimizer.reliability("NeuroFast")
    for _ in range(10):
        engine.optimizer.record_failure("NeuroFast", "general")
    assert engine.optimizer.reliability("NeuroFast") < r0 - 0.2


async def test_slower_than_advertised_latency_is_learned(engine):
    for _ in range(50):
        engine.optimizer.record_success("NeuroBalanced", "general", 0.8, 0.8, latency_ms=2000, advertised_latency_ms=1000, cost=0.001)
    ratio, p95 = engine.optimizer.latency_ratio("NeuroBalanced")
    assert ratio > 1.6 and p95 >= ratio


async def test_simulation_learns_hidden_model_behaviour(settings):
    """NeuroFast is advertised as OK at creative writing but is secretly weak at it.
    After a simulated workload the router should stop sending creative work to it."""
    reg = ModelRegistry()
    for p in default_payloads():
        reg.register(build_adapter(p, settings))
    opt = AdaptiveOptimizer(settings)
    _, summary, records = await run_simulation(
        reg, opt, settings, num_requests=400, seed=11, mode=RoutingMode.AUTO, strategy="adaptive",
        static_model=None, workload_mix={"creative": 1.0}, failure=None,
    )
    early = [r["selected_model"] for r in records[:40]]
    late = [r["selected_model"] for r in records[-100:]]
    assert late.count("NeuroFast") / len(late) < early.count("NeuroFast") / len(early)
    first_q = summary["timeline"][0]["avg_quality"]
    last_q = summary["timeline"][-1]["avg_quality"]
    assert last_q > first_q
    assert opt.task_stats("NeuroFast", "creative").residual < -0.05


async def test_optimizer_state_round_trips(engine):
    engine.optimizer.record_success("NeuroCode", "coding", 0.9, 0.8, 500, 400, 0.002)
    engine.optimizer.record_failure("NeuroCode", "coding")
    data = engine.optimizer.export()
    other = AdaptiveOptimizer(engine.s)
    other.load(data)
    assert other.export() == data
