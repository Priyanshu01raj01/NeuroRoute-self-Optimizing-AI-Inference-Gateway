import type {
  BenchmarkResult, ChatMessage, ChatResponse, EventsResponse, FailureMode, InferenceResponse, Metrics, ModelInfo, Optimization,
  RoutingMode, RoutingRecord, SimulationSummary,
} from "../types";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "";

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit, prefix = "/api/v1"): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${prefix}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError("Cannot reach the NeuroRoute API. Is the backend running?", 0);
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      const d = body?.detail;
      msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((e: { msg: string }) => e.msg).join("; ") : msg;
    } catch { /* keep generic message */ }
    throw new ApiError(msg, res.status);
  }
  return res.json() as Promise<T>;
}

const post = <T,>(path: string, body?: unknown) => request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });

export const api = {
  /** Playground chatbot: the backend detects the mode and answers through Groq. */
  chat: (body: { message: string; conversationHistory: ChatMessage[]; routingMode?: RoutingMode; maxLatencyMs?: number; maxCost?: number }) =>
    request<ChatResponse>("/chat", { method: "POST", body: JSON.stringify(body) }, "/api"),
  inference: (body: { prompt: string; mode: RoutingMode; max_latency_ms?: number; max_cost?: number; allow_exploration?: boolean }) =>
    post<InferenceResponse>("/inference", body),
  models: () => request<{ models: ModelInfo[] }>("/models"),
  setFailure: (id: string, mode: FailureMode) => post<ModelInfo>(`/models/${encodeURIComponent(id)}/failure`, { mode }),
  setEnabled: (id: string, enabled: boolean) => post<ModelInfo>(`/models/${encodeURIComponent(id)}/${enabled ? "enable" : "disable"}`),
  register: (spec: Record<string, unknown>) => post<ModelInfo>("/models/register", spec),
  deleteModel: (id: string) => request<{ deleted: string }>(`/models/${encodeURIComponent(id)}`, { method: "DELETE" }),
  metrics: (source?: string) => request<Metrics>(`/metrics${source ? `?source=${source}` : ""}`),
  history: (limit = 50, source?: string) =>
    request<{ items: RoutingRecord[] }>(`/routing/history?limit=${limit}${source ? `&source=${source}` : ""}`),
  routing: (id: string) => request<RoutingRecord>(`/routing/${encodeURIComponent(id)}`),
  events: () => request<EventsResponse>("/events"),
  optimization: () => request<Optimization>("/optimization"),
  simulate: (body: { num_requests: number; seed?: number; record?: boolean; failure_model?: string | null }) =>
    post<SimulationSummary>("/simulation/run", body),
  benchmark: (body: { num_requests: number; seed?: number; static_model: string }) => post<BenchmarkResult>("/simulation/benchmark", body),
  results: (kind?: "simulation" | "benchmark") =>
    request<{ items: { id: string; kind: string; created_at: number; params: unknown; summary: unknown }[] }>(
      `/simulation/results${kind ? `?kind=${kind}` : ""}`),
  reset: () => post<{ reset: boolean }>("/admin/reset"),
};
