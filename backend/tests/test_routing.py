"""Routing behaviour: demo scenarios, constraints, modes, and name-independence."""
from app.core.schemas import RoutingMode
from app.models.registry import build_adapter, default_payloads


async def test_simple_request_routes_to_fast_model(route):
    out = await route("What is HTTP?")
    assert out.response.selected_model == "NeuroFast"
    assert out.response.success


async def test_coding_request_routes_to_code_model(route):
    out = await route("Write a Python function that detects duplicate values in a list.")
    assert out.response.selected_model == "NeuroCode"


async def test_reasoning_request_routes_to_reasoning_model(route):
    out = await route("Analyze a complex algorithmic problem.")
    assert out.response.selected_model == "NeuroReason"


async def test_low_latency_budget_prefers_latency_efficient_model(route):
    out = await route("Prove that there are infinitely many primes, step by step", max_latency_ms=600)
    sel = out.response.selected_model
    cands = {c.model_id: c for c in out.candidates}
    assert sel == "NeuroFast"
    assert cands["NeuroReason"].penalties["latency_budget"] > 0
    assert cands[sel].penalties["latency_budget"] < cands["NeuroReason"].penalties["latency_budget"]


async def test_low_cost_mode_prefers_cost_efficient_model(route):
    out = await route("Explain how a hash map works in detail", mode=RoutingMode.LOW_COST)
    cands = [c for c in out.candidates if c.eligible]
    assert out.response.selected_model == min(cands, key=lambda c: c.estimated_cost).model_id


async def test_cost_budget_penalises_expensive_models(route):
    out = await route("Analyze a complex algorithmic problem.", max_cost=0.002)
    assert out.response.selected_model != "NeuroReason"
    reason = next(c for c in out.candidates if c.model_id == "NeuroReason")
    assert reason.penalties["cost_budget"] > 0


async def test_high_quality_mode_prefers_strongest_model(route):
    out = await route("Explain how a hash map works in detail", mode=RoutingMode.HIGH_QUALITY)
    assert out.response.selected_model == "NeuroReason"


async def test_explanation_is_complete(route):
    out = await route("Write a Python function that detects duplicate values in a list.")
    exp = out.response.routing_reason
    assert exp.task == "coding" and exp.selected == "NeuroCode"
    assert len(exp.candidates) == 4 and exp.reasons
    assert abs(sum(exp.weights.values()) - 1.0) < 1e-3
    assert exp.candidates[0].model_id == "NeuroCode"
    assert all(set(c.factors) == {"quality", "reliability", "latency", "cost", "health"} for c in exp.candidates)


async def test_router_is_not_hardcoded_to_model_names(settings, clock):
    """Rename every model: routing must follow the metadata, not the names."""
    from app.models.registry import ModelRegistry
    from app.optimizer.adaptive import AdaptiveOptimizer
    from app.router.engine import RoutingEngine
    from app.telemetry.health import HealthTracker
    from app.core.schemas import InferenceRequest

    reg = ModelRegistry()
    rename = {}
    for p in default_payloads():
        new = "m-" + p["model_id"][::-1].lower()
        rename[p["model_id"]] = new
        reg.register(build_adapter({**p, "model_id": new}, settings))
    s = settings.model_copy(update={"baseline_model": rename["NeuroReason"]})
    eng = RoutingEngine(reg, AdaptiveOptimizer(s), HealthTracker(s, clock=clock), s)
    out = await eng.route(InferenceRequest(prompt="Write a Python function that detects duplicate values in a list.",
                                           allow_exploration=False), time_scale=0)
    assert out.response.selected_model == rename["NeuroCode"]


async def test_dynamically_registered_model_is_considered(engine, route, settings):
    better = {**default_payloads()[3], "model_id": "SuperCoder", "cost_per_1k_output": 0.001, "cost_per_1k_input": 0.0003,
              "capabilities": {**default_payloads()[3]["capabilities"], "coding": 0.99}}
    engine.registry.register(build_adapter(better, settings))
    out = await route("Write a Python function that detects duplicate values in a list.")
    assert out.response.selected_model == "SuperCoder"


async def test_context_window_excludes_small_models(route):
    out = await route("word " * 14_000 + " extract the themes")
    fast = next(c for c in out.candidates if c.model_id == "NeuroFast")
    assert not fast.eligible and "context window" in fast.excluded_reason
    assert out.response.selected_model != "NeuroFast"
