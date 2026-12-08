"""Application state: wires registry, optimizer, health tracker, engine and persistence."""
from __future__ import annotations

import logging
from typing import Any

from app.chat.groq_client import GroqChatClient
from app.chat.intent import IntentDetector
from app.core.config import Settings
from app.core.schemas import FailureMode, ModelSpecIn
from app.models.registry import ModelRegistry, build_adapter, default_payloads, optional_provider_payloads
from app.optimizer.adaptive import AdaptiveOptimizer
from app.router.engine import RoutingEngine
from app.telemetry.health import HealthTracker
from app.telemetry.store import TelemetryStore

log = logging.getLogger("neuroroute")


class AppState:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = TelemetryStore(settings.database_url)
        self.registry = ModelRegistry()
        self.optimizer = AdaptiveOptimizer(settings)
        self.health = HealthTracker(settings)
        self.engine = RoutingEngine(self.registry, self.optimizer, self.health, settings)
        self.intent = IntentDetector()
        self.groq = GroqChatClient(settings)
        self._payloads: dict[str, dict[str, Any]] = {}
        self._load()

    # --- bootstrapping ------------------------------------------------------------------------
    def _load(self) -> None:
        persisted = {m["model_id"]: m for m in self.store.load_models()}
        for p in default_payloads() + optional_provider_payloads(self.settings):
            self._register(p, builtin=True, persisted=persisted.pop(p["model_id"], None))
        for mid, m in persisted.items():  # dynamically registered models survive restarts
            if m["builtin"]:
                continue
            try:
                self._register(m["payload"], builtin=False, persisted=m)
            except Exception:  # noqa: BLE001
                log.warning("could not restore model %s", mid)
        self.optimizer.load(self.store.get_kv("optimizer"))
        self.health.load(self.store.get_kv("health") or {})

    def _register(self, payload: dict[str, Any], builtin: bool, persisted: dict | None = None) -> None:
        adapter = build_adapter(payload, self.settings)
        enabled = persisted["enabled"] if persisted else True
        if persisted:
            adapter.failure_mode = FailureMode(persisted.get("failure_mode", "none"))
        self.registry.register(adapter, builtin=builtin, enabled=enabled)
        self._payloads[adapter.model_id] = payload
        self.persist_model(adapter.model_id)

    def register_model(self, spec: ModelSpecIn) -> None:
        payload = spec.model_dump()
        self._register(payload, builtin=False)

    # --- persistence --------------------------------------------------------------------------
    def persist_model(self, model_id: str) -> None:
        a = self.registry.get(model_id)
        if a is None:
            return
        self.store.save_model(model_id, self._payloads.get(model_id, {}), self.registry.is_builtin(model_id),
                              self.registry.is_enabled(model_id), a.failure_mode.value)

    def persist_learning(self) -> None:
        self.store.put_kv("optimizer", self.optimizer.export())
        self.store.put_kv("health", self.health.export())

    def reset(self) -> None:
        self.store.reset_telemetry()
        self.optimizer.reset()
        self.health.reset()
        for a in self.registry.all():
            a.failure_mode = FailureMode.NONE
            self.registry.set_enabled(a.model_id, True)
            self.persist_model(a.model_id)
