"""Shared domain + API schemas."""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

TASK_TYPES = [
    "general",
    "question_answering",
    "reasoning",
    "coding",
    "summarization",
    "translation",
    "creative",
    "data_analysis",
    "classification",
    "long_context",
]


class RoutingMode(str, Enum):
    AUTO = "AUTO"
    BALANCED = "BALANCED"
    LOW_LATENCY = "LOW_LATENCY"
    LOW_COST = "LOW_COST"
    HIGH_QUALITY = "HIGH_QUALITY"


class FailureMode(str, Enum):
    NONE = "none"  # healthy
    OUTAGE = "outage"  # every call errors
    FLAKY = "flaky"  # ~50% of calls error
    SLOW = "slow"  # latency x4, frequent timeouts


class RequestAnalysis(BaseModel):
    task_type: str
    complexity: float
    reasoning_requirement: float
    coding_requirement: float
    context_size: int  # estimated input tokens
    expected_output_tokens: int
    quality_requirement: float
    cost_sensitivity: float
    latency_sensitivity: float
    signals: list[str] = Field(default_factory=list)  # human-readable evidence
    analyzer: str = "heuristic-v1"


class InferenceRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    mode: RoutingMode = RoutingMode.AUTO
    max_latency_ms: float | None = Field(default=None, gt=0, le=120_000)
    max_cost: float | None = Field(default=None, gt=0, le=1_000)
    allow_exploration: bool = True
    preferred_model: str | None = Field(default=None, max_length=100)

    @field_validator("prompt")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("prompt must not be blank")
        return v


class CandidateScore(BaseModel):
    model_id: str
    score: float
    eligible: bool
    excluded_reason: str | None = None
    factors: dict[str, float] = Field(default_factory=dict)
    penalties: dict[str, float] = Field(default_factory=dict)
    uncertainty_bonus: float = 0.0  # UCB-style optimism for rarely-tried (model, task) pairs
    expected_quality: float = 0.0
    expected_latency_ms: float = 0.0
    expected_p95_ms: float = 0.0
    estimated_cost: float = 0.0
    learned_observations: int = 0


class Attempt(BaseModel):
    model_id: str
    attempt: int
    success: bool
    error: str | None = None
    latency_ms: float = 0.0


class RoutingExplanation(BaseModel):
    task: str
    complexity: float
    mode: str
    weights: dict[str, float]
    analysis: RequestAnalysis
    candidates: list[CandidateScore]
    selected: str
    initial_choice: str
    exploration: bool
    reasons: list[str]
    attempts: list[Attempt]


class InferenceResponse(BaseModel):
    request_id: str
    selected_model: str
    response: str
    latency_ms: float
    estimated_cost: float
    actual_cost: float
    baseline_cost: float
    cost_saved: float
    quality: float | None
    success: bool
    fallback_used: bool
    routing_reason: RoutingExplanation


class ModelSpecIn(BaseModel):
    """Payload for dynamic model registration."""

    model_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$")
    provider: str = Field(default="simulated", max_length=40)
    description: str = Field(default="", max_length=300)
    capabilities: dict[str, float] = Field(default_factory=dict)
    reasoning_strength: float = Field(default=0.6, ge=0, le=1)
    context_window: int = Field(default=32_000, ge=256, le=10_000_000)
    cost_per_1k_input: float = Field(default=0.002, ge=0, le=100)
    cost_per_1k_output: float = Field(default=0.004, ge=0, le=100)
    base_latency_ms: float = Field(default=400, ge=1, le=60_000)
    latency_per_output_token_ms: float = Field(default=2.0, ge=0, le=1_000)
    timeout_ms: int | None = Field(default=None, ge=50, le=120_000)
    # Simulation-only "ground truth" knobs. If omitted, the model behaves as advertised.
    sim: dict[str, Any] | None = None
    # Real-provider config (e.g. base_url, remote model name). Secrets come from env only.
    provider_config: dict[str, str] = Field(default_factory=dict)

    @field_validator("capabilities")
    @classmethod
    def _caps(cls, v: dict[str, float]) -> dict[str, float]:
        for k, val in v.items():
            if k not in TASK_TYPES:
                raise ValueError(f"unknown task type '{k}'")
            if not 0 <= val <= 1:
                raise ValueError("capability scores must be in [0, 1]")
        return v


class FailureModeIn(BaseModel):
    mode: FailureMode


class SimulationRequest(BaseModel):
    num_requests: int = Field(default=500, ge=1, le=5_000)
    seed: int | None = None
    mode: RoutingMode = RoutingMode.AUTO
    strategy: str = Field(default="adaptive", pattern="^(adaptive|static)$")
    static_model: str | None = None
    workload_mix: dict[str, float] | None = None
    record: bool = True  # write telemetry + update the live optimizer
    failure_model: str | None = None  # optional outage injection
    failure_start: float = Field(default=0.4, ge=0, le=1)
    failure_end: float = Field(default=0.6, ge=0, le=1)


class BenchmarkRequest(BaseModel):
    num_requests: int = Field(default=500, ge=10, le=5_000)
    seed: int | None = None
    static_model: str = "NeuroBalanced"
    workload_mix: dict[str, float] | None = None


# --- Playground chatbot (/api/chat) -------------------------------------------------------------
# Application-level modes. Each one is a built-in NeuroRoute model ID, so the existing Playground
# (selected model, analysis, candidate scores) reflects the mode. They are NOT Groq model names.
CHAT_MODES = ["NeuroFast", "NeuroBalanced", "NeuroCode", "NeuroReason"]


class ChatTurn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=40_000)
    mode: str | None = Field(default=None, max_length=64)  # mode that answered an assistant turn


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    conversationHistory: list[ChatTurn] = Field(default_factory=list, max_length=200)
    # Optional: the Playground's existing routing controls still apply to candidate scoring.
    routingMode: RoutingMode = RoutingMode.AUTO
    maxLatencyMs: float | None = Field(default=None, gt=0, le=120_000)
    maxCost: float | None = Field(default=None, gt=0, le=1_000)

    @field_validator("message")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("message must not be blank")
        return v


class IntentDecision(BaseModel):
    mode: str
    intent: str  # human-readable intent label, e.g. "programming"
    confidence: float
    scores: dict[str, float]
    signals: list[str]
    follow_up: bool = False  # inherited the previous turn's mode


class ChatResponse(BaseModel):
    mode: str  # mode that served the answer (differs from detectedMode only on fallback)
    answer: str
    detectedMode: str
    intent: IntentDecision
    model: str  # Groq model ID used for this mode
    latencyMs: float
    routing: InferenceResponse
