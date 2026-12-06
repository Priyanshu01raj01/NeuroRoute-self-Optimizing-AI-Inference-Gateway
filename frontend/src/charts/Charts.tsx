import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart,
  Tooltip, XAxis, YAxis, ZAxis,
} from "recharts";
import { CHART, modelColor } from "../lib/colors";
import { fmtMs } from "../lib/format";
import type { TimelineWindow } from "../types";
import { TooltipBox } from "./ChartTooltip";

const axis = { stroke: CHART.axis, tick: { fill: CHART.ink2, fontSize: 11 }, tickLine: false } as const;

/** Horizontal bars: share of successful requests served by each model. */
export function DistributionChart({ data }: { data: Record<string, number> }) {
  const total = Object.values(data).reduce((a, b) => a + b, 0) || 1;
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1]).map(([model, count]) => ({ model, count, share: count / total }));
  return (
    <div style={{ height: Math.max(120, rows.length * 40) }}>
      <ResponsiveContainer>
        <BarChart data={rows} layout="vertical" margin={{ left: 8, right: 56, top: 4, bottom: 4 }} barCategoryGap={8}>
          <XAxis type="number" hide domain={[0, "dataMax"]} />
          <YAxis type="category" dataKey="model" width={110} {...axis} axisLine={false} />
          <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }}
            content={({ active, payload }) => active && payload?.length ? (
              <TooltipBox title={payload[0].payload.model} rows={[
                { label: "Requests", value: payload[0].payload.count },
                { label: "Share", value: `${(payload[0].payload.share * 100).toFixed(1)}%` },
              ]} />) : null} />
          <Bar dataKey="count" radius={[0, 4, 4, 0]} isAnimationActive={false}
            label={{ position: "right", fill: CHART.ink2, fontSize: 11, formatter: (v: unknown) => `${((Number(v) / total) * 100).toFixed(0)}%` }}>
            {rows.map((r) => <Cell key={r.model} fill={modelColor(r.model)} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Recent request latencies, one dot per request, coloured by serving model. */
export function LatencyScatter({ data }: { data: { i: number; latency_ms: number; model: string; success: boolean }[] }) {
  const models = Array.from(new Set(data.map((d) => d.model)));
  return (
    <div className="h-56">
      <ResponsiveContainer>
        <ScatterChart margin={{ left: 0, right: 12, top: 8, bottom: 0 }}>
          <CartesianGrid stroke={CHART.grid} vertical={false} />
          <XAxis type="number" dataKey="i" name="request" {...axis} domain={["dataMin", "dataMax"]} />
          <YAxis type="number" dataKey="latency_ms" {...axis} width={52} tickFormatter={(v) => fmtMs(v)} />
          <ZAxis range={[28, 28]} />
          <Tooltip cursor={{ stroke: CHART.axis }}
            content={({ active, payload }) => active && payload?.length ? (
              <TooltipBox title={`Request #${payload[0].payload.i}`} rows={[
                { label: payload[0].payload.model, value: fmtMs(payload[0].payload.latency_ms), color: modelColor(payload[0].payload.model) },
              ]} />) : null} />
          {models.map((m) => (
            <Scatter key={m} name={m} data={data.filter((d) => d.model === m)} fill={modelColor(m)} isAnimationActive={false} />
          ))}
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}

/** A single measure over sequential windows of requests (small multiple: one measure per chart). */
export function TimelineChart({ data, dataKey, format, color = "#338ced", label }: {
  data: TimelineWindow[]; dataKey: keyof TimelineWindow; format: (v: number) => string; color?: string; label: string;
}) {
  return (
    <div className="h-40">
      <ResponsiveContainer>
        <LineChart data={data} margin={{ left: 0, right: 12, top: 8, bottom: 0 }}>
          <CartesianGrid stroke={CHART.grid} vertical={false} />
          <XAxis dataKey="end" {...axis} tickFormatter={(v) => `${v}`} />
          <YAxis {...axis} width={66} tickFormatter={(v) => format(v)} domain={["auto", "auto"]} />
          <Tooltip cursor={{ stroke: CHART.axis }}
            content={({ active, payload }) => active && payload?.length ? (
              <TooltipBox title={`Requests ${payload[0].payload.start}–${payload[0].payload.end}`}
                rows={[{ label, value: format(Number(payload[0].value)), color }]} />) : null} />
          <Line type="monotone" dataKey={dataKey as string} stroke={color} strokeWidth={2} dot={{ r: 3, fill: color, stroke: CHART.surface, strokeWidth: 2 }}
            activeDot={{ r: 5 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Stacked share of traffic per model across sequential windows — shows routing shifting as it learns. */
export function ModelShareChart({ data, models }: { data: TimelineWindow[]; models: string[] }) {
  const rows = data.map((w) => ({ end: w.end, start: w.start, ...Object.fromEntries(models.map((m) => [m, w.model_share[m] ?? 0])) }));
  return (
    <div className="h-56">
      <ResponsiveContainer>
        <AreaChart data={rows} margin={{ left: 0, right: 12, top: 8, bottom: 0 }}>
          <CartesianGrid stroke={CHART.grid} vertical={false} />
          <XAxis dataKey="end" {...axis} />
          <YAxis {...axis} width={44} domain={[0, 1]} tickFormatter={(v) => `${Math.round(v * 100)}%`} />
          <Tooltip cursor={{ stroke: CHART.axis }}
            content={({ active, payload }) => active && payload?.length ? (
              <TooltipBox title={`Requests ${payload[0].payload.start}–${payload[0].payload.end}`}
                rows={[...payload].reverse().map((p) => ({ label: String(p.dataKey), value: `${(Number(p.value) * 100).toFixed(0)}%`, color: modelColor(String(p.dataKey)) }))} />
            ) : null} />
          {models.map((m) => (
            <Area key={m} type="monotone" dataKey={m} stackId="1" stroke={CHART.surface} strokeWidth={2} fill={modelColor(m)} fillOpacity={0.9} isAnimationActive={false} />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Quality vs total cost for each strategy in a benchmark. */
export function FrontierChart({ points }: { points: { label: string; cost: number; quality: number; color: string }[] }) {
  return (
    <div>
      <div className="h-64">
      <ResponsiveContainer>
        <ScatterChart margin={{ left: 0, right: 24, top: 12, bottom: 8 }}>
          <CartesianGrid stroke={CHART.grid} />
          <XAxis type="number" dataKey="cost" name="Total cost" {...axis} tickFormatter={(v) => `$${Number(v).toFixed(1)}`}
            label={{ value: "Total cost (USD)", position: "insideBottom", offset: -4, fill: CHART.ink2, fontSize: 11 }} />
          <YAxis type="number" dataKey="quality" name="Quality" {...axis} width={44} domain={["auto", "auto"]} tickFormatter={(v) => Number(v).toFixed(2)} />
          <ZAxis range={[120, 120]} />
          <Tooltip content={({ active, payload }) => active && payload?.length ? (
            <TooltipBox title={payload[0].payload.label} rows={[
              { label: "Avg quality", value: Number(payload[0].payload.quality).toFixed(3) },
              { label: "Total cost", value: `$${Number(payload[0].payload.cost).toFixed(3)}` },
            ]} />) : null} />
          <Scatter data={points} isAnimationActive={false}>
            {points.map((p) => <Cell key={p.label} fill={p.color} stroke={CHART.surface} strokeWidth={2} />)}
          </Scatter>
        </ScatterChart>
      </ResponsiveContainer>
      </div>
      <div className="mt-1 flex flex-wrap justify-center gap-3 text-xs text-ink-2">
        {points.map((p) => (
          <span key={p.label} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: p.color }} />{p.label}</span>
        ))}
      </div>
    </div>
  );
}

export function Legend({ models }: { models: string[] }) {
  return (
    <div className="flex flex-wrap gap-3 text-xs text-ink-2">
      {models.map((m) => (
        <span key={m} className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: modelColor(m) }} />{m}
        </span>
      ))}
    </div>
  );
}
