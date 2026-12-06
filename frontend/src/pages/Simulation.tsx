import { useState } from "react";
import { DistributionChart } from "../charts/Charts";
import { ShiftTable, TimelineGrid } from "../components/LearningViews";
import { Button, Card, ErrorBox, Segmented, StatTile, Tag } from "../components/ui";
import { usePolling } from "../hooks/usePolling";
import { fmtInt, fmtMs, fmtPct, fmtUsd, timeAgo } from "../lib/format";
import { api } from "../services/api";
import type { SimulationSummary } from "../types";

export default function Simulation() {
  const [n, setN] = useState(500);
  const [seed, setSeed] = useState("");
  const [record, setRecord] = useState(true);
  const [failureModel, setFailureModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SimulationSummary | null>(null);
  const models = usePolling(() => api.models(), 10000);
  const past = usePolling(() => api.results("simulation"), 10000);

  const run = async () => {
    setBusy(true); setError(null);
    try {
      setResult(await api.simulate({ num_requests: n, seed: seed ? Number(seed) : undefined, record, failure_model: failureModel || null }));
      void past.refresh();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Simulation</h1>
        <p className="text-sm text-ink-2">Generate synthetic workloads (simple, coding, reasoning, creative, summarization, long-context, low-latency, low-cost,
          high-quality) and push every request through the real analyzer, router, adapters and optimizer.</p>
      </div>
      <Card title="Run a workload">
        <div className="flex flex-wrap items-end gap-4">
          <div><div className="mb-1 text-xs text-ink-2">Requests</div>
            <Segmented label="Number of requests" value={n} onChange={setN} options={[100, 500, 1000].map((v) => ({ value: v, label: String(v) }))} /></div>
          <label className="text-xs text-ink-2"><div className="mb-1">Seed (optional)</div>
            <input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="random"
              className="w-28 rounded-lg border border-white/15 bg-black/30 px-2 py-1.5 text-sm text-ink outline-none focus:border-accent" /></label>
          <label className="text-xs text-ink-2"><div className="mb-1">Inject outage (middle 20%)</div>
            <select value={failureModel} onChange={(e) => setFailureModel(e.target.value)}
              className="rounded-lg border border-white/15 bg-black/40 px-2 py-1.5 text-sm text-ink">
              <option value="">None</option>
              {models.data?.models.map((m) => <option key={m.model_id} value={m.model_id}>{m.model_id}</option>)}
            </select></label>
          <label className="flex items-center gap-2 pb-1.5 text-xs text-ink-2">
            <input type="checkbox" checked={record} onChange={(e) => setRecord(e.target.checked)} className="accent-[#338ced]" />
            Record telemetry and update the live optimizer
          </label>
          <Button onClick={run} disabled={busy} className="ml-auto">
            {busy ? <><span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white" />Simulating {n} requests…</> : `Run ${n} requests`}
          </Button>
        </div>
        {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      </Card>

      {result && <SimulationResult r={result} />}

      <Card title="Previous runs">
        {!past.data?.items.length ? <p className="text-sm text-ink-2">No simulations yet.</p> : (
          <ul className="divide-y divide-white/5 text-sm">
            {past.data.items.map((it) => {
              const s = it.summary as SimulationSummary;
              return (
                <li key={it.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <button className="text-left text-ink hover:text-accent" onClick={() => setResult(s)}>
                    {s.num_requests} requests · seed {s.seed} <span className="text-ink-2">· {timeAgo(it.created_at)}</span>
                  </button>
                  <span className="tabular text-xs text-ink-2">
                    quality {s.avg_quality.toFixed(3)} · cost {fmtUsd(s.total_cost)} · p95 {fmtMs(s.p95_latency_ms)} · saved {fmtPct(s.cost_saved_pct)}
                    {s.failure_injection && <> · <Tag tone="warn">outage: {s.failure_injection.model}</Tag></>}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}

function SimulationResult({ r }: { r: SimulationSummary }) {
  const first = r.timeline[0];
  const last = r.timeline[r.timeline.length - 1];
  return (
    <div className="space-y-4 fade-in">
      <div className="flex flex-wrap items-center gap-2 text-sm text-ink-2">
        <Tag tone="info">{r.simulation_id}</Tag>{fmtInt(r.num_requests)} requests · seed {r.seed} · {r.wall_time_s}s wall time
        {!r.recorded && <Tag>not recorded</Tag>}
        {r.failure_injection && <Tag tone="warn">outage injected on {r.failure_injection.model}</Tag>}
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Average quality" value={r.avg_quality.toFixed(3)}
          hint={first && last ? `${first.avg_quality.toFixed(3)} first window → ${last.avg_quality.toFixed(3)} last` : undefined}
          tone={first && last && last.avg_quality > first.avg_quality ? "good" : undefined} />
        <StatTile label="Total cost" value={fmtUsd(r.total_cost)} hint={`${fmtPct(r.cost_saved_pct)} saved vs premium baseline`} tone="good" />
        <StatTile label="Latency avg / p95" value={fmtMs(r.avg_latency_ms)} hint={`p95 ${fmtMs(r.p95_latency_ms)} · p99 ${fmtMs(r.p99_latency_ms)}`} />
        <StatTile label="Success / fallback" value={fmtPct(r.success_rate)} hint={`${fmtPct(r.fallback_rate)} fallback · ${fmtPct(r.exploration_rate)} exploration`} />
      </div>
      <TimelineGrid timeline={r.timeline} />
      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-2" title="Model utilization"><DistributionChart data={r.model_distribution} /></Card>
        <Card className="lg:col-span-3" title="Routing shift during this run" subtitle="Dominant model per task, first vs last 25% of requests">
          <ShiftTable rows={r.routing_shift} />
        </Card>
      </div>
    </div>
  );
}
