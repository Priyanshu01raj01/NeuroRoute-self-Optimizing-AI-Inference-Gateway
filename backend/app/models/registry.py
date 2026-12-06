"""Dynamic model registry. The router only ever iterates over what is registered here."""
from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.core.schemas import ModelSpecIn
from app.models.base import ModelAdapter, ModelSpec
from app.models.catalog import DEFAULT_MODELS
from app.models.providers import AnthropicAdapter, OpenAICompatibleAdapter
from app.models.simulated import SimulatedModelAdapter


class ModelRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, ModelAdapter] = {}
        self._enabled: dict[str, bool] = {}
        self._builtin: set[str] = set()

    def register(self, adapter: ModelAdapter, builtin: bool = False, enabled: bool = True) -> None:
        self._adapters[adapter.model_id] = adapter
        self._enabled[adapter.model_id] = enabled
        if builtin:
            self._builtin.add(adapter.model_id)

    def unregister(self, model_id: str) -> None:
        self._adapters.pop(model_id, None)
        self._enabled.pop(model_id, None)
        self._builtin.discard(model_id)

    def get(self, model_id: str) -> ModelAdapter | None:
        return self._adapters.get(model_id)

    def all(self) -> list[ModelAdapter]:
        return list(self._adapters.values())

    def ids(self) -> list[str]:
        return list(self._adapters)

    def is_enabled(self, model_id: str) -> bool:
        return self._enabled.get(model_id, False)

    def set_enabled(self, model_id: str, enabled: bool) -> None:
        if model_id in self._adapters:
            self._enabled[model_id] = enabled

    def is_builtin(self, model_id: str) -> bool:
        return model_id in self._builtin

    def __contains__(self, model_id: str) -> bool:
        return model_id in self._adapters

    def __len__(self) -> int:
        return len(self._adapters)


def spec_from_payload(p: ModelSpecIn | dict[str, Any]) -> tuple[ModelSpec, dict[str, Any] | None, dict[str, str]]:
    if isinstance(p, dict):
        p = ModelSpecIn(**p)
    spec = ModelSpec(
        model_id=p.model_id,
        provider=p.provider,
        capabilities=dict(p.capabilities),
        reasoning_strength=p.reasoning_strength,
        context_window=p.context_window,
        cost_per_1k_input=p.cost_per_1k_input,
        cost_per_1k_output=p.cost_per_1k_output,
        base_latency_ms=p.base_latency_ms,
        latency_per_output_token_ms=p.latency_per_output_token_ms,
        timeout_ms=p.timeout_ms,
        description=p.description,
    )
    return spec, p.sim, dict(p.provider_config)


def build_adapter(payload: ModelSpecIn | dict[str, Any], settings: Settings) -> ModelAdapter:
    spec, sim, cfg = spec_from_payload(payload)
    provider = spec.provider.lower()
    if provider == "simulated":
        return SimulatedModelAdapter(spec, sim)
    if provider in ("openai", "openai_compatible", "vllm"):
        return OpenAICompatibleAdapter(
            spec, cfg.get("base_url", settings.openai_base_url), cfg.get("model", settings.openai_model), settings.openai_api_key
        )
    if provider == "ollama":
        base = cfg.get("base_url") or settings.ollama_base_url or "http://localhost:11434/v1"
        return OpenAICompatibleAdapter(spec, base, cfg.get("model", settings.ollama_model), None)
    if provider == "anthropic":
        return AnthropicAdapter(
            spec, cfg.get("base_url", "https://api.anthropic.com"), cfg.get("model", settings.anthropic_model), settings.anthropic_api_key
        )
    raise ValueError(f"unsupported provider '{spec.provider}'")


def optional_provider_payloads(settings: Settings) -> list[dict[str, Any]]:
    """Real providers that are configured through the environment (none by default)."""
    out: list[dict[str, Any]] = []
    generalist = {t: 0.85 for t in ["general", "question_answering", "summarization", "translation", "creative", "classification"]}
    if settings.openai_api_key:
        out.append({"model_id": f"openai-{settings.openai_model}", "provider": "openai", "capabilities": generalist,
                    "reasoning_strength": 0.75, "cost_per_1k_input": 0.00015, "cost_per_1k_output": 0.0006,
                    "base_latency_ms": 600, "latency_per_output_token_ms": 8, "timeout_ms": 30_000})
    if settings.anthropic_api_key:
        out.append({"model_id": f"anthropic-{settings.anthropic_model}", "provider": "anthropic", "capabilities": generalist,
                    "reasoning_strength": 0.8, "cost_per_1k_input": 0.001, "cost_per_1k_output": 0.005,
                    "base_latency_ms": 600, "latency_per_output_token_ms": 8, "timeout_ms": 30_000})
    if settings.ollama_base_url:
        out.append({"model_id": f"ollama-{settings.ollama_model}", "provider": "ollama", "capabilities": generalist,
                    "reasoning_strength": 0.55, "cost_per_1k_input": 0.0, "cost_per_1k_output": 0.0,
                    "base_latency_ms": 800, "latency_per_output_token_ms": 20, "timeout_ms": 60_000})
    return out


def default_payloads() -> list[dict[str, Any]]:
    return [dict(m) for m in DEFAULT_MODELS]
