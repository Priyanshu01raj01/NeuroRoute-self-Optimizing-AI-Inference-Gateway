# Architecture

NeuroRoute is a single FastAPI service with a React dashboard. It deliberately avoids microservices, queues and external infrastructure: one process, one database.

## Components

| Module | Responsibility |
|---|---|
| `core/config.py` | `Settings` loaded from `NEUROROUTE_*` environment variables |
| `core/schemas.py` | Pydantic models for the API and domain (analysis, candidates, explanations) |
| `core/container.py` | `AppState`: builds the registry, optimizer, health tracker, engine and store; restores persisted state |
| `core/security.py` | Rate limiting and body-size middleware |
| `models/base.py` | `ModelAdapter` interface, `ModelSpec`, invocation types and errors |
| `models/simulated.py` | Configurable simulated adapter (latency, failures, quality, failure modes) |
| `models/providers.py` | OpenAI-compatible and Anthropic adapters (optional) |
| `models/registry.py` | Dynamic registry and adapter factory |
| `models/catalog.py` | Default NeuroFast / NeuroBalanced / NeuroReason / NeuroCode definitions |
| `router/analyzer.py` | `RequestAnalyzer` protocol and `HeuristicAnalyzer` |
| `router/scoring.py` | Mode weight profiles and factor functions |
| `router/engine.py` | `RoutingEngine`: score, select, invoke with retry and fallback, feed back |
| `optimizer/adaptive.py` | Learned quality residuals, reliability, latency ratios, exploration schedule |
| `telemetry/health.py` | Rolling health window, health score, circuit breaker |
| `telemetry/store.py` | SQLAlchemy persistence (records, model state, key-value state, simulation results) |
| `telemetry/metrics.py` | Aggregations: summary, per-model, timeline, routing shift |
| `simulator/workloads.py` | Seeded synthetic workload generator (9 classes) |
| `simulator/runner.py` | Simulation and static-vs-adaptive benchmark in virtual time |

## Request lifecycle (`POST /api/v1/inference`)

```
validate (Pydantic, size, rate limit)
  → HeuristicAnalyzer.analyze()            → RequestAnalysis
  → weights_for(mode, analysis)            → factor weights
  → RoutingEngine.score_candidates()       → CandidateScore[] (factors, penalties, eligibility)
  → select: best score, or safe exploration (epsilon-greedy)
  → for model in [choice, fallback1, fallback2]:
        skip if circuit open
        up to 2 attempts (retry transient errors only), each under a timeout
        record each outcome → HealthTracker + AdaptiveOptimizer
        stop at first success
  → InferenceResponse + RoutingExplanation
  → TelemetryStore.add_records(); persist optimizer + health state
```

## Persistence

`TelemetryStore` is the only module that touches the database. Tables:

- `inference_records`: one row per request (live or simulated), including the full explanation JSON for live requests.
- `model_state`: registration payload, enabled flag and failure mode per model. Runtime-registered models are restored on startup.
- `kv_state`: optimizer state and health state (JSON).
- `simulation_results`: stored simulation and benchmark summaries.

`NEUROROUTE_DATABASE_URL` accepts any SQLAlchemy URL, so moving to PostgreSQL is a configuration change plus a driver install.

## Simulation isolation

Simulations run against **copies** of the adapters (so injected outages never affect live traffic) and a **virtual clock** (so circuit-breaker cooldowns work without sleeping). A recorded simulation shares the live optimizer, which is how it teaches live routing. A benchmark gives every strategy a fresh optimizer and health tracker for a fair comparison.

## Frontend

React 19, TypeScript (strict), Vite, Tailwind CSS v4 and Recharts. `services/api.ts` is the only module that calls the backend. `usePolling` refreshes data every 3 to 4 seconds (pausing while the tab is hidden). Model colours follow a validated, colour-blind-safe categorical palette assigned by model identity, never by rank.
