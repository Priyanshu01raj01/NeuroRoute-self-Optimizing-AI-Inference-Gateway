import { useState } from "react";
import { api } from "../services/api";
import { fmtMs, fmtNum, fmtUsd, prettyTask, timeAgo } from "../lib/format";
import type { RoutingRecord } from "../types";
import { AttemptTrail, CandidateTable, Reasons } from "./Explanation";
import { ModelChip, Tag } from "./ui";

export function HistoryTable({ items, compact = false }: { items: RoutingRecord[]; compact?: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const [detail, setDetail] = useState<RoutingRecord | null>(null);

  const toggle = async (r: RoutingRecord) => {
    if (open === r.request_id) { setOpen(null); return; }
    setOpen(r.request_id);
    setDetail(null);
    if (r.source === "live") {
      try { setDetail(await api.routing(r.request_id)); } catch { /* detail optional */ }
    }
  };

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-ink-2">
          <tr className="border-b border-white/10">
            <th className="py-2 pr-3 font-medium">Request</th>
            <th className="py-2 pr-3 font-medium">Task</th>
            <th className="py-2 pr-3 font-medium">Complexity</th>
            <th className="py-2 pr-3 font-medium">Model</th>
            <th className="py-2 pr-3 text-right font-medium">Score</th>
            <th className="py-2 pr-3 text-right font-medium">Latency</th>
            <th className="py-2 pr-3 text-right font-medium">Cost</th>
            {!compact && <th className="py-2 pr-3 text-right font-medium">Quality</th>}
            <th className="py-2 font-medium">Flags</th>
          </tr>
        </thead>
        <tbody>
          {items.map((r) => (
            <FragmentRow key={r.request_id} r={r} compact={compact} isOpen={open === r.request_id} detail={detail} onToggle={() => toggle(r)} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function FragmentRow({ r, compact, isOpen, detail, onToggle }: { r: RoutingRecord; compact: boolean; isOpen: boolean; detail: RoutingRecord | null; onToggle: () => void }) {
  const exp = detail?.request_id === r.request_id ? detail.explanation : null;
  return (
    <>
      <tr className="cursor-pointer border-b border-white/5 hover:bg-white/[0.03]" onClick={onToggle}>
        <td className="max-w-64 py-2 pr-3">
          <div className="truncate text-ink" title={r.prompt}>{r.prompt}</div>
          <div className="text-[11px] text-ink-2">{r.source} · {timeAgo(r.created_at)}</div>
        </td>
        <td className="py-2 pr-3 text-ink-2">{prettyTask(r.task_type)}</td>
        <td className="py-2 pr-3 tabular text-ink-2">{fmtNum(r.complexity)}</td>
        <td className="py-2 pr-3"><ModelChip id={r.selected_model} /></td>
        <td className="py-2 pr-3 text-right tabular">{fmtNum(r.score, 3)}</td>
        <td className="py-2 pr-3 text-right tabular">{fmtMs(r.latency_ms)}</td>
        <td className="py-2 pr-3 text-right tabular">{fmtUsd(r.actual_cost)}</td>
        {!compact && <td className="py-2 pr-3 text-right tabular">{fmtNum(r.quality)}</td>}
        <td className="py-2">
          <div className="flex flex-wrap gap-1">
            {r.fallback_used && <Tag tone="warn">fallback from {r.initial_model}</Tag>}
            {!r.success && <Tag tone="bad">failed</Tag>}
            {r.exploration && <Tag>explore</Tag>}
          </div>
        </td>
      </tr>
      {isOpen && (
        <tr className="border-b border-white/5 bg-black/20">
          <td colSpan={compact ? 8 : 9} className="px-3 py-3">
            {r.source !== "live" ? (
              <p className="text-xs text-ink-2">Simulated request (compact record). Initial choice {r.initial_model}, {r.attempts} attempt(s){r.error ? `, error: ${r.error}` : ""}.</p>
            ) : exp ? (
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="space-y-3"><Reasons exp={exp} /><AttemptTrail exp={exp} /></div>
                <CandidateTable exp={exp} />
              </div>
            ) : (
              <p className="text-xs text-ink-2">Loading explanation…</p>
            )}
          </td>
        </tr>
      )}
    </>
  );
}
