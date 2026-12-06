import type { ReactNode } from "react";

export function TooltipBox({ title, rows }: { title?: ReactNode; rows: { label: ReactNode; value: ReactNode; color?: string }[] }) {
  return (
    <div className="min-w-36 rounded-lg border border-white/15 bg-[#111] px-3 py-2 text-xs shadow-xl">
      {title && <div className="mb-1 font-medium text-ink">{title}</div>}
      {rows.map((r, i) => (
        <div key={i} className="flex items-center justify-between gap-4 text-ink-2">
          <span className="inline-flex items-center gap-1.5">
            {r.color && <span className="h-2 w-2 rounded-full" style={{ background: r.color }} />}
            {r.label}
          </span>
          <span className="tabular text-ink">{r.value}</span>
        </div>
      ))}
    </div>
  );
}
