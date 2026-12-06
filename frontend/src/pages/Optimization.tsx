import { ShiftTable, TimelineGrid } from "../components/LearningViews";
import { Card, Empty, ErrorBox, ModelChip, Spinner, StatTile } from "../components/ui";
import { usePolling } from "../hooks/usePolling";
import { fmtInt, fmtMs, fmtNum, fmtPct, fmtUsd, prettyTask } from "../lib/format";
import { api } from "../services/api";

export default function Optimization() {
  const opt = usePolling(() => api.optimization(), 4000);
  const o = opt.data;
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Adaptive optimization</h1>
        <p className="text-sm text-ink-2">What the router has learned from telemetry, and how its routing changed as a result.</p>
      </div>
      {opt.error && <ErrorBox message={opt.error} onRetry={opt.refresh} />}
      {!o ? <Spinner /> : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <StatTile label="Observations" value={fmtInt(o.total_observations)} hint="successful inferences learned from" />
            <StatTile label="Explorations" value={fmtInt(o.explorations)} hint="safe alternative picks" />
            <StatTile label="Exploration rate (simulation)" value={fmtPct(o.epsilon_simulation)} hint="epsilon, decays with experience" />
            <StatTile label="Exploration rate (live)" value={fmtPct(o.epsilon_live)} hint={`prior strength ${o.prior_strength} obs`} />
          </div>
          <Card title="How it learns">
            <p className="text-sm text-ink-2">
              {o.algorithm}. For each model and task type the optimizer tracks the gap between the quality it expected from the model’s
              advertised metadata and the quality it observed. The router adds a shrunk correction, <span className="font-mono text-ink">n / (n + {o.prior_strength}) × gap</span>,
              so a few results barely move it and many results dominate. Reliability (decayed success counts) and latency (observed / advertised ratio)
              are learned the same way. Rarely tried pairs get a small exploration bonus.
            </p>
          </Card>
          <TimelineGrid timeline={o.timeline} />
          <Card title="Routing shift" subtitle="Dominant model per task in the first vs last 25% of all recorded requests">
            <ShiftTable rows={o.routing_shift} />
          </Card>
          <Card title="Learned model knowledge" subtitle="Advertised capability vs observed quality. The applied adjustment feeds directly into routing scores.">
            {!o.learned.length ? <Empty>No observations yet.</Empty> : (
              <div className="max-h-[28rem] overflow-auto">
                <table className="w-full text-left text-sm">
                  <thead className="sticky top-0 bg-surface text-xs text-ink-2">
                    <tr className="border-b border-white/10">
                      <th className="py-2 pr-3 font-medium">Task</th><th className="py-2 pr-3 font-medium">Model</th>
                      <th className="py-2 pr-3 text-right font-medium">Obs</th><th className="py-2 pr-3 text-right font-medium">Advertised</th>
                      <th className="py-2 pr-3 text-right font-medium">Observed quality</th><th className="py-2 pr-3 text-right font-medium">Adjustment</th>
                      <th className="py-2 pr-3 text-right font-medium">Avg cost</th><th className="py-2 text-right font-medium">Avg latency</th>
                    </tr>
                  </thead>
                  <tbody>
                    {o.learned.map((r) => (
                      <tr key={r.model_id + r.task_type} className="border-b border-white/5">
                        <td className="py-1.5 pr-3 text-ink-2">{prettyTask(r.task_type)}</td>
                        <td className="py-1.5 pr-3"><ModelChip id={r.model_id} /></td>
                        <td className="py-1.5 pr-3 text-right tabular">{r.observations}</td>
                        <td className="py-1.5 pr-3 text-right tabular">{fmtNum(r.advertised_capability)}</td>
                        <td className="py-1.5 pr-3 text-right tabular">{fmtNum(r.observed_quality, 3)}</td>
                        <td className={`py-1.5 pr-3 text-right tabular ${r.applied_adjustment < -0.02 ? "text-serious" : r.applied_adjustment > 0.02 ? "text-good-text" : ""}`}>
                          {r.applied_adjustment >= 0 ? "+" : ""}{fmtNum(r.applied_adjustment, 3)}
                        </td>
                        <td className="py-1.5 pr-3 text-right tabular">{fmtUsd(r.avg_cost)}</td>
                        <td className="py-1.5 text-right tabular">{fmtMs(r.avg_latency_ms)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
