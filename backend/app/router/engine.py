"""Routing engine: analyze → score candidates → select (exploit/explore) → invoke with
timeout / retry / fallback / circuit breaker → feed results back to health + optimizer."""
from __future__ import annotations

import asyncio
import random
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.core.schemas import (
    RoutingMode,
    Attempt,
    CandidateScore,
    InferenceRequest,
    InferenceResponse,
    RequestAnalysis,
    RoutingExplanation,
)
from app.models.base import AdapterRequest, ModelAdapter, ModelInvocationError, ModelTimeoutError
from app.models.quality import expected_quality
from app.models.registry import ModelRegistry
from app.optimizer.adaptive import AdaptiveOptimizer
from app.router.analyzer import HeuristicAnalyzer, RequestAnalyzer
from app.router.scoring import (
    ScoringConfig,
    budget_penalty,
    cost_factor,
    latency_factor,
    quality_factor,
    weights_for,
)
from app.telemetry.health import HealthTracker


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex[:12]


@dataclass
class RouteOutcome:
    response: InferenceResponse
    record: dict[str, Any]
    candidates: list[CandidateScore] = field(default_factory=list)


class RoutingEngine:
    def __init__(
        self,
        registry: ModelRegistry,
        optimizer: AdaptiveOptimizer,
        health: HealthTracker,
        settings: Settings,
        analyzer: RequestAnalyzer | None = None,
        scoring: ScoringConfig | None = None,
    ):
        self.registry = registry
        self.optimizer = optimizer
        self.health = health
        self.s = settings
        self.analyzer = analyzer or HeuristicAnalyzer()
        self.scoring = scoring or ScoringConfig()

    # --- scoring ------------------------------------------------------------------------------
    def prior_quality(self, adapter: ModelAdapter, a: RequestAnalysis) -> float:
        sp = adapter.spec
        return expected_quality(sp.capability(a.task_type), sp.reasoning_strength, sp.capability("coding"), a)

    def score_candidates(self, req: InferenceRequest, a: RequestAnalysis, weights: dict[str, float]) -> list[CandidateScore]:
        cfg = self.scoring
        # HIGH_QUALITY: surplus quality is never discounted (no "good enough" satisficing).
        surplus = 1.0 if req.mode == RoutingMode.HIGH_QUALITY else cfg.surplus_quality_slope
        out: list[CandidateScore] = []
        for adapter in self.registry.all():
            mid = adapter.model_id
            sp = adapter.spec
            prior_q = self.prior_quality(adapter, a)
            adj, n_obs = self.optimizer.quality_adjustment(mid, a.task_type)
            exp_q = max(0.0, min(1.0, prior_q + adj))
            lat_ratio, p95_ratio = self.optimizer.latency_ratio(mid)
            adv_latency = sp.expected_latency_ms(a.expected_output_tokens) + 0.02 * a.context_size
            exp_latency = adv_latency * lat_ratio
            exp_p95 = adv_latency * p95_ratio
            est_cost = sp.estimate_cost(a.context_size, a.expected_output_tokens)
            reliability = self.optimizer.reliability(mid)
            health = self.health.health_score(mid)

            factors = {
                "quality": round(quality_factor(exp_q, a.quality_requirement, cfg, surplus), 4),
                "reliability": round(reliability, 4),
                "latency": round(latency_factor(exp_latency, cfg), 4),
                "cost": round(cost_factor(est_cost, cfg), 4),
                "health": round(health, 4),
            }
            penalties = {
                "latency_budget": round(budget_penalty(exp_p95, req.max_latency_ms, cfg), 4),
                "cost_budget": round(budget_penalty(est_cost, req.max_cost, cfg), 4),
            }
            bonus = 0.0
            if req.allow_exploration:
                k = self.s.prior_strength
                bonus = self.s.uncertainty_bonus * k / (k + n_obs)
            score = sum(weights[k] * v for k, v in factors.items()) - sum(penalties.values()) + bonus

            excluded = None
            if not self.registry.is_enabled(mid):
                excluded = "disabled by operator"
            elif not self.health.allow(mid):
                excluded = "circuit breaker open (unhealthy)"
            elif a.context_size + a.expected_output_tokens > sp.context_window:
                excluded = f"context window {sp.context_window} too small"

            out.append(
                CandidateScore(
                    model_id=mid,
                    score=round(score, 4),
                    eligible=excluded is None,
                    excluded_reason=excluded,
                    factors=factors,
                    penalties=penalties,
                    uncertainty_bonus=round(bonus, 4),
                    expected_quality=round(exp_q, 4),
                    expected_latency_ms=round(exp_latency, 1),
                    expected_p95_ms=round(exp_p95, 1),
                    estimated_cost=round(est_cost, 6),
                    learned_observations=n_obs,
                )
            )
        out.sort(key=lambda c: (c.eligible, c.score), reverse=True)
        return out

    def _reasons(self, chosen: CandidateScore, cands: list[CandidateScore], a: RequestAnalysis, req: InferenceRequest, explored: bool) -> list[str]:
        r: list[str] = []
        if explored:
            r.append("Exploration: trying a safe alternative to keep performance estimates fresh")
        if a.coding_requirement >= 0.6:
            r.append(f"High coding requirement ({a.coding_requirement:.2f})")
        if a.reasoning_requirement >= 0.7:
            r.append(f"High reasoning requirement ({a.reasoning_requirement:.2f})")
        if a.complexity < 0.3:
            r.append(f"Low complexity ({a.complexity:.2f}): cheaper/faster models are good enough")
        if chosen.learned_observations >= 5:
            r.append(f"Learned quality for {a.task_type} from {chosen.learned_observations} past results: {chosen.expected_quality:.2f}")
        elif chosen.factors.get("quality", 0) >= 0.6:
            r.append(f"Expected quality {chosen.expected_quality:.2f} meets requirement {a.quality_requirement:.2f}")
        eligible = [c for c in cands if c.eligible]
        if eligible:
            if chosen.estimated_cost <= min(c.estimated_cost for c in eligible) * 1.001:
                r.append("Cheapest eligible model")
            if chosen.expected_latency_ms <= min(c.expected_latency_ms for c in eligible) * 1.001:
                r.append("Fastest eligible model")
        r.append("Acceptable latency" if chosen.penalties.get("latency_budget", 0) == 0 else "Exceeds latency budget (best available)")
        if req.max_cost is not None:
            r.append("Within cost budget" if chosen.penalties.get("cost_budget", 0) == 0 else "Exceeds cost budget (best available)")
        r.append("Healthy model" if chosen.factors.get("health", 0) >= 0.8 else f"Degraded health ({chosen.factors.get('health', 0):.2f})")
        for c in cands:
            if not c.eligible:
                r.append(f"{c.model_id} skipped: {c.excluded_reason}")
        return r

    # --- execution ----------------------------------------------------------------------------
    async def route(
        self,
        req: InferenceRequest,
        *,
        time_scale: float | None = None,
        rng: random.Random | None = None,
        epsilon: float | None = None,
        static_model: str | None = None,
        request_id: str | None = None,
        source: str = "live",
        allow_fallback: bool = True,
    ) -> RouteOutcome:
        rng = rng or random.Random()
        time_scale = self.s.live_time_scale if time_scale is None else time_scale
        request_id = request_id or new_request_id()
        a = self.analyzer.analyze(req)
        weights = weights_for(req.mode, a)
        cands = self.score_candidates(req, a, weights)
        eligible = [c for c in cands if c.eligible]

        explored = False
        if static_model:
            order_ids = [static_model] if static_model in self.registry else []
        else:
            order_ids = [c.model_id for c in eligible]
            if req.preferred_model and req.preferred_model in order_ids:
                order_ids.remove(req.preferred_model)
                order_ids.insert(0, req.preferred_model)
            elif req.allow_exploration and len(eligible) > 1:
                eps = self.s.exploration_epsilon_live if epsilon is None else epsilon
                if self.optimizer.should_explore(rng, eps):
                    best = eligible[0].score
                    safe = [c for c in eligible[1:] if c.score >= best - self.s.exploration_margin
                            and c.penalties["latency_budget"] == 0 and c.penalties["cost_budget"] == 0]
                    if safe:
                        pick = rng.choice(safe).model_id
                        order_ids.remove(pick)
                        order_ids.insert(0, pick)
                        explored = True
                        self.optimizer.explorations += 1
        if not allow_fallback:
            order_ids = order_ids[:1]
        initial = order_ids[0] if order_ids else (static_model or "none")

        attempts: list[Attempt] = []
        total_latency = 0.0
        result = None
        final_model = initial
        error_msg = None
        initial_error = None
        tried_models = 0
        for mid in order_ids:
            if tried_models > self.s.max_fallbacks:
                break
            adapter = self.registry.get(mid)
            if adapter is None:
                continue
            if mid != initial and not self.health.allow(mid):
                continue
            tried_models += 1
            timeout_ms = float(adapter.spec.timeout_ms or self.s.default_timeout_ms)
            for attempt_no in range(1, self.s.max_retries + 2):
                areq = AdapterRequest(request_id, req.prompt, a, timeout_ms, time_scale, rng)
                start = time.perf_counter()
                try:
                    # Hard wall-clock timeout (real providers / live mode); simulated adapters also
                    # enforce the timeout in virtual time.
                    wall_timeout = timeout_ms / 1000 * max(time_scale, 0.0) + 2.0 if time_scale > 0 else 30.0
                    res = await asyncio.wait_for(adapter.invoke(areq), timeout=wall_timeout)
                except (ModelInvocationError, asyncio.TimeoutError) as e:
                    is_timeout = isinstance(e, (ModelTimeoutError, asyncio.TimeoutError))
                    lat = getattr(e, "latency_ms", 0.0) or (time.perf_counter() - start) * 1000
                    msg = str(e) or "timeout"
                    total_latency += lat
                    attempts.append(Attempt(model_id=mid, attempt=attempt_no, success=False, error=msg, latency_ms=round(lat, 1)))
                    self.health.record(mid, False, lat, timeout=is_timeout, error=msg)
                    self.optimizer.record_failure(mid, a.task_type)
                    error_msg = msg
                    if mid == initial and initial_error is None:
                        initial_error = msg
                    transient = getattr(e, "transient", True)
                    # Retry only transient non-timeout errors, and only while the breaker allows.
                    if is_timeout or not transient or not self.health.allow(mid):
                        break
                    continue
                total_latency += res.latency_ms
                attempts.append(Attempt(model_id=mid, attempt=attempt_no, success=True, latency_ms=round(res.latency_ms, 1)))
                self.health.record(mid, True, res.latency_ms)
                adv_lat = adapter.spec.expected_latency_ms(a.expected_output_tokens) + 0.02 * a.context_size
                self.optimizer.record_success(
                    mid, a.task_type, res.quality, self.prior_quality(adapter, a), res.latency_ms, adv_lat, res.cost
                )
                result, final_model = res, mid
                break
            if result is not None:
                break

        success = result is not None
        chosen_c = next((c for c in cands if c.model_id == final_model), None)
        initial_c = next((c for c in cands if c.model_id == initial), None)
        reasons = self._reasons(chosen_c, cands, a, req, explored) if chosen_c else ["No eligible model"]
        fallback_used = success and final_model != initial
        if fallback_used:
            reasons.insert(0, f"Fallback: {initial} failed ({initial_error or error_msg}); {final_model} served the request")
        if not success:
            reasons.insert(0, f"All candidates failed: {error_msg or 'no eligible model'}")

        baseline = self.registry.get(self.s.baseline_model)
        actual_cost = result.cost if result else 0.0
        out_tokens = result.output_tokens if result else a.expected_output_tokens
        baseline_cost = baseline.spec.estimate_cost(a.context_size, out_tokens) if baseline and success else 0.0
        explanation = RoutingExplanation(
            task=a.task_type, complexity=a.complexity, mode=req.mode.value, weights=weights, analysis=a,
            candidates=cands, selected=final_model if success else "none", initial_choice=initial,
            exploration=explored, reasons=reasons, attempts=attempts,
        )
        est_cost = chosen_c.estimated_cost if chosen_c else (initial_c.estimated_cost if initial_c else 0.0)
        response = InferenceResponse(
            request_id=request_id,
            selected_model=final_model if success else "none",
            response=result.text if result else "NeuroRoute could not serve this request: every candidate model failed or was unavailable.",
            latency_ms=round(total_latency, 1),
            estimated_cost=round(est_cost, 6),
            actual_cost=round(actual_cost, 6),
            baseline_cost=round(baseline_cost, 6),
            cost_saved=round(baseline_cost - actual_cost, 6) if success else 0.0,
            quality=round(result.quality, 4) if result and result.quality is not None else None,
            success=success,
            fallback_used=fallback_used,
            routing_reason=explanation,
        )
        record = {
            "request_id": request_id,
            "created_at": time.time(),
            "source": source,
            "prompt": req.prompt[:500],
            "task_type": a.task_type,
            "complexity": a.complexity,
            "mode": req.mode.value,
            "selected_model": response.selected_model,
            "initial_model": initial,
            "score": chosen_c.score if chosen_c else 0.0,
            "exploration": explored,
            "latency_ms": response.latency_ms,
            "estimated_cost": response.estimated_cost,
            "actual_cost": response.actual_cost,
            "baseline_cost": response.baseline_cost,
            "success": success,
            "quality": response.quality,
            "fallback_used": fallback_used,
            "attempts": len(attempts),
            "error": None if success else error_msg,
            "explanation": explanation.model_dump() if source == "live" else None,
        }
        return RouteOutcome(response=response, record=record, candidates=cands)
