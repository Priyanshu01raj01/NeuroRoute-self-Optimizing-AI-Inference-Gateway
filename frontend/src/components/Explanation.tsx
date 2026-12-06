import { modelColor } from "../lib/colors";
import { fmtMs, fmtNum, fmtUsd, prettyTask } from "../lib/format";
import type { RoutingExplanation } from "../types";
import { Meter, ModelChip, Tag } from "./ui";

const FACTOR_LABEL: Record<string, string> = { quality: "Quality", reliability: "Reliability", latency: "Latency", cost: "Cost", health: "Health" };

export function AnalysisGrid({ exp }: { exp: RoutingExplanation }) {
  const a = exp.analysis;
  const rows: [string, number][] = [
    ["Complexity", a.complexity], ["Reasoning", a.reasoning_requirement], ["Coding", a.coding_requirement],
    ["Quality need", a.quality_requirement], ["Latency sensitivity", a.latency_sensitivity], ["Cost sensitivity", a.cost_sensitivity],
  ];
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
        <Tag tone="info">task: {prettyTask(a.task_type)}</Tag>
        <Tag>mode: {exp.mode}</Tag>
        <Tag>~{a.context_size} input tokens</Tag>
        <Tag>~{a.expected_output_tokens} output tokens</Tag>
        {exp.exploration && <Tag tone="warn">exploration</Tag>}
      </div>
      <div className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3">
        {rows.map(([k, v]) => (
          <div key={k}>
            <div className="flex justify-between text-xs"><span className="text-ink-2">{k}</span><span className="tabular text-ink">{fmtNum(v)}</span></div>
            <Meter value={v} />
          </div>
        ))}
      </div>
      {a.signals.length > 0 && <p className="mt-3 text-xs text-ink-2">Signals: {a.signals.join(" · ")}</p>}
    </div>
  );
}

export function CandidateTable({ exp }: { exp: RoutingExplanation }) {
  const max = Math.max(...exp.candidates.map((c) => c.score), 0.0001);
  return (
    <div className="space-y-2">
      {exp.candidates.map((c) => {
        const selected = c.model_id === exp.selected;
        const pen = (c.penalties.latency_budget ?? 0) + (c.penalties.cost_budget ?? 0);
        return (
          <div key={c.model_id} className={`rounded-lg border px-3 py-2 ${selected ? "border-accent/70 bg-accent/5" : "border-white/10"} ${!c.eligible ? "opacity-60" : ""}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm">
                <ModelChip id={c.model_id} />
                {selected && <Tag tone="info">selected</Tag>}
                {c.model_id === exp.initial_choice && !selected && <Tag tone="bad">first choice · failed</Tag>}
                {!c.eligible && <Tag tone="bad">{c.excluded_reason}</Tag>}
              </div>
              <span className="tabular text-sm font-semibold text-ink">{fmtNum(c.score, 3)}</span>
            </div>
            <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
              <div className="h-full rounded-full transition-all duration-500" style={{ width: `${Math.max(0, c.score / max) * 100}%`, background: modelColor(c.model_id) }} />
            </div>
            <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-0.5 text-[11px] text-ink-2 sm:grid-cols-4">
              {Object.entries(c.factors).map(([k, v]) => (
                <span key={k} className="flex justify-between gap-2">
                  <span>{FACTOR_LABEL[k] ?? k} <span className="text-ink-2/70">×{fmtNum(exp.weights[k] ?? 0)}</span></span>
                  <span className="tabular text-ink">{fmtNum(v)}</span>
                </span>
              ))}
              <span className="flex justify-between gap-2"><span>Budget penalty</span><span className={`tabular ${pen > 0 ? "text-serious" : "text-ink"}`}>{pen > 0 ? `−${fmtNum(pen)}` : "0"}</span></span>
              <span className="flex justify-between gap-2"><span>Exploration bonus</span><span className="tabular text-ink">+{fmtNum(c.uncertainty_bonus, 3)}</span></span>
              <span className="flex justify-between gap-2"><span>Exp. quality</span><span className="tabular text-ink">{fmtNum(c.expected_quality)}</span></span>
              <span className="flex justify-between gap-2"><span>Exp. latency</span><span className="tabular text-ink">{fmtMs(c.expected_latency_ms)}</span></span>
              <span className="flex justify-between gap-2"><span>Est. cost</span><span className="tabular text-ink">{fmtUsd(c.estimated_cost)}</span></span>
              <span className="flex justify-between gap-2"><span>Learned from</span><span className="tabular text-ink">{c.learned_observations} obs</span></span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function AttemptTrail({ exp }: { exp: RoutingExplanation }) {
  if (!exp.attempts.length) return null;
  return (
    <ol className="flex flex-wrap items-center gap-2 text-xs">
      {exp.attempts.map((a, i) => (
        <li key={i} className="flex items-center gap-2">
          {i > 0 && <span className="text-ink-2">→</span>}
          <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 ${a.success ? "border-good/60" : "border-critical/70"}`}>
            <span style={{ color: a.success ? "#0aac23" : "#dc3c3d" }} aria-hidden>{a.success ? "✓" : "✕"}</span>
            <ModelChip id={a.model_id} />
            <span className="text-ink-2">#{a.attempt} · {fmtMs(a.latency_ms)}</span>
            {a.error && <span className="text-ink-2">· {a.error}</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

export function Reasons({ exp }: { exp: RoutingExplanation }) {
  return (
    <ul className="space-y-1 text-sm">
      {exp.reasons.map((r, i) => (
        <li key={i} className="flex gap-2 text-ink"><span className="text-accent" aria-hidden>›</span>{r}</li>
      ))}
    </ul>
  );
}
