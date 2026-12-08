# NeuroRoute

**A self-optimizing AI inference gateway.** Instead of sending every request to one model, NeuroRoute analyzes each request, scores every registered model against it, picks the best one, runs it with timeouts, retries, fallback and a circuit breaker, records telemetry, and learns from the results so later routing gets better.

```
User request → Request analysis → Routing profile → Candidate evaluation → Scoring
→ Best model → Inference (timeout / retry / fallback) → Telemetry → Performance feedback → Adaptive optimization
```

Everything runs with **no API keys**. Four simulated models (NeuroFast, NeuroBalanced, NeuroReason, NeuroCode) are the default. Real providers (OpenAI-compatible, Anthropic, Ollama, vLLM) can be switched on through environment variables.

---

## Contents

- [What is real and what is simulated](#what-is-real-and-what-is-simulated)
- [Architecture](#architecture)
- [Routing algorithm](#routing-algorithm)
- [Optimization algorithm](#optimization-algorithm)
- [Reliability](#reliability)
- [Model adapter architecture](#model-adapter-architecture)
- [API](#api)
- [Dashboard](#dashboard)
- [Simulation and benchmarking](#simulation-and-benchmarking)
- [Installation and running locally](#installation-and-running-locally)
- [Docker](#docker)
- [Testing](#testing)
- [Adding a model](#adding-a-model)
- [Adding a provider](#adding-a-provider)
- [Configuration](#configuration)
- [Known limitations](#known-limitations)
- [Future improvements](#future-improvements)

More detail: [docs/architecture.md](docs/architecture.md), [docs/routing.md](docs/routing.md), [docs/optimization.md](docs/optimization.md), [docs/api.md](docs/api.md).

---

## What is real and what is simulated

| Real (actual code paths, no shortcuts) | Simulated |
|---|---|
| Request analysis, candidate scoring, mode weights, budgets | The four default models' responses (templated text) |
| Model registry with dynamic registration and persistence | Their latency, failures and a ground-truth "quality" score, drawn from per-model distributions |
| Timeouts, retries, fallback, circuit breaker, health scores | |
| Telemetry, SQLite persistence, every dashboard metric | |
| Adaptive optimizer and its effect on routing | |
| Workload generator, static vs adaptive benchmark | |

Each simulated model has **advertised** metadata (what the router sees) and hidden **true** behaviour that differs on purpose. For example, NeuroFast is advertised as passable at creative writing but is actually weak at it, and NeuroBalanced is better at long-context work but about 30% slower than advertised. The optimizer has to discover these gaps from telemetry. Nothing on the dashboard is hard-coded: every number comes from the telemetry store or from a benchmark that was just run.

## Architecture

```
neuro-route/
├── backend/
│   ├── app/
│   │   ├── api/          REST endpoints (FastAPI)
│   │   ├── core/         config, schemas, security middleware, app state wiring
│   │   ├── models/       ModelAdapter interface, simulated + real providers, registry, catalog
│   │   ├── router/       request analyzer, scoring, routing engine
│   │   ├── optimizer/    adaptive optimizer (learning from outcomes)
│   │   ├── telemetry/    health tracker + circuit breaker, metrics, SQLAlchemy store
│   │   ├── simulator/    workload generator, simulation + benchmark runner
│   │   └── main.py
│   └── tests/            pytest suite (49 tests)
├── frontend/             React + TypeScript + Vite + Tailwind + Recharts dashboard
├── docs/
├── docker-compose.yml
└── .env.example
```

One process, one SQLite file. The frontend polls the API every 3 to 4 seconds. See [docs/architecture.md](docs/architecture.md) for the request lifecycle.

## Routing algorithm

1. **Analyze** the prompt (`HeuristicAnalyzer`, deterministic keyword and structure heuristics): task type (10 types), complexity, reasoning requirement, coding requirement, context size, expected output tokens, quality requirement, latency sensitivity, cost sensitivity. The analyzer sits behind a `RequestAnalyzer` protocol so an LLM classifier can replace it.
2. **Weights** come from the mode. `BALANCED`, `LOW_LATENCY`, `LOW_COST` and `HIGH_QUALITY` use fixed profiles. `AUTO` derives weights from the analysis (quality weight grows with the quality requirement, latency and cost weights with their sensitivities).
3. **Score** every model:

```
score = w_quality·Q + w_reliability·R + w_latency·L + w_cost·C + w_health·H
        − latency_budget_penalty − cost_budget_penalty + uncertainty_bonus
```

- `Q` = expected quality (advertised capability, reasoning and coding gaps, plus the optimizer's learned correction), scored against the request's quality requirement. Shortfalls are penalized hard; quality above the requirement counts at 60%, so **when two models are both good enough, the cheaper and faster one wins**. `HIGH_QUALITY` turns that discount off.
- `R` = learned success probability. `L = 1/(1+latency/1000ms)` using learned latency. `C = 1/(1+cost/$0.005)`. `H` = live health score.
- Budget penalties apply when expected p95 latency exceeds `max_latency_ms` or estimated cost exceeds `max_cost`.
- Disabled models, models with an open circuit breaker, and models whose context window is too small are excluded.
4. **Select** the top score, unless epsilon-greedy exploration picks a safe alternative (eligible, within 0.25 of the best, no budget violation).
5. Every response includes the **full explanation**: analysis, weights, every candidate's factors, penalties and score, the reasons, and the attempt trail.

The router never refers to model names. Rename every model and routing is unchanged (there is a test for this).

## Optimization algorithm

An inspectable, contextual-bandit-inspired heuristic, not a reinforcement-learning system:

- **Quality**: for each (model, task type) the optimizer keeps a running mean (then an EWMA) of `observed_quality − expected_quality`. The router adds `n/(n+8) × residual` to its prior, so a few observations barely move it and many dominate.
- **Reliability**: decayed success and failure counts on a Beta(0.97) prior.
- **Latency**: EWMA and a recent window of observed/advertised latency ratios, giving an expected latency and a p95 estimate per model.
- **Exploration**: epsilon-greedy with epsilon decaying from 20% to 3% as observations accumulate (live traffic uses a fixed 3%), plus a small optimism bonus (`0.06 × 8/(8+n)`) for rarely tried (model, task) pairs.

Optimizer and health state persist to SQLite after every request and survive restarts.

## Reliability

- **Timeout** per model (spec `timeout_ms` or the default of 4 s). Timeouts are not retried.
- **Retry**: at most one retry on the same model, for transient errors only.
- **Fallback**: up to two more candidates, in score order. Bounded: at most 6 attempts per request, never infinite.
- **Circuit breaker**: opens after 3 consecutive failures or ≥50% errors over the recent window, stays open for 15 s, then half-opens for one trial request.
- **Health score**: smoothed recent error and timeout rates over a 120 s window feed straight into routing scores.

## Model adapter architecture

```python
class ModelAdapter(abc.ABC):
    spec: ModelSpec            # model_id, provider, capabilities, reasoning_strength, context_window,
                               # cost_per_1k_input/output, base_latency_ms, latency_per_output_token_ms, timeout_ms
    async def invoke(self, request: AdapterRequest) -> InvocationResult: ...
    async def health_check(self) -> bool: ...
```

Implementations: `SimulatedModelAdapter`, `OpenAICompatibleAdapter` (OpenAI, Ollama, vLLM, any `/chat/completions` server), and `AnthropicAdapter`. Adapters raise `ModelInvocationError` (with a `transient` flag) or `ModelTimeoutError`. The engine handles the rest.

## API

Base path `/api/v1`. Interactive docs at `http://localhost:8000/docs`. Full reference: [docs/api.md](docs/api.md).

| Method | Path | Purpose |
|---|---|---|
| POST | `/inference` | Route and run a request |
| GET | `/models`, `/models/{id}` | Registry, health, telemetry and learned state |
| POST | `/models/register` | Register a model at runtime |
| DELETE | `/models/{id}` | Remove a runtime-registered model |
| POST | `/models/{id}/failure` | Failure simulation: `none`, `flaky`, `slow`, `outage` |
| POST | `/models/{id}/enable`, `/disable` | Operator enable or disable |
| GET | `/health` | Gateway and per-model health |
| GET | `/metrics?source=live\|simulation` | Aggregated telemetry |
| GET | `/routing/history`, `/routing/{request_id}` | Routing decisions and full explanations |
| GET | `/events` | Fallbacks, failures, degraded models |
| GET | `/optimization` | Learned state, timeline, routing shift |
| POST | `/simulation/run` | Run a synthetic workload |
| POST | `/simulation/benchmark` | Static vs adaptive benchmark |
| GET | `/simulation/results` | Stored simulation and benchmark results |
| POST | `/admin/reset` | Clear telemetry and learned state (demo helper) |

```bash
curl -s -X POST localhost:8000/api/v1/inference -H 'content-type: application/json' \
  -d '{"prompt":"Explain TCP congestion control","mode":"AUTO","max_latency_ms":1000,"max_cost":2.0}'
```

## Playground chatbot (Groq)

Type a question in the Playground prompt and press Enter (Shift+Enter adds a new line). The backend:

1. detects the prompt's intent (`backend/app/chat/intent.py`) and picks a mode: **NeuroFast** (simple questions), **NeuroBalanced** (detailed explanations, concepts, comparisons), **NeuroCode** (programming, debugging, code optimization) or **NeuroReason** (math, logic, multi-step problems). Short follow-ups such as "why?" keep the previous mode;
2. routes the request through the normal gateway with that mode as the preferred model, so health checks, fallback, telemetry and the Playground's analysis and candidate cards all still apply;
3. sends the conversation (last 20 turns) to Groq with the model configured for the mode, and returns `{ "mode", "answer", ... }`.

The modes are NeuroRoute modes, not Groq model names. Each one maps to a configurable Groq model (`NEUROROUTE_GROQ_MODEL_FAST`, `_BALANCED`, `_CODE`, `_REASON`).

**Add your key**: copy `.env.example` to `backend/.env` (or `.env` in the repo root for Docker), set `GROQ_API_KEY=gsk_...`, then restart the backend. Without a key the Playground shows a clear "Groq API key is not configured" error and everything else keeps working.

`POST /api/chat` `{ "message": "Explain React hooks", "conversationHistory": [{ "role": "user" | "assistant", "content": "...", "mode": "NeuroCode" }] }` returns `{ "mode": "NeuroCode", "answer": "...", "detectedMode", "intent", "model", "latencyMs", "routing" }`. Errors: 422 invalid request, 503 missing key or no mode available, 429 Groq rate limit, 502/504 Groq failures.

## Dashboard

A dark, responsive React dashboard (`http://localhost:5173` in dev, `:8080` in Docker):

- **Overview**: total requests, requests per minute, average and p95 latency, success, fallback rate, total cost, estimated cost saved, routing distribution, latency scatter, reliability events, and recent decisions (click one to see its explanation).
- **Playground**: send prompts (demo presets included), pick a mode and budgets, and see the analysis, candidate score breakdown, reasons and attempt trail. One-click outage toggles for the failure demo.
- **Model health**: status, requests, latency, p95, success, quality, cost, health score, circuit state, failure-mode controls, learned per-task corrections, and runtime registration.
- **Optimization**: quality, cost and latency over time, model share over time, routing shift per task, and the learned-knowledge table.
- **Simulation**: run 100, 500 or 1000 requests, with an optional outage injection.
- **A/B benchmark**: NeuroRoute against static routing to each model on the same workload.

## Simulation and benchmarking

The workload generator produces nine classes: simple, coding, reasoning, creative, summarization, long_context, low_latency, low_cost and high_quality. Every simulated request goes through the real analyzer, router, adapter, telemetry and optimizer. Simulations run in virtual time (adapters do not sleep), so 1000 requests take about 2 seconds.

The benchmark runs one seeded workload through NeuroRoute (starting cold, with isolated state) and through static routing to each model. Example result, 500 requests, seed 42 (reproducible with `{"num_requests":500,"seed":42}`):

| Strategy | Avg quality | Total cost | Avg latency | P95 latency |
|---|---|---|---|---|
| **NeuroRoute adaptive** | **0.840** | **$4.67** | **1.05 s** | 3.43 s |
| Static NeuroReason | 0.871 | $10.11 | 1.87 s | 3.66 s |
| Static NeuroBalanced | 0.764 | $1.42 | 0.97 s | 1.87 s |
| Static NeuroCode | 0.722 | $1.84 | 0.65 s | 1.20 s |
| Static NeuroFast | 0.493 | $0.14 | 0.29 s | 0.59 s |

NeuroRoute gets 96% of the premium model's quality for 46% of its cost and 56% of its latency, and 10% more quality than the best mid-tier static choice. During the same run it learned to move creative work from NeuroFast to NeuroBalanced (quality 0.61 → 0.75) and long-context work from NeuroReason to NeuroBalanced (cost per request $0.10 → $0.027). These numbers come from the simulated model behaviour described above, not from real LLMs.

## Installation and running locally

Requirements: Python 3.11+ and Node 20+.

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev            # http://localhost:5173, proxies /api to :8000
```

Optional: `cp .env.example .env` to change settings.

## Docker

```bash
docker compose up --build
# Dashboard: http://localhost:8080    API: http://localhost:8000/docs
```

The backend stores SQLite in the `neuroroute-data` volume. nginx serves the built dashboard and proxies `/api` to the backend.

## Testing

```bash
cd backend && pytest -q          # 49 tests: analyzer, routing, constraints, health, fallback,
                                 # circuit breaker, optimization, simulation, benchmark, API, security, persistence
cd frontend && npm test          # vitest unit tests
cd frontend && npm run build     # strict TypeScript check + production build
```

## Adding a model

At runtime, with no restart (it is persisted):

```bash
curl -X POST localhost:8000/api/v1/models/register -H 'content-type: application/json' -d '{
  "model_id": "EdgeTiny", "provider": "simulated",
  "capabilities": {"classification": 0.9, "general": 0.6},
  "reasoning_strength": 0.3, "context_window": 8000,
  "cost_per_1k_input": 0.00005, "cost_per_1k_output": 0.0001,
  "base_latency_ms": 40, "latency_per_output_token_ms": 0.2,
  "sim": {"quality_offsets": {"classification": -0.1}, "failure_rate": 0.02}
}'
```

You can also use the form on the Model health page, or add an entry to `backend/app/models/catalog.py` to make it built in.

## Adding a provider

1. Subclass `ModelAdapter` in `backend/app/models/providers.py` and implement `invoke()`. Raise `ModelInvocationError(transient=...)` or `ModelTimeoutError` on failure, and return an `InvocationResult` with latency, token counts and cost.
2. Add a branch for its `provider` name in `build_adapter()` in `registry.py`.
3. Read secrets from `Settings` (environment variables) only. Never put keys in payloads or the frontend.

Built-in options: set `NEUROROUTE_OPENAI_API_KEY`, `NEUROROUTE_ANTHROPIC_API_KEY` or `NEUROROUTE_OLLAMA_BASE_URL` to auto-register a real model next to the simulated ones. Real providers report no quality score, so the optimizer learns their reliability, latency and cost only.

## Configuration

All settings are environment variables prefixed `NEUROROUTE_`. See [.env.example](.env.example). Key ones: `DATABASE_URL` (any SQLAlchemy URL, so PostgreSQL works), `CORS_ORIGINS`, `RATE_LIMIT_PER_MINUTE`, `MAX_BODY_BYTES`, `LIVE_TIME_SCALE` (0 makes live simulated calls instant), breaker settings, exploration settings, and `BASELINE_MODEL` (the "always use this model" reference for cost saved).

**Security**: input validation (Pydantic plus a prompt length limit), a 64 KB request body limit, per-IP rate limiting, explicit CORS origins, generic error bodies (details stay in server logs), secrets only from the environment, and a non-root container user.

## Known limitations

- Default models are simulated. Their "quality" is a modelled score, not an evaluation of real text, so the benchmark shows how well the routing and learning mechanisms work, not how good any real LLM is.
- The analyzer is keyword-based. It handles the demo prompts and common phrasings but can misclassify unusual ones.
- Quality feedback for real providers is not implemented (that would need an LLM judge or user ratings).
- The rate limiter, health tracker and optimizer live in process memory (persisted to SQLite), so running several replicas would need shared state such as Redis.
- Database writes are synchronous. That is fine for SQLite at demo scale, but a high-throughput deployment would want async I/O or a write queue.
- Simulations hold a lock, so only one runs at a time.

## Future improvements

- LLM-based or embedding-based request classifier behind the existing `RequestAnalyzer` protocol.
- Quality feedback loop for real providers (LLM-as-judge sampling, thumbs up or down).
- A proper contextual bandit (for example LinUCB or Thompson sampling over analysis features) in place of per-task residuals.
- Streaming responses, and prompt caching awareness in cost estimates.
- Per-tenant budgets and policies, plus OpenTelemetry export.
- PostgreSQL and Redis for multi-replica deployments.
