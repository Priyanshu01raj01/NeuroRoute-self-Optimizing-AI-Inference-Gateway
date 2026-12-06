import { useState } from "react";
import { Button, Card, ErrorBox, Meter, ModelChip, Spinner, StatusPill, Tag } from "../components/ui";
import { usePolling } from "../hooks/usePolling";
import { modelColor } from "../lib/colors";
import { fmtInt, fmtMs, fmtNum, fmtPct, fmtUsd, prettyTask } from "../lib/format";
import { api } from "../services/api";
import type { FailureMode, ModelInfo } from "../types";
import { modelState } from "./Playground";

const FAILURE_OPTIONS: { value: FailureMode; label: string }[] = [
  { value: "none", label: "Healthy" }, { value: "flaky", label: "Flaky (50% errors)" },
  { value: "slow", label: "Slow (4× latency)" }, { value: "outage", label: "Outage" },
];

export default function Models() {
  const models = usePolling(() => api.models(), 3000);
  const [err, setErr] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const act = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); await models.refresh(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Model health</h1>
        <p className="text-sm text-ink-2">Registry, live health, circuit-breaker state and what the optimizer has learned about each model.</p>
      </div>
      {(err || models.error) && <ErrorBox message={(err ?? models.error)!} onRetry={models.refresh} />}
      {!models.data ? <Spinner /> : (
        <Card title="Registered models" subtitle="Health and latency use a rolling window; requests, success, quality and cost use all recorded telemetry.">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-ink-2">
                <tr className="border-b border-white/10">
                  <th className="py-2 pr-3 font-medium">Model</th><th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 pr-3 text-right font-medium">Requests</th><th className="py-2 pr-3 text-right font-medium">Avg latency</th>
                  <th className="py-2 pr-3 text-right font-medium">P95</th><th className="py-2 pr-3 text-right font-medium">Success</th>
                  <th className="py-2 pr-3 text-right font-medium">Quality</th><th className="py-2 pr-3 text-right font-medium">Cost / 1K out</th>
                  <th className="w-32 py-2 pr-3 font-medium">Health score</th><th className="py-2 font-medium">Failure simulation</th>
                </tr>
              </thead>
              <tbody>
                {models.data.models.map((m) => (
                  <ModelRow key={m.model_id} m={m} expanded={expanded === m.model_id}
                    onExpand={() => setExpanded(expanded === m.model_id ? null : m.model_id)}
                    onFailure={(mode) => act(() => api.setFailure(m.model_id, mode))}
                    onToggle={() => act(() => api.setEnabled(m.model_id, !m.enabled))}
                    onDelete={() => act(() => api.deleteModel(m.model_id))} />
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      <RegisterForm onDone={models.refresh} />
    </div>
  );
}

function ModelRow({ m, expanded, onExpand, onFailure, onToggle, onDelete }: {
  m: ModelInfo; expanded: boolean; onExpand: () => void; onFailure: (f: FailureMode) => void; onToggle: () => void; onDelete: () => void;
}) {
  const t = m.telemetry;
  const hs = m.health.health_score;
  return (
    <>
      <tr className="border-b border-white/5 align-middle">
        <td className="py-2.5 pr-3">
          <button onClick={onExpand} className="text-left" aria-expanded={expanded}>
            <ModelChip id={m.model_id} />
            <div className="text-[11px] text-ink-2">{m.provider} · {expanded ? "hide details" : "details"}</div>
          </button>
        </td>
        <td className="py-2.5 pr-3"><StatusPill state={modelState(m)} /></td>
        <td className="py-2.5 pr-3 text-right tabular">{fmtInt(t.requests)}</td>
        <td className="py-2.5 pr-3 text-right tabular">{fmtMs(t.avg_latency_ms)}</td>
        <td className="py-2.5 pr-3 text-right tabular">{fmtMs(t.p95_latency_ms)}</td>
        <td className="py-2.5 pr-3 text-right tabular">{t.requests ? fmtPct(t.success_rate) : "—"}</td>
        <td className="py-2.5 pr-3 text-right tabular">{fmtNum(t.avg_quality ?? null, 3)}</td>
        <td className="py-2.5 pr-3 text-right tabular">{fmtUsd(m.cost_per_1k_output)}</td>
        <td className="py-2.5 pr-3">
          <div className="flex items-center gap-2"><Meter value={hs} color={hs >= 0.8 ? "#0aac23" : hs >= 0.4 ? "#fbb315" : "#dc3c3d"} /><span className="tabular text-xs">{fmtNum(hs)}</span></div>
        </td>
        <td className="py-2.5">
          <div className="flex items-center gap-2">
            <select value={m.failure_mode} onChange={(e) => onFailure(e.target.value as FailureMode)} aria-label={`Failure mode for ${m.model_id}`}
              className="rounded-md border border-white/15 bg-black/40 px-2 py-1 text-xs text-ink">
              {FAILURE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            <Button variant="ghost" onClick={onToggle} className="!px-2 !py-1 text-xs">{m.enabled ? "Disable" : "Enable"}</Button>
            {!m.builtin && <Button variant="danger" onClick={onDelete} className="!px-2 !py-1 text-xs">Remove</Button>}
          </div>
        </td>
      </tr>
      {expanded && (
        <tr className="border-b border-white/5 bg-black/20">
          <td colSpan={10} className="px-3 py-3">
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="space-y-1 text-xs text-ink-2">
                <p className="text-ink">{m.description || "No description"}</p>
                <p>Context window {fmtInt(m.context_window)} tokens · reasoning {fmtNum(m.reasoning_strength)}</p>
                <p>Advertised latency {fmtMs(m.base_latency_ms)} + {m.latency_per_output_token_ms} ms/token · timeout {m.timeout_ms ? fmtMs(m.timeout_ms) : "default"}</p>
                <p>Cost {fmtUsd(m.cost_per_1k_input)} in / {fmtUsd(m.cost_per_1k_output)} out per 1K tokens</p>
                <p>Circuit {m.health.circuit_state.replace("_", "-")} · {m.health.breaker_trips} trips · error rate {fmtPct(m.health.error_rate)} · timeouts {fmtPct(m.health.timeout_rate)}</p>
                <p>Learned reliability {fmtPct(m.learned.reliability)} · latency {fmtNum(m.learned.latency_ratio)}× advertised</p>
                {m.health.last_error && <p>Last error: {m.health.last_error}</p>}
              </div>
              <div className="lg:col-span-2">
                <div className="mb-1 text-xs text-ink-2">Advertised capability vs learned quality per task</div>
                <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2">
                  {Object.entries(m.learned.per_task).map(([task, v]) => (
                    <div key={task} className="text-xs">
                      <div className="flex justify-between">
                        <span className="text-ink-2">{prettyTask(task)}</span>
                        <span className="tabular text-ink">
                          {fmtNum(v.advertised_capability)}
                          {v.observations > 0 && <> · learned <span className={v.quality_adjustment < -0.02 ? "text-serious" : v.quality_adjustment > 0.02 ? "text-good-text" : ""}>{v.quality_adjustment >= 0 ? "+" : ""}{fmtNum(v.quality_adjustment)}</span> ({v.observations})</>}
                        </span>
                      </div>
                      <Meter value={v.advertised_capability} color={modelColor(m.model_id)} />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

const TASKS = ["general", "question_answering", "reasoning", "coding", "summarization", "translation", "creative", "data_analysis", "classification", "long_context"];

function RegisterForm({ onDone }: { onDone: () => void }) {
  const [id, setId] = useState("");
  const [costIn, setCostIn] = useState("0.001");
  const [costOut, setCostOut] = useState("0.003");
  const [latency, setLatency] = useState("250");
  const [reasoning, setReasoning] = useState("0.6");
  const [caps, setCaps] = useState<Record<string, string>>({ general: "0.8", question_answering: "0.8" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const capabilities = Object.fromEntries(Object.entries(caps).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]));
      await api.register({
        model_id: id.trim(), provider: "simulated", capabilities, reasoning_strength: Number(reasoning),
        cost_per_1k_input: Number(costIn), cost_per_1k_output: Number(costOut), base_latency_ms: Number(latency),
        description: "Registered from the dashboard",
      });
      setMsg({ ok: true, text: `${id} registered. The router will consider it on the next request.` });
      setId(""); onDone();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : String(err) });
    } finally { setBusy(false); }
  };

  const field = "w-full rounded-lg border border-white/15 bg-black/30 px-2 py-1.5 text-sm text-ink outline-none focus:border-accent";
  return (
    <Card title="Register a model" subtitle="Dynamic registration: the router scores any registered model from its metadata, not its name.">
      <form onSubmit={submit} className="space-y-3">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <label className="text-xs text-ink-2">Model ID<input required pattern="[A-Za-z0-9_.\-]+" value={id} onChange={(e) => setId(e.target.value)} className={field} placeholder="EdgeTiny" /></label>
          <label className="text-xs text-ink-2">Reasoning (0–1)<input type="number" step="0.01" min="0" max="1" value={reasoning} onChange={(e) => setReasoning(e.target.value)} className={field} /></label>
          <label className="text-xs text-ink-2">Base latency (ms)<input type="number" min="1" value={latency} onChange={(e) => setLatency(e.target.value)} className={field} /></label>
          <label className="text-xs text-ink-2">$ / 1K input<input type="number" step="0.0001" min="0" value={costIn} onChange={(e) => setCostIn(e.target.value)} className={field} /></label>
          <label className="text-xs text-ink-2">$ / 1K output<input type="number" step="0.0001" min="0" value={costOut} onChange={(e) => setCostOut(e.target.value)} className={field} /></label>
        </div>
        <div>
          <div className="mb-1 text-xs text-ink-2">Capabilities (0–1, leave blank to skip)</div>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
            {TASKS.map((t) => (
              <label key={t} className="text-[11px] text-ink-2">{prettyTask(t)}
                <input type="number" step="0.01" min="0" max="1" value={caps[t] ?? ""} onChange={(e) => setCaps({ ...caps, [t]: e.target.value })} className={field} />
              </label>
            ))}
          </div>
        </div>
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={busy || !id.trim()}>{busy ? "Registering…" : "Register model"}</Button>
          {msg && <Tag tone={msg.ok ? "good" : "bad"}>{msg.text}</Tag>}
        </div>
      </form>
    </Card>
  );
}
