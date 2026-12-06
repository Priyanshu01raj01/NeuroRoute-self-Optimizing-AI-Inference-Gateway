import { useState } from "react";
import { FrontierChart } from "../charts/Charts";
import { Button, Card, Empty, ErrorBox, Segmented, Tag } from "../components/ui";
import { usePolling } from "../hooks/usePolling";
import { modelColor } from "../lib/colors";
import { fmtMs, fmtPct, fmtRelChange, fmtUsd, timeAgo } from "../lib/format";
import { api } from "../services/api";
import type { BenchmarkResult } from "../types";

const METRICS: { key: string; label: string; fmt: (v: number) => string }[] = [
  { key: "avg_quality", label: "Average quality", fmt: (v) => v.toFixed(3) },
  { key: "total_cost", label: "Total cost", fmt: fmtUsd },
  { key: "avg_latency_ms", label: "Average latency", fmt: fmtMs },
  { key: "p95_latency_ms", label: "P95 latency", fmt: fmtMs },
  { key: "success_rate", label: "Success rate", fmt: (v) => fmtPct(v) },
  { key: "fallback_rate", label: "Fallback rate", fmt: (v) => fmtPct(v) },
];

export default function Benchmark() {
  const [n, setN] = useState(500);
  const [staticModel, setStaticModel] = useState("NeuroReason");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BenchmarkResult | null>(null);
  const models = usePolling(() => api.models(), 10000);
  const past = usePolling(() => api.results("benchmark"), 10000);

  const run = async () => {
    setBusy(true); setError(null);
    try { setResult(await api.benchmark({ num_requests: n, static_model: staticModel })); void past.refresh(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Static vs adaptive benchmark</h1>
        <p className="text-sm text-ink-2">The same generated workload runs through NeuroRoute (starting cold, learning as it goes) and through static
          routing to each single model. Every strategy gets isolated state. Results are computed, never hard-coded.</p>
      </div>
      <Card title="Run benchmark">
        <div className="flex flex-wrap items-end gap-4">
          <div><div className="mb-1 text-xs text-ink-2">Requests</div>
            <Segmented label="Number of requests" value={n} onChange={setN} options={[100, 500, 1000].map((v) => ({ value: v, label: String(v) }))} /></div>
          <label className="text-xs text-ink-2"><div className="mb-1">Headline static model</div>
            <select value={staticModel} onChange={(e) => setStaticModel(e.target.value)} className="rounded-lg border border-white/15 bg-black/40 px-2 py-1.5 text-sm text-ink">
              {(models.data?.models ?? [{ model_id: "NeuroReason" }]).map((m) => <option key={m.model_id} value={m.model_id}>{m.model_id}</option>)}
            </select></label>
          <Button onClick={run} disabled={busy} className="ml-auto">
            {busy ? <><span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white" />Benchmarking…</> : "Run benchmark"}
          </Button>
        </div>
        {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      </Card>
      {result ? <BenchmarkView r={result} /> : (
        past.data?.items.length ? (
          <Card title="Previous benchmarks">
            <ul className="divide-y divide-white/5 text-sm">
              {past.data.items.map((it) => {
                const b = it.summary as BenchmarkResult;
                return (
                  <li key={it.id} className="py-2">
                    <button className="text-left text-ink hover:text-accent" onClick={() => setResult(b)}>
                      {b.num_requests} requests · adaptive vs static {b.static_model} · seed {b.seed} <span className="text-ink-2">· {timeAgo(it.created_at)}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </Card>
        ) : <Empty>Run a benchmark to compare strategies.</Empty>
      )}
    </div>
  );
}

function BenchmarkView({ r }: { r: BenchmarkResult }) {
  const labels = Object.keys(r.results);
  const pretty = (l: string) => (l === "adaptive" ? "NeuroRoute adaptive" : `Static ${l.split(":")[1]}`);
  const color = (l: string) => (l === "adaptive" ? "#efefef" : modelColor(l.split(":")[1]));
  const a = r.results.adaptive;
  const st = r.results[`static:${r.static_model}`];
  return (
    <div className="space-y-4 fade-in">
      <div className="text-sm text-ink-2"><Tag tone="info">{r.benchmark_id}</Tag> {r.num_requests} requests · seed {r.seed} · {r.wall_time_s}s</div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {METRICS.map((m) => {
          const d = r.comparison[m.key];
          if (!d) return null;
          const neutral = d.adaptive === d.static;
          return (
            <div key={m.key} className="rounded-xl border border-white/10 bg-surface px-4 py-3">
              <div className="text-xs text-ink-2">{m.label}</div>
              <div className="mt-1 text-lg font-semibold tabular">{m.fmt(d.adaptive)}</div>
              <div className="text-xs tabular text-ink-2">static {r.static_model}: {m.fmt(d.static)}</div>
              {!neutral && (
                <div className={`mt-0.5 text-xs tabular ${d.adaptive_better ? "text-good-text" : "text-serious"}`}>
                  {d.adaptive_better ? "▲ better" : "▼ worse"} · {fmtRelChange(d.relative_change)}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="text-sm text-ink">
        Against always using <b>{r.static_model}</b>, NeuroRoute delivered {(a.avg_quality / st.avg_quality * 100).toFixed(0)}% of its quality
        at {(a.total_cost / st.total_cost * 100).toFixed(0)}% of its cost, with average latency {fmtMs(a.avg_latency_ms)} vs {fmtMs(st.avg_latency_ms)}.
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Quality vs cost" subtitle="Up and to the left is better. Each point is one strategy on the same workload.">
          <FrontierChart points={labels.map((l) => ({ label: pretty(l), cost: r.results[l].total_cost, quality: r.results[l].avg_quality, color: color(l) }))} />
        </Card>
        <Card title="All strategies">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-ink-2">
                <tr className="border-b border-white/10">
                  <th className="py-2 pr-3 font-medium">Strategy</th><th className="py-2 pr-3 text-right font-medium">Quality</th>
                  <th className="py-2 pr-3 text-right font-medium">Cost</th><th className="py-2 pr-3 text-right font-medium">Avg lat</th>
                  <th className="py-2 pr-3 text-right font-medium">P95</th><th className="py-2 pr-3 text-right font-medium">Success</th>
                  <th className="py-2 text-right font-medium">Models used</th>
                </tr>
              </thead>
              <tbody>
                {labels.map((l) => {
                  const s = r.results[l];
                  return (
                    <tr key={l} className={`border-b border-white/5 ${l === "adaptive" ? "bg-accent/5" : ""}`}>
                      <td className="py-2 pr-3"><span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: color(l) }} />{pretty(l)}</span></td>
                      <td className="py-2 pr-3 text-right tabular whitespace-nowrap">{s.avg_quality.toFixed(3)}</td>
                      <td className="py-2 pr-3 text-right tabular whitespace-nowrap">{fmtUsd(s.total_cost)}</td>
                      <td className="py-2 pr-3 text-right tabular whitespace-nowrap">{fmtMs(s.avg_latency_ms)}</td>
                      <td className="py-2 pr-3 text-right tabular whitespace-nowrap">{fmtMs(s.p95_latency_ms)}</td>
                      <td className="py-2 pr-3 text-right tabular whitespace-nowrap">{fmtPct(s.success_rate)}</td>
                      <td className="py-2 text-right tabular whitespace-nowrap">{Object.keys(s.model_distribution).length}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="mt-3 text-xs text-ink-2">
            Adaptive utilization: {Object.entries(a.model_distribution).sort((x, y) => y[1] - x[1]).map(([m, c]) => `${m} ${fmtPct(c / a.total_requests, 0)}`).join(" · ")}
          </div>
        </Card>
      </div>
    </div>
  );
}
