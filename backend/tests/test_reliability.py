"""Health penalties, circuit breaker, retry and fallback."""
from app.core.schemas import FailureMode


async def test_unhealthy_model_is_penalised(engine, route):
    healthy = await route("Write a Python function that detects duplicate values in a list.")
    before = next(c for c in healthy.candidates if c.model_id == "NeuroCode")
    engine.health.record("NeuroCode", False, 100, error="boom")
    engine.health.record("NeuroCode", True, 100)
    engine.health.record("NeuroCode", False, 100, timeout=True, error="timeout")
    after_out = await route("Write a Python function that detects duplicate values in a list.")
    after = next(c for c in after_out.candidates if c.model_id == "NeuroCode")
    assert after.factors["health"] < before.factors["health"]
    assert after.score < before.score


async def test_primary_failure_falls_back_successfully(engine, route):
    engine.registry.get("NeuroCode").failure_mode = FailureMode.OUTAGE
    out = await route("Write a Python function that detects duplicate values in a list.")
    r = out.response
    assert r.success and r.fallback_used
    assert r.routing_reason.initial_choice == "NeuroCode"
    assert r.selected_model != "NeuroCode"
    assert r.routing_reason.attempts[0].model_id == "NeuroCode" and not r.routing_reason.attempts[0].success
    assert r.routing_reason.attempts[-1].success
    assert any("Fallback" in x for x in r.routing_reason.reasons)


async def test_circuit_breaker_opens_and_router_skips_model(engine, route, clock):
    engine.registry.get("NeuroCode").failure_mode = FailureMode.OUTAGE
    for _ in range(engine.s.breaker_failure_threshold):
        engine.health.record("NeuroCode", False, 50, error="down")
    assert engine.health.state("NeuroCode") == "open"
    out = await route("Write a Python function that detects duplicate values in a list.")
    code = next(c for c in out.candidates if c.model_id == "NeuroCode")
    assert not code.eligible and "circuit breaker" in code.excluded_reason
    assert out.response.success and not out.response.fallback_used  # skipped up front, not a failed attempt

    # cooldown → half-open → a success closes it again
    engine.registry.get("NeuroCode").failure_mode = FailureMode.NONE
    clock.t += engine.s.breaker_cooldown_s + 1
    assert engine.health.state("NeuroCode") == "half_open"
    engine.health.record("NeuroCode", True, 120)
    assert engine.health.state("NeuroCode") == "closed"


async def test_half_open_failure_reopens(engine, clock):
    for _ in range(engine.s.breaker_failure_threshold):
        engine.health.record("NeuroFast", False, 50)
    clock.t += engine.s.breaker_cooldown_s + 1
    assert engine.health.state("NeuroFast") == "half_open"
    engine.health.record("NeuroFast", False, 50)
    assert engine.health.state("NeuroFast") == "open"


async def test_retries_and_fallbacks_are_bounded(engine, route):
    for a in engine.registry.all():
        a.failure_mode = FailureMode.FLAKY
        a.failure_rate = 1.0  # every call fails transiently
    out = await route("Write a Python function that detects duplicate values in a list.")
    r = out.response
    assert not r.success and r.selected_model == "none"
    max_attempts = (1 + engine.s.max_fallbacks) * (1 + engine.s.max_retries)
    assert 1 <= len(r.routing_reason.attempts) <= max_attempts


async def test_timeout_triggers_fallback(engine, route):
    code = engine.registry.get("NeuroCode")
    code.failure_mode = FailureMode.SLOW
    code.spec.timeout_ms = 500  # slow mode x4 latency guarantees a timeout
    out = await route("Write a Python function that detects duplicate values in a list.")
    assert out.response.success and out.response.fallback_used
    first = out.response.routing_reason.attempts[0]
    assert first.model_id == "NeuroCode" and "timeout" in first.error
    assert sum(1 for a in out.response.routing_reason.attempts if a.model_id == "NeuroCode") == 1  # timeouts not retried
