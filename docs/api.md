# API reference

Base URL: `http://localhost:8000/api/v1`. OpenAPI and Swagger UI: `/docs`. Errors use `{"error": "<code>", "detail": ...}`. Status codes: 404, 409, 413 (body > 64 KB), 422 (validation), 429 (rate limit), and 500 (generic message plus a `ref` id; details only in server logs).

## POST /inference

```json
{ "prompt": "Explain TCP congestion control", "mode": "AUTO", "max_latency_ms": 1000, "max_cost": 2.0,
  "allow_exploration": true, "preferred_model": null }
```

`mode`: AUTO, BALANCED, LOW_LATENCY, LOW_COST or HIGH_QUALITY. Response (abridged):

```json
{
  "request_id": "req_3f2a…", "selected_model": "NeuroFast", "response": "…", "latency_ms": 153.5,
  "estimated_cost": 0.00004, "actual_cost": 0.000043, "baseline_cost": 0.0031, "cost_saved": 0.00306,
  "quality": 0.79, "success": true, "fallback_used": false,
  "routing_reason": {
    "task": "question_answering", "complexity": 0.1, "mode": "AUTO",
    "weights": {"quality": 0.3422, "reliability": 0.1027, "latency": 0.2481, "cost": 0.2558, "health": 0.0513},
    "analysis": { "task_type": "...", "complexity": 0.1, "reasoning_requirement": 0.21, "...": "..." },
    "candidates": [{ "model_id": "NeuroFast", "score": 0.83, "eligible": true, "factors": {"quality": 0.66, "...": 0},
                     "penalties": {"latency_budget": 0, "cost_budget": 0}, "uncertainty_bonus": 0.06,
                     "expected_quality": 0.79, "expected_latency_ms": 190, "expected_p95_ms": 256,
                     "estimated_cost": 0.00004, "learned_observations": 0 }],
    "selected": "NeuroFast", "initial_choice": "NeuroFast", "exploration": false,
    "reasons": ["Low complexity (0.10): cheaper/faster models are good enough", "Cheapest eligible model", "..."],
    "attempts": [{ "model_id": "NeuroFast", "attempt": 1, "success": true, "latency_ms": 153.5 }]
  }
}
```

If every candidate fails, the response has `success: false` and `selected_model: "none"`, and the attempt trail shows why.

## Chat (Playground chatbot)

- `POST /api/chat` (note: not under `/api/v1`) `{ "message": "Explain React hooks", "conversationHistory": [], "routingMode": "AUTO", "maxLatencyMs": null, "maxCost": null }`. `conversationHistory` items are `{ "role": "user" | "assistant", "content": "...", "mode": "NeuroCode" }`. Detects the intent, picks NeuroFast / NeuroBalanced / NeuroCode / NeuroReason, routes through the gateway and answers with Groq. Returns `mode`, `answer`, `detectedMode`, `intent` (confidence, per-mode scores, signals, `follow_up`), `model` (Groq model ID), `latencyMs` and `routing` (the same `InferenceResponse` as `/inference`). 503 when `GROQ_API_KEY` is not set.

## Models

- `GET /models` and `GET /models/{id}`: spec, `enabled`, `builtin`, `failure_mode`, `health` (circuit state, health score, availability, error and timeout rate, avg and p95 latency, recent failures), `telemetry` (requests, success rate, latency, quality, cost), and `learned` (reliability, latency ratio, per-task corrections).
- `POST /models/register` (201): `ModelSpecIn` with `model_id`, `provider` (simulated, openai, ollama, vllm or anthropic), `capabilities` {task: 0–1}, `reasoning_strength`, `context_window`, `cost_per_1k_input`, `cost_per_1k_output`, `base_latency_ms`, `latency_per_output_token_ms`, `timeout_ms`, optional `sim` (hidden true behaviour for simulated models: `quality_offsets`, `reasoning_offset`, `latency_multiplier`, `latency_jitter`, `failure_rate`) and `provider_config` (`base_url`, `model`). Returns 409 if the id is a built-in model.
- `DELETE /models/{id}`: runtime-registered models only.
- `POST /models/{id}/failure` `{"mode": "none" | "flaky" | "slow" | "outage"}`.
- `POST /models/{id}/enable`, `POST /models/{id}/disable`.

## Observability

- `GET /health`: gateway status plus per-model reachability and health snapshot.
- `GET /metrics?source=live|simulation`: totals, requests per minute (live traffic), avg/p50/p95/p99 latency, success, fallback and exploration rates, avg quality, total, baseline and saved cost, model and task distribution, per-model stats, recent latency series.
- `GET /routing/history?limit=50&source=…`: recent decisions. `GET /routing/{request_id}`: one decision with its full explanation (live requests).
- `GET /events`: recent fallbacks and failures, plus models that are degraded, failure-injected or have an open circuit.
- `GET /optimization`: algorithm description, observation and exploration counts, epsilon, per-model learned stats, the learned (model, task) table, quality/cost/latency timeline, routing shift, routing by task.

## Simulation

- `GET /simulation/workloads`: workload classes, default mix, preset sizes.
- `POST /simulation/run` `{ "num_requests": 500, "seed": 42, "mode": "AUTO", "strategy": "adaptive" | "static", "static_model": null, "workload_mix": null, "record": true, "failure_model": null, "failure_start": 0.4, "failure_end": 0.6 }`. Returns the summary, per-model stats, timeline (10 windows), routing shift, routing by task and health at the end. With `record: false` the run uses a copy of the optimizer and writes no telemetry.
- `POST /simulation/benchmark` `{ "num_requests": 500, "seed": 42, "static_model": "NeuroReason" }`. Returns `results` for `adaptive` and `static:<model>` for every model, plus a `comparison` of adaptive against the chosen static model (avg/p95 latency, total cost, success rate, quality, fallback rate).
- `GET /simulation/results?kind=simulation|benchmark`.
- Only one simulation or benchmark runs at a time (409 otherwise).

## Admin

- `POST /admin/reset`: clears telemetry, simulation results, optimizer and health state, and failure injections.
