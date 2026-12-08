export type RoutingMode = "AUTO" | "BALANCED" | "LOW_LATENCY" | "LOW_COST" | "HIGH_QUALITY";
export type FailureMode = "none" | "outage" | "flaky" | "slow";

export interface RequestAnalysis {
  task_type: string;
  complexity: number;
  reasoning_requirement: number;
  coding_requirement: number;
  context_size: number;
  expected_output_tokens: number;
  quality_requirement: number;
  cost_sensitivity: number;
  latency_sensitivity: number;
  signals: string[];
  analyzer: string;
}

export interface CandidateScore {
  model_id: string;
  score: number;
  eligible: boolean;
  excluded_reason: string | null;
  factors: Record<string, number>;
  penalties: Record<string, number>;
  uncertainty_bonus: number;
  expected_quality: number;
  expected_latency_ms: number;
  expected_p95_ms: number;
  estimated_cost: number;
  learned_observations: number;
}

export interface Attempt {
  model_id: string;
  attempt: number;
  success: boolean;
  error: string | null;
  latency_ms: number;
}

export interface RoutingExplanation {
  task: string;
  complexity: number;
  mode: string;
  weights: Record<string, number>;
  analysis: RequestAnalysis;
  candidates: CandidateScore[];
  selected: string;
  initial_choice: string;
  exploration: boolean;
  reasons: string[];
  attempts: Attempt[];
}

export interface InferenceResponse {
  request_id: string;
  selected_model: string;
  response: string;
  latency_ms: number;
  estimated_cost: number;
  actual_cost: number;
  baseline_cost: number;
  cost_saved: number;
  quality: number | null;
  success: boolean;
  fallback_used: boolean;
  routing_reason: RoutingExplanation;
}

export interface HealthSnapshot {
  circuit_state: "closed" | "open" | "half_open";
  health_score: number;
  availability: number;
  error_rate: number;
  timeout_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  recent_failures: number;
  consecutive_failures: number;
  breaker_trips: number;
  last_error: string | null;
  window_size: number;
}

export interface ModelTelemetry {
  requests: number;
  successes?: number;
  success_rate?: number;
  avg_latency_ms?: number;
  p95_latency_ms?: number;
  avg_quality?: number | null;
  total_cost?: number;
  avg_cost?: number;
}

export interface ModelInfo {
  model_id: string;
  provider: string;
  description: string;
  capabilities: Record<string, number>;
  reasoning_strength: number;
  context_window: number;
  cost_per_1k_input: number;
  cost_per_1k_output: number;
  base_latency_ms: number;
  latency_per_output_token_ms: number;
  timeout_ms: number | null;
  failure_mode: FailureMode;
  enabled: boolean;
  builtin: boolean;
  health: HealthSnapshot;
  telemetry: ModelTelemetry;
  learned: {
    reliability: number;
    latency_ratio: number;
    p95_latency_ratio: number;
    per_task: Record<string, { advertised_capability: number; observations: number; observed_quality: number | null; quality_adjustment: number; failures: number }>;
  };
}

export interface Summary {
  total_requests: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  success_rate: number;
  fallback_rate: number;
  exploration_rate: number;
  avg_quality: number;
  total_cost: number;
  baseline_cost: number;
  cost_saved: number;
  cost_saved_pct: number;
  avg_cost: number;
  model_distribution: Record<string, number>;
  task_distribution: Record<string, number>;
}

export interface Metrics extends Summary {
  requests_per_minute: number;
  per_model: Record<string, ModelTelemetry>;
  source: string;
  baseline_model: string;
  latency_series: { i: number; latency_ms: number; model: string; success: boolean }[];
}

export interface RoutingRecord {
  request_id: string;
  created_at: number;
  source: string;
  simulation_id: string | null;
  prompt: string;
  task_type: string;
  complexity: number;
  mode: string;
  selected_model: string;
  initial_model: string;
  score: number;
  exploration: boolean;
  latency_ms: number;
  estimated_cost: number;
  actual_cost: number;
  baseline_cost: number;
  success: boolean;
  quality: number | null;
  fallback_used: boolean;
  attempts: number;
  error: string | null;
  explanation?: RoutingExplanation | null;
}

export interface TimelineWindow {
  window: number;
  start: number;
  end: number;
  avg_quality: number;
  avg_cost: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  success_rate: number;
  fallback_rate: number;
  exploration_rate: number;
  cost_saved_pct: number;
  model_share: Record<string, number>;
}

export interface RoutingShift {
  task_type: string;
  early_top_model: string | null;
  late_top_model: string | null;
  changed: boolean;
  early_distribution: Record<string, number>;
  late_distribution: Record<string, number>;
  early_quality: number | null;
  late_quality: number | null;
  early_cost: number | null;
  late_cost: number | null;
  early_latency: number | null;
  late_latency: number | null;
}

export interface Optimization {
  algorithm: string;
  total_observations: number;
  explorations: number;
  epsilon_simulation: number;
  epsilon_live: number;
  prior_strength: number;
  models: Record<string, { reliability: number; latency_ratio: number; observations: number }>;
  learned: {
    model_id: string; task_type: string; observations: number; advertised_capability: number;
    observed_quality: number; residual: number; applied_adjustment: number; avg_cost: number; avg_latency_ms: number;
  }[];
  timeline: TimelineWindow[];
  routing_shift: RoutingShift[];
  routing_by_task: Record<string, Record<string, number>>;
}

export interface SimulationSummary extends Summary {
  simulation_id: string;
  seed: number;
  num_requests: number;
  strategy: string;
  static_model: string | null;
  wall_time_s: number;
  epsilon_end: number;
  recorded: boolean;
  failure_injection: { model: string; start: number; end: number } | null;
  per_model: Record<string, ModelTelemetry>;
  timeline: TimelineWindow[];
  routing_shift: RoutingShift[];
  routing_by_task: Record<string, Record<string, number>>;
  health_end: Record<string, HealthSnapshot>;
}

export interface BenchmarkDelta { adaptive: number; static: number; relative_change: number; adaptive_better: boolean }

export interface BenchmarkResult {
  benchmark_id: string;
  seed: number;
  num_requests: number;
  static_model: string;
  comparison: Record<string, BenchmarkDelta>;
  results: Record<string, Summary & { timeline: TimelineWindow[]; per_model: Record<string, ModelTelemetry> }>;
  wall_time_s: number;
}

export interface EventsResponse {
  events: { request_id: string; created_at: number; source: string; task_type: string; initial_model: string; selected_model: string; fallback_used: boolean; success: boolean; error: string | null; prompt: string }[];
  degraded_models: (HealthSnapshot & { model_id: string })[];
}

// --- Playground chatbot (/api/chat) ---
/** Application-level modes (also the built-in NeuroRoute model IDs). Not Groq model names. */
export type ChatMode = "NeuroFast" | "NeuroBalanced" | "NeuroCode" | "NeuroReason";

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  mode?: string;
}

export interface IntentDecision {
  mode: ChatMode;
  intent: string;
  confidence: number;
  scores: Record<string, number>;
  signals: string[];
  follow_up: boolean;
}

export interface ChatResponse {
  mode: string;
  answer: string;
  detectedMode: ChatMode;
  intent: IntentDecision;
  model: string;
  latencyMs: number;
  routing: InferenceResponse;
}
