import random

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.schemas import InferenceRequest
from app.main import create_app
from app.models.registry import ModelRegistry, build_adapter, default_payloads
from app.optimizer.adaptive import AdaptiveOptimizer
from app.router.engine import RoutingEngine
from app.telemetry.health import HealthTracker


@pytest.fixture
def settings():
    return Settings(database_url="sqlite://", live_time_scale=0.0, rate_limit_per_minute=10_000, _env_file=None)


@pytest.fixture
def registry(settings):
    reg = ModelRegistry()
    for p in default_payloads():
        reg.register(build_adapter(p, settings), builtin=True)
    return reg


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(registry, settings, clock):
    return RoutingEngine(registry, AdaptiveOptimizer(settings), HealthTracker(settings, clock=clock), settings)


@pytest.fixture
def route(engine):
    """Deterministic routing helper (no exploration, virtual time)."""

    async def _route(prompt: str, **kw):
        kw.setdefault("allow_exploration", False)
        return await engine.route(InferenceRequest(prompt=prompt, **kw), time_scale=0.0, rng=random.Random(0))

    return _route


@pytest.fixture
def client(settings):
    app = create_app(settings)
    with TestClient(app) as c:
        yield c
