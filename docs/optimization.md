# Adaptive optimization

The goal is practical: route better over time using observed outcomes, in a way you can read and debug. It is a contextual-bandit-inspired heuristic. It is **not** a reinforcement-learning system.

## What is recorded

Every request stores `request_id, model, task_type, complexity, latency, estimated and actual cost, baseline cost, success, quality, fallback, exploration, timestamp` (table `inference_records`). Every attempt also updates the in-memory optimizer and health tracker, which are persisted as JSON after each request.

## What is learned

| Signal | Granularity | Estimator | Used for |
|---|---|---|---|
| Quality residual (`observed − expected`) | model × task type | sample mean, then EWMA (α = 0.08) | `expected_quality += n/(n+8) · residual` |
| Success / failure | model | counts decayed ×0.995 per observation on a Beta(0.97·8, 0.03·8) prior | reliability factor |
| Latency ratio (`observed / advertised`) | model | EWMA plus a 200-sample window | expected latency and p95 estimate |

Learning residuals instead of raw quality keeps the estimate **contextual**: the prior already accounts for this request's complexity and reasoning needs, and the residual corrects how the model really behaves on that task type.

## Exploration and exploitation

- **Exploit**: choose the highest score.
- **Explore**: with probability ε, choose uniformly among *safe* alternatives (eligible, score within 0.25 of the best, no budget violation). ε decays from 0.20 to 0.03 with total observations (e-folding 250) in simulations; live traffic uses a fixed 0.03. Each request can turn exploration off (`allow_exploration: false`).
- **Optimism**: a bonus of `0.06 · 8/(8+n)` for (model, task) pairs with few observations, so promising but untried options get sampled without relying on randomness alone.

## Evidence that it works

`tests/test_optimization.py` checks that:

- poor observed quality for NeuroCode on coding moves coding traffic to another model;
- repeated failures lower reliability, and slow responses raise the learned latency ratio;
- in a creative-only simulation (NeuroFast is secretly weak at creative work), NeuroFast's share falls, average quality rises from the first window to the last, and the learned residual goes negative.

In a mixed 500-request run (seed 42), creative work moves from NeuroFast to NeuroBalanced (quality 0.61 → 0.75), long-context work moves from NeuroReason to NeuroBalanced (cost per request $0.10 → $0.027), and average quality per window rises from about 0.82 to about 0.85 while cost per request falls.

## Limitations

- Residuals are per task type, not per feature vector. A LinUCB or Thompson-sampling model over analysis features would generalize better.
- Real providers return no quality score, so only reliability, latency and cost are learned for them.
- Exploration on live traffic has a real cost. Keep ε small or route exploration through shadow traffic in production.
