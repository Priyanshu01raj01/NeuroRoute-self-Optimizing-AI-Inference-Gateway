"""Provider-independent model adapter interface."""
from __future__ import annotations

import abc
import random
from dataclasses import dataclass, field
from typing import Any

from app.core.schemas import FailureMode, RequestAnalysis


@dataclass
class ModelSpec:
    """Advertised metadata the router uses for its priors. Nothing here is model-name specific."""

    model_id: str
    provider: str
    capabilities: dict[str, float]
    reasoning_strength: float
    context_window: int
    cost_per_1k_input: float
    cost_per_1k_output: float
    base_latency_ms: float
    latency_per_output_token_ms: float
    timeout_ms: int | None = None
    description: str = ""

    def capability(self, task_type: str) -> float:
        if task_type in self.capabilities:
            return self.capabilities[task_type]
        # Unknown task: assume generalist ability slightly below the model's mean.
        if self.capabilities:
            return 0.85 * (sum(self.capabilities.values()) / len(self.capabilities))
        return 0.5

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return input_tokens / 1000 * self.cost_per_1k_input + output_tokens / 1000 * self.cost_per_1k_output

    def expected_latency_ms(self, output_tokens: int) -> float:
        return self.base_latency_ms + self.latency_per_output_token_ms * output_tokens

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "provider": self.provider,
            "description": self.description,
            "capabilities": dict(self.capabilities),
            "reasoning_strength": self.reasoning_strength,
            "context_window": self.context_window,
            "cost_per_1k_input": self.cost_per_1k_input,
            "cost_per_1k_output": self.cost_per_1k_output,
            "base_latency_ms": self.base_latency_ms,
            "latency_per_output_token_ms": self.latency_per_output_token_ms,
            "timeout_ms": self.timeout_ms,
        }


@dataclass
class AdapterRequest:
    request_id: str
    prompt: str
    analysis: RequestAnalysis
    timeout_ms: float
    time_scale: float = 1.0  # simulated adapters sleep latency * time_scale (0 = virtual time)
    rng: random.Random = field(default_factory=random.Random)


@dataclass
class InvocationResult:
    text: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    cost: float
    quality: float | None = None  # simulated adapters report a ground-truth quality score
    metadata: dict[str, Any] = field(default_factory=dict)


class ModelInvocationError(Exception):
    """A model call failed. `transient` errors are eligible for a retry on the same model."""

    def __init__(self, message: str, transient: bool = True, latency_ms: float = 0.0):
        super().__init__(message)
        self.transient = transient
        self.latency_ms = latency_ms


class ModelTimeoutError(ModelInvocationError):
    def __init__(self, message: str = "model timed out", latency_ms: float = 0.0):
        super().__init__(message, transient=True, latency_ms=latency_ms)


class ModelAdapter(abc.ABC):
    """Every provider (simulated, OpenAI-compatible, Anthropic, ...) implements this."""

    def __init__(self, spec: ModelSpec):
        self.spec = spec
        self.failure_mode: FailureMode = FailureMode.NONE

    @property
    def model_id(self) -> str:
        return self.spec.model_id

    @property
    def provider(self) -> str:
        return self.spec.provider

    @abc.abstractmethod
    async def invoke(self, request: AdapterRequest) -> InvocationResult: ...

    async def health_check(self) -> bool:
        return self.failure_mode != FailureMode.OUTAGE

    def describe(self) -> dict[str, Any]:
        return {**self.spec.to_dict(), "failure_mode": self.failure_mode.value}
