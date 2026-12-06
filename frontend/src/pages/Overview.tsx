import { useState } from "react";
import { DistributionChart, LatencyScatter, Legend } from "../charts/Charts";
import { HistoryTable } from "../components/HistoryTable";
import { Card, Empty, ErrorBox, ModelChip, Segmented, Spinner, StatTile, Tag } from "../components/ui";
import { usePolling } from "../hooks/usePolling";
import { fmtInt, fmtMs, fmtPct, fmtUsd, timeAgo } from "../lib/format";
import { api } from "../services/api";

type Source = "all" | "live" | "simulation";

export default function Overview() {
  const [source, setSource] = useState<Source>("all");
  const src = source === "all" ? undefined : source;
  const metrics = usePolling(() => api.metrics(src), 3000, [source]);
  const history = usePolling(() => api.history(12, src), 3000, [source]);
  const events = usePolling(() => api.events(), 3000);
  const m = metrics.data;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Overview</h1>
          <p className="text-sm text-ink-2">Live telemetry from the routing engine. Refreshes every 3 seconds.</p>
        </div>
        <Segmented label="Traffic source" value={source} onChange={setSource}
          options={[{ value: "all", label: "All traffic" }, { value: "live", label: "Live" }, { value: "simulation", label: "Simulated" }]} />
      </div>

      {metrics.error && <ErrorBox message={metrics.error} onRetry={metrics.refresh} />}
      <EventsBanner data={events.data} />

      {!m ? <Spinner /> : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <StatTile label="Total requests" value={fmtInt(m.total_requests)} hint={`${fmtPct(m.exploration_rate)} exploration`} />
            <StatTile label="Requests / minute" value={fmtInt(m.requests_per_minute)} hint="live traffic, last 60 s" />
            <StatTile label="Average latency" value={fmtMs(m.avg_latency_ms)} hint={`p50 ${fmtMs(m.p50_latency_ms)}`} />
            <StatTile label="P95 latency" value={fmtMs(m.p95_latency_ms)} hint={`p99 ${fmtMs(m.p99_latency_ms)}`} />
            <StatTile label="Success rate" value={fmtPct(m.success_rate)} hint={`avg quality ${m.avg_quality ? m.avg_quality.toFixed(3) : "—"}`}
              tone={m.success_rate >= 0.99 ? "good" : m.total_requests ? "bad" : undefined} />
            <StatTile label="Fallback rate" value={fmtPct(m.fallback_rate)} hint="served by a backup model" />
            <StatTile label="Total cost" value={fmtUsd(m.total_cost)} hint={`${fmtUsd(m.avg_cost)} per request`} />
            <StatTile label="Estimated cost saved" value={fmtUsd(m.cost_saved)} tone={m.cost_saved > 0 ? "good" : undefined}
              hint={`${fmtPct(m.cost_saved_pct)} vs always ${m.baseline_model}`} />
          </div>

          {m.total_requests === 0 ? (
            <Empty>No traffic yet. Send a request from the Playground or run a simulation.</Empty>
          ) : (
            <div className="grid gap-4 lg:grid-cols-5">
              <Card className="lg:col-span-2" title="Routing distribution" subtitle="Successful requests served per model">
                <DistributionChart data={m.model_distribution} />
              </Card>
              <Card className="lg:col-span-3" title="Recent latency" subtitle={`Last ${m.latency_series.length} requests, by serving model`}
                action={<Legend models={Object.keys(m.model_distribution)} />}>
                <LatencyScatter data={m.latency_series} />
              </Card>
            </div>
          )}
        </>
      )}

      <Card title="Recent routing decisions" subtitle="Click a live request to see its full explanation">
        {history.error ? <ErrorBox message={history.error} /> : !history.data ? <Spinner /> :
          history.data.items.length ? <HistoryTable items={history.data.items} compact /> : <Empty>No routing decisions yet.</Empty>}
      </Card>
    </div>
  );
}

function EventsBanner({ data }: { data: Awaited<ReturnType<typeof api.events>> | null }) {
  if (!data || (!data.degraded_models.length && !data.events.length)) return null;
  const recent = data.events.filter((e) => e.source === "live").slice(0, 3);
  return (
    <Card title={<span className="flex items-center gap-2"><span className="text-warning" aria-hidden>▲</span>Reliability events</span>}
      subtitle="Failures, fallbacks and circuit-breaker state" className="border-warning/40">
      <div className="space-y-2 text-sm">
        {data.degraded_models.map((d) => (
          <div key={d.model_id} className="flex flex-wrap items-center gap-2">
            <ModelChip id={d.model_id} />
            <Tag tone={d.circuit_state === "open" ? "bad" : "warn"}>circuit {d.circuit_state.replace("_", "-")}</Tag>
            <span className="text-ink-2">health {d.health_score.toFixed(2)} · {d.recent_failures} recent failures{d.last_error ? ` · ${d.last_error}` : ""}</span>
          </div>
        ))}
        {recent.map((e) => (
          <div key={e.request_id} className="flex flex-wrap items-center gap-2 text-ink-2">
            <span>{timeAgo(e.created_at)}</span>
            <ModelChip id={e.initial_model} muted />
            <span>{e.success ? "failed →" : "failed"}</span>
            {e.success && <><ModelChip id={e.selected_model} /><Tag tone="good">served</Tag></>}
            <span className="truncate">“{e.prompt}”</span>
          </div>
        ))}
      </div>
    </Card>
  );
}
