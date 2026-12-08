import { useEffect, useRef, useState } from "react";
import { AnalysisGrid, AttemptTrail, CandidateTable, Reasons } from "../components/Explanation";
import { Markdown } from "../components/Markdown";
import { Button, Card, ErrorBox, ModelChip, Segmented, StatTile, StatusPill, Tag } from "../components/ui";
import { usePolling } from "../hooks/usePolling";
import { fmtMs, fmtNum, fmtUsd } from "../lib/format";
import { api } from "../services/api";
import type { ChatMessage, InferenceResponse, ModelInfo, RoutingMode } from "../types";

const PRESETS = [
  { label: "Simple query", prompt: "What is HTTP?" },
  { label: "Coding", prompt: "Write a Python function that detects duplicate values in a list." },
  { label: "Complex reasoning", prompt: "Analyze a complex algorithmic problem." },
  { label: "Summarize", prompt: "Summarize the following text in three bullet points: The quarterly report shows steady revenue growth across all regions. Customer churn decreased after the onboarding flow was redesigned." },
  { label: "Creative", prompt: "Write a short poem about a lighthouse at midnight." },
];
const MODES: RoutingMode[] = ["AUTO", "BALANCED", "LOW_LATENCY", "LOW_COST", "HIGH_QUALITY"];
// Conversation context sent with each question (kept under the API's 64 KB body limit).
const HISTORY_MESSAGES = 20;
const HISTORY_CHARS = 40_000;

export function recentHistory(messages: ChatMessage[]): ChatMessage[] {
  const out: ChatMessage[] = [];
  let used = 0;
  for (const m of messages.slice(-HISTORY_MESSAGES).reverse()) {
    if (used + m.content.length > HISTORY_CHARS) break;
    out.unshift(m);
    used += m.content.length;
  }
  return out;
}

export function modelState(m: ModelInfo): "healthy" | "degraded" | "half_open" | "open" | "disabled" {
  if (!m.enabled) return "disabled";
  if (m.health.circuit_state === "open") return "open";
  if (m.health.circuit_state === "half_open") return "half_open";
  if (m.failure_mode !== "none" || m.health.health_score < 0.8) return "degraded";
  return "healthy";
}

export default function Playground() {
  const [prompt, setPrompt] = useState(PRESETS[0].prompt);
  const [mode, setMode] = useState<RoutingMode>("AUTO");
  const [maxLatency, setMaxLatency] = useState("");
  const [maxCost, setMaxCost] = useState("");
  const [explore, setExplore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<InferenceResponse | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const convoRef = useRef<HTMLDivElement>(null);
  const models = usePolling(() => api.models(), 4000);

  useEffect(() => {
    convoRef.current?.scrollTo({ top: convoRef.current.scrollHeight });
  }, [messages, pending]);

  // Chatbot: the backend detects the prompt's intent, picks NeuroFast / NeuroBalanced / NeuroCode /
  // NeuroReason, routes it through the gateway and answers with Groq.
  const send = async () => {
    const message = prompt.trim();
    if (!message || busy) return;
    setBusy(true); setError(null); setPending(message); setPrompt("");
    try {
      const r = await api.chat({
        message, conversationHistory: recentHistory(messages), routingMode: mode,
        maxLatencyMs: maxLatency ? Number(maxLatency) : undefined,
        maxCost: maxCost ? Number(maxCost) : undefined,
      });
      setMessages((m) => [...m, { role: "user", content: message }, { role: "assistant", content: r.answer, mode: r.mode }]);
      setRes(r.routing);
      void models.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setPrompt((p) => p || message); // keep the question so it can be re-sent
    } finally { setBusy(false); setPending(null); }
  };

  const toggleOutage = async (m: ModelInfo) => {
    try {
      await api.setFailure(m.model_id, m.failure_mode === "outage" ? "none" : "outage");
      void models.refresh();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };

  const exp = res?.routing_reason;
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Playground</h1>
        <p className="text-sm text-ink-2">Send a request through the real gateway and see how and why it was routed.</p>
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="Request">
          <div className="mb-2 flex flex-wrap gap-2">
            {PRESETS.map((p) => (
              <button key={p.label} onClick={() => setPrompt(p.prompt)}
                className={`rounded-full border px-3 py-1 text-xs transition-colors ${prompt === p.prompt ? "border-accent text-ink" : "border-white/15 text-ink-2 hover:text-ink"}`}>
                {p.label}
              </button>
            ))}
          </div>
          <label className="sr-only" htmlFor="prompt">Prompt</label>
          <textarea id="prompt" value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={4} maxLength={20000}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }}
            className="w-full resize-y rounded-lg border border-white/15 bg-black/30 p-3 text-sm text-ink outline-none focus:border-accent" />
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <div>
              <div className="mb-1 text-xs text-ink-2">Routing mode</div>
              <Segmented label="Routing mode" value={mode} onChange={setMode} options={MODES.map((m) => ({ value: m, label: m.replace("_", " ") }))} />
            </div>
            <NumberField label="Max latency (ms)" value={maxLatency} onChange={setMaxLatency} placeholder="none" />
            <NumberField label="Max cost (USD)" value={maxCost} onChange={setMaxCost} placeholder="none" step="0.0001" />
            <label className="flex items-center gap-2 pb-1.5 text-xs text-ink-2">
              <input type="checkbox" checked={explore} onChange={(e) => setExplore(e.target.checked)} className="accent-[#338ced]" />
              Allow exploration
            </label>
            <Button onClick={send} disabled={busy || !prompt.trim()} className="ml-auto">
              {busy ? <><span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white" />Routing…</> : "Route request"}
            </Button>
          </div>
          {error && <div className="mt-3"><ErrorBox message={error} /></div>}
        </Card>

        <Card title="Failure simulation" subtitle="Inject an outage, then send a request to watch fallback happen">
          {!models.data ? <p className="text-sm text-ink-2">Loading models…</p> : (
            <ul className="space-y-2">
              {models.data.models.map((m) => (
                <li key={m.model_id} className="flex items-center justify-between gap-2 text-sm">
                  <span className="flex items-center gap-2"><ModelChip id={m.model_id} /><StatusPill state={modelState(m)} /></span>
                  <Button variant={m.failure_mode === "outage" ? "primary" : "danger"} onClick={() => toggleOutage(m)} className="!px-2 !py-1 text-xs">
                    {m.failure_mode === "outage" ? "Restore" : "Disable"}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {res && exp && (
        <div className="space-y-4 fade-in">
          {res.fallback_used && (
            <div className="rounded-lg border border-warning/60 bg-warning/10 px-4 py-3 text-sm">
              <span className="mr-2 text-warning" aria-hidden>▲</span>
              <b>{exp.initial_choice}</b> failed, so the router fell back to <b>{res.selected_model}</b>. The request still succeeded.
            </div>
          )}
          {!res.success && <ErrorBox message="Every candidate model failed. See the attempt trail below." />}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <StatTile label="Selected model" value={<ModelChip id={res.selected_model} />} hint={exp.exploration ? "exploration pick" : `score ${fmtNum(exp.candidates.find((c) => c.model_id === res.selected_model)?.score, 3)}`} />
            <StatTile label="Latency" value={fmtMs(res.latency_ms)} hint={`${exp.attempts.length} attempt(s)`} />
            <StatTile label="Cost" value={fmtUsd(res.actual_cost)} hint={`estimated ${fmtUsd(res.estimated_cost)}`} />
            <StatTile label="Saved vs baseline" value={fmtUsd(res.cost_saved)} tone={res.cost_saved > 0 ? "good" : undefined} hint={`baseline ${fmtUsd(res.baseline_cost)}`} />
            <StatTile label="Simulated quality" value={fmtNum(res.quality, 3)} hint={`needed ${fmtNum(exp.analysis.quality_requirement)}`} />
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <div className="space-y-4">
              <Card title="Request analysis"><AnalysisGrid exp={exp} /></Card>
              <Card title="Why this model"><Reasons exp={exp} /><div className="mt-3"><AttemptTrail exp={exp} /></div></Card>
              <Card title="Response" action={<Tag>{res.request_id}</Tag>}>
                <div ref={convoRef} className="max-h-72 overflow-auto rounded-lg bg-black/30 p-3 font-mono text-xs text-ink" aria-live="polite">
                  {messages.map((m, i) => (
                    <div key={i} className={i ? "mt-3 border-t border-white/10 pt-3" : ""}>
                      <div className="mb-1 text-ink-2">{m.role === "user" ? "You" : <ModelChip id={m.mode ?? res.selected_model} />}</div>
                      {m.role === "user" ? <div className="whitespace-pre-wrap">{m.content}</div> : <Markdown text={m.content} />}
                    </div>
                  ))}
                  {pending && (
                    <div className={messages.length ? "mt-3 border-t border-white/10 pt-3" : ""}>
                      <div className="mb-1 text-ink-2">You</div>
                      <div className="whitespace-pre-wrap">{pending}</div>
                      <div className="mt-3 flex items-center gap-2 text-ink-2" role="status">
                        <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/20 border-t-accent" />Detecting intent and generating answer…
                      </div>
                    </div>
                  )}
                </div>
              </Card>
            </div>
            <Card title="Candidate scores" subtitle="Weighted factors − budget penalties + exploration bonus. Weights come from the routing mode.">
              <CandidateTable exp={exp} />
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

function NumberField({ label, value, onChange, placeholder, step = "1" }: { label: string; value: string; onChange: (v: string) => void; placeholder?: string; step?: string }) {
  return (
    <label className="text-xs text-ink-2">
      <div className="mb-1">{label}</div>
      <input type="number" min="0" step={step} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)}
        className="w-32 rounded-lg border border-white/15 bg-black/30 px-2 py-1.5 text-sm text-ink outline-none focus:border-accent" />
    </label>
  );
}
