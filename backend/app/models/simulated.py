"""Simulated model adapter: configurable latency, cost, quality and failure behaviour.

Each simulated model has *advertised* metadata (ModelSpec, what the router sees) and optional
hidden *true* behaviour (`sim`), which can differ from the advertisement. That gap is what the
adaptive optimizer has to discover from telemetry.
"""
from __future__ import annotations

import asyncio
import math
from typing import Any

from app.core.schemas import FailureMode
from app.models.base import (
    AdapterRequest,
    InvocationResult,
    ModelAdapter,
    ModelInvocationError,
    ModelSpec,
    ModelTimeoutError,
)
from app.models.quality import clip01, expected_quality

_TEMPLATES = {
    "coding": "Here is an implementation sketch:\n\n```python\ndef solution(data):\n    seen, dupes = set(), set()\n    for item in data:\n        (dupes if item in seen else seen).add(item)\n    return sorted(dupes)\n```\n\nComplexity: O(n) time, O(n) space.",
    "reasoning": "Step 1: restate the problem and constraints.\nStep 2: identify sub-problems and invariants.\nStep 3: evaluate candidate approaches and their trade-offs.\nStep 4: conclude with the approach that satisfies all constraints.",
    "summarization": "Summary: the text's key points are condensed into a short overview covering the main claim, supporting evidence and conclusion.",
    "translation": "Translation: the passage rendered in the target language, preserving tone and meaning.",
    "creative": "A short creative piece written in response to the prompt, with imagery, rhythm and a clear arc.",
    "data_analysis": "Analysis: describe the dataset, compute summary statistics, look for trends/outliers, and report findings with caveats.",
    "classification": "Label: the most likely category, with a confidence estimate and the deciding features.",
    "long_context": "Digest of the long document: section-by-section highlights followed by cross-cutting themes.",
    "question_answering": "Answer: a concise, direct explanation of the concept with one example.",
    "general": "Response: a helpful general-purpose answer to the request.",
}


class SimulatedModelAdapter(ModelAdapter):
    def __init__(self, spec: ModelSpec, sim: dict[str, Any] | None = None):
        super().__init__(spec)
        sim = sim or {}
        self.quality_offsets: dict[str, float] = dict(sim.get("quality_offsets", {}))
        self.reasoning_offset: float = float(sim.get("reasoning_offset", 0.0))
        self.latency_multiplier: float = float(sim.get("latency_multiplier", 1.0))
        self.latency_jitter: float = float(sim.get("latency_jitter", 0.18))
        self.failure_rate: float = float(sim.get("failure_rate", 0.01))
        self.quality_noise: float = float(sim.get("quality_noise", 0.05))
        self.sim_config = sim

    # --- ground truth -------------------------------------------------------------------------
    def true_quality(self, req: AdapterRequest) -> float:
        a = req.analysis
        cap = clip01(self.spec.capability(a.task_type) + self.quality_offsets.get(a.task_type, 0.0))
        coding = clip01(self.spec.capability("coding") + self.quality_offsets.get("coding", 0.0))
        reasoning = clip01(self.spec.reasoning_strength + self.reasoning_offset)
        q = expected_quality(cap, reasoning, coding, a)
        return clip01(q + req.rng.gauss(0, self.quality_noise))

    def sample_latency(self, req: AdapterRequest, output_tokens: int) -> float:
        base = self.spec.expected_latency_ms(output_tokens) + 0.02 * req.analysis.context_size
        lat = base * self.latency_multiplier * math.exp(req.rng.gauss(0, self.latency_jitter))
        if self.failure_mode == FailureMode.SLOW:
            lat *= 4.0
        return lat

    async def _sleep(self, ms: float, scale: float) -> None:
        if scale > 0:
            await asyncio.sleep(ms * scale / 1000)

    async def invoke(self, req: AdapterRequest) -> InvocationResult:
        rng = req.rng
        a = req.analysis
        output_tokens = max(8, int(a.expected_output_tokens * math.exp(rng.gauss(0, 0.2))))

        if a.context_size + output_tokens > self.spec.context_window:
            raise ModelInvocationError(f"{self.model_id} context length exceeded", transient=False, latency_ms=20)
        if self.failure_mode == FailureMode.OUTAGE:
            await self._sleep(40, req.time_scale)
            raise ModelInvocationError(f"{self.model_id} unavailable (simulated outage)", transient=False, latency_ms=40)
        error_p = self.failure_rate + (0.5 if self.failure_mode == FailureMode.FLAKY else 0.0)
        if rng.random() < error_p:
            lat = 60 + rng.random() * 200
            await self._sleep(lat, req.time_scale)
            raise ModelInvocationError(f"{self.model_id} returned a transient 5xx (simulated)", latency_ms=lat)

        latency = self.sample_latency(req, output_tokens)
        if latency > req.timeout_ms:
            await self._sleep(req.timeout_ms, req.time_scale)
            raise ModelTimeoutError(f"{self.model_id} exceeded timeout of {req.timeout_ms:.0f} ms", latency_ms=req.timeout_ms)
        await self._sleep(latency, req.time_scale)

        quality = self.true_quality(req)
        cost = self.spec.estimate_cost(a.context_size, output_tokens)
        body = _TEMPLATES.get(a.task_type, _TEMPLATES["general"])
        text = (
            f"[{self.model_id} · simulated response · task={a.task_type}]\n\n{body}\n\n"
            f"(Prompt received: \"{req.prompt[:160]}{'…' if len(req.prompt) > 160 else ''}\")"
        )
        return InvocationResult(
            text=text,
            latency_ms=latency,
            input_tokens=a.context_size,
            output_tokens=output_tokens,
            cost=cost,
            quality=quality,
        )
