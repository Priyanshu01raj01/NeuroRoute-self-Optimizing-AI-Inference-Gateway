"""Optional real-provider adapters. They are only registered when configured via env vars.

* OpenAICompatibleAdapter: OpenAI, Ollama (/v1), vLLM, LM Studio, any OpenAI-compatible server.
* AnthropicAdapter: Anthropic Messages API.

Real providers do not report a ground-truth quality score, so the optimizer learns from their
success rate, latency and cost only (quality=None).
"""
from __future__ import annotations

import time

import httpx

from app.models.base import AdapterRequest, InvocationResult, ModelAdapter, ModelInvocationError, ModelSpec, ModelTimeoutError


class _HTTPAdapter(ModelAdapter):
    def __init__(self, spec: ModelSpec, base_url: str, remote_model: str, api_key: str | None):
        super().__init__(spec)
        self.base_url = base_url.rstrip("/")
        self.remote_model = remote_model
        self._api_key = api_key  # never serialized / exposed

    def describe(self):
        d = super().describe()
        d["remote_model"] = self.remote_model
        return d

    async def _post(self, url: str, headers: dict, payload: dict, timeout_ms: float) -> tuple[dict, float]:
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout_ms / 1000) as client:
                r = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as e:
            raise ModelTimeoutError(f"{self.model_id} timed out", latency_ms=(time.perf_counter() - start) * 1000) from e
        except httpx.HTTPError as e:
            raise ModelInvocationError(f"{self.model_id} connection error", latency_ms=(time.perf_counter() - start) * 1000) from e
        latency = (time.perf_counter() - start) * 1000
        if r.status_code >= 500 or r.status_code == 429:
            raise ModelInvocationError(f"{self.model_id} upstream {r.status_code}", latency_ms=latency)
        if r.status_code >= 400:
            raise ModelInvocationError(f"{self.model_id} rejected request ({r.status_code})", transient=False, latency_ms=latency)
        return r.json(), latency


class OpenAICompatibleAdapter(_HTTPAdapter):
    async def invoke(self, req: AdapterRequest) -> InvocationResult:
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        payload = {
            "model": self.remote_model,
            "messages": [{"role": "user", "content": req.prompt}],
            "max_tokens": max(64, req.analysis.expected_output_tokens * 2),
        }
        data, latency = await self._post(f"{self.base_url}/chat/completions", headers, payload, req.timeout_ms)
        text = data["choices"][0]["message"]["content"] or ""
        usage = data.get("usage") or {}
        tin = int(usage.get("prompt_tokens", req.analysis.context_size))
        tout = int(usage.get("completion_tokens", max(1, len(text) // 4)))
        return InvocationResult(text, latency, tin, tout, self.spec.estimate_cost(tin, tout))

    async def health_check(self) -> bool:
        return await super().health_check()


class AnthropicAdapter(_HTTPAdapter):
    async def invoke(self, req: AdapterRequest) -> InvocationResult:
        headers = {"x-api-key": self._api_key or "", "anthropic-version": "2023-06-01"}
        payload = {
            "model": self.remote_model,
            "max_tokens": max(64, req.analysis.expected_output_tokens * 2),
            "messages": [{"role": "user", "content": req.prompt}],
        }
        data, latency = await self._post(f"{self.base_url}/v1/messages", headers, payload, req.timeout_ms)
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        usage = data.get("usage") or {}
        tin = int(usage.get("input_tokens", req.analysis.context_size))
        tout = int(usage.get("output_tokens", max(1, len(text) // 4)))
        return InvocationResult(text, latency, tin, tout, self.spec.estimate_cost(tin, tout))
