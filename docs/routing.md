# Routing

## Request analysis

`HeuristicAnalyzer` (deterministic, no external calls) produces:

| Field | How it is estimated |
|---|---|
| `task_type` | Weighted keyword and structure patterns per task (code fences, `def`, "write a … function", "summarize", "translate into", …). ≥6,000 estimated tokens → `long_context`. Question phrasing only wins if nothing more specific matches. |
| `complexity` | Task base + log(length) + complexity markers ("complex", "prove", "thread-safe", "edge cases", …) − simplicity markers |
| `reasoning_requirement` | Task base + reasoning keywords + 0.3 × complexity |
| `coding_requirement` | 0.6 + 0.4 × complexity for coding tasks, else a small value from code signals |
| `quality_requirement` | 0.45 + 0.5 × complexity, raised for coding/reasoning/data tasks, "accurate"/"production", and HIGH_QUALITY mode |
| `latency_sensitivity` | "quick"/"real-time" markers, low complexity, a latency budget, LOW_LATENCY mode |
| `cost_sensitivity` | "cheap"/"bulk" markers, low complexity, a cost budget, LOW_COST mode |
| `context_size`, `expected_output_tokens` | ~4 characters per token; output by task type scaled by complexity |

Replace it by implementing `analyze(request) -> RequestAnalysis` and passing it to `RoutingEngine(analyzer=...)`.

## Weights

| Mode | quality | reliability | latency | cost | health |
|---|---|---|---|---|---|
| BALANCED | 0.42 | 0.13 | 0.20 | 0.20 | 0.05 |
| LOW_LATENCY | 0.22 | 0.13 | 0.50 | 0.10 | 0.05 |
| LOW_COST | 0.22 | 0.13 | 0.10 | 0.50 | 0.05 |
| HIGH_QUALITY | 0.68 | 0.14 | 0.05 | 0.05 | 0.08 |
| AUTO | `0.2+0.8·q²` | 0.12 | `0.05+0.3·latency_sens` | `0.05+0.3·cost_sens` | 0.06, normalized to sum 1 |

## Factors

- **Expected quality**: `cap · (1 − 0.35·complexity·(1−reasoning)) − 0.5·max(0, reasoning_req − reasoning) − 0.4·max(0, coding_req − coding_cap)`, plus the optimizer's learned correction for (model, task).
- **Quality factor**: if `q ≥ required`, `required + 0.6·(q − required)` (1.0 in HIGH_QUALITY); else `q − (required − q)`.
- **Reliability**: Beta-posterior success probability.
- **Latency**: `1 / (1 + expected_latency / 1000 ms)`, with expected latency = advertised × learned ratio.
- **Cost**: `1 / (1 + estimated_cost / $0.005)`.
- **Health**: health tracker score (0 when the circuit is open).
- **Budget penalties**: `0.10 + 0.35 · min(2, overshoot/budget)` when expected p95 > `max_latency_ms` or estimated cost > `max_cost`.
- **Uncertainty bonus**: `0.06 · 8 / (8 + n)` when exploration is allowed.

All constants live in `ScoringConfig` and `Settings`.

## Eligibility

A model is excluded (not just penalized) when it is disabled by the operator, its circuit breaker is open, or `context_size + expected_output_tokens` exceeds its context window.

## Demo scenarios (verified by tests)

| Prompt | Analysis | Selected |
|---|---|---|
| What is HTTP? | question answering, complexity 0.07 | NeuroFast |
| Write a Python function that detects duplicate values in a list. | coding, coding requirement 0.73 | NeuroCode |
| Analyze a complex algorithmic problem. | reasoning, reasoning requirement 0.98 | NeuroReason |
| Same coding prompt with NeuroCode in outage | NeuroCode fails, then fallback | NeuroBalanced (success) |
| Reasoning prompt with `max_latency_ms: 600` | NeuroReason heavily penalized | NeuroFast |
| Hash-map explanation in LOW_COST mode | | cheapest eligible model |
