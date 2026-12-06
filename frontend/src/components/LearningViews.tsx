import { Legend, ModelShareChart, TimelineChart } from "../charts/Charts";
import { fmtMs, fmtNum, fmtUsd, prettyTask } from "../lib/format";
import type { RoutingShift, TimelineWindow } from "../types";
import { Card, Empty, ModelChip, Tag } from "./ui";

export function TimelineGrid({ timeline }: { timeline: TimelineWindow[] }) {
  if (timeline.length < 2) return <Empty>Not enough data yet. Run a simulation to see performance over time.</Empty>;
  const models = Array.from(new Set(timeline.flatMap((w) => Object.keys(w.model_share))));
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Average quality" subtitle="Per window of sequential requests"><TimelineChart data={timeline} dataKey="avg_quality" label="Avg quality" format={(v) => v.toFixed(3)} color="#00a888" /></Card>
      <Card title="Average cost per request"><TimelineChart data={timeline} dataKey="avg_cost" label="Avg cost" format={(v) => fmtUsd(v)} color="#e76624" /></Card>
      <Card title="Average latency"><TimelineChart data={timeline} dataKey="avg_latency_ms" label="Avg latency" format={(v) => fmtMs(v)} color="#338ced" /></Card>
      <Card title="Model share of traffic" subtitle="How routing shifts as the optimizer learns" action={<Legend models={models} />}>
        <ModelShareChart data={timeline} models={models} />
      </Card>
    </div>
  );
}

export function ShiftTable({ rows }: { rows: RoutingShift[] }) {
  if (!rows.length) return <Empty>No routing history yet.</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-ink-2">
          <tr className="border-b border-white/10">
            <th className="py-2 pr-3 font-medium">Task</th><th className="py-2 pr-3 font-medium">Early top model</th>
            <th className="py-2 pr-3 font-medium">Late top model</th><th className="py-2 pr-3 text-right font-medium">Quality</th>
            <th className="py-2 pr-3 text-right font-medium">Cost / request</th><th className="py-2 text-right font-medium">Latency</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.task_type} className="border-b border-white/5">
              <td className="py-2 pr-3 text-ink-2">{prettyTask(r.task_type)}</td>
              <td className="py-2 pr-3">{r.early_top_model ? <ModelChip id={r.early_top_model} muted={r.changed} /> : "—"}</td>
              <td className="py-2 pr-3"><span className="flex items-center gap-2">{r.late_top_model ? <ModelChip id={r.late_top_model} /> : "—"}{r.changed && <Tag tone="info">shifted</Tag>}</span></td>
              <td className="py-2 pr-3 text-right tabular whitespace-nowrap">{fmtNum(r.early_quality, 3)} → {fmtNum(r.late_quality, 3)}</td>
              <td className="py-2 pr-3 text-right tabular whitespace-nowrap">{fmtUsd(r.early_cost)} → {fmtUsd(r.late_cost)}</td>
              <td className="py-2 text-right tabular whitespace-nowrap">{fmtMs(r.early_latency)} → {fmtMs(r.late_latency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
