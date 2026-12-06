import type { ReactNode } from "react";
import { modelColor, STATUS } from "../lib/colors";

export function Card({ title, subtitle, action, children, className = "" }: {
  title?: ReactNode; subtitle?: ReactNode; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`rounded-xl border border-white/10 bg-surface p-4 fade-in ${className}`}>
      {(title || action) && (
        <header className="mb-3 flex items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-ink-2">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  );
}

export function StatTile({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "good" | "bad" }) {
  return (
    <div className="rounded-xl border border-white/10 bg-surface px-4 py-3 fade-in">
      <div className="text-xs text-ink-2">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular text-ink">{value}</div>
      {hint && <div className={`mt-0.5 text-xs tabular ${tone === "good" ? "text-good-text" : tone === "bad" ? "text-serious" : "text-ink-2"}`}>{hint}</div>}
    </div>
  );
}

export function ModelChip({ id, muted = false }: { id: string; muted?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap ${muted ? "text-ink-2" : "text-ink"}`}>
      <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: id === "none" ? "#6b6b6b" : modelColor(id) }} aria-hidden />
      {id}
    </span>
  );
}

const STATE_STYLE: Record<string, { color: string; label: string; icon: string }> = {
  healthy: { color: STATUS.good, label: "Healthy", icon: "●" },
  degraded: { color: STATUS.warning, label: "Degraded", icon: "▲" },
  half_open: { color: STATUS.serious, label: "Recovering", icon: "◐" },
  open: { color: STATUS.critical, label: "Circuit open", icon: "✕" },
  disabled: { color: "#6b6b6b", label: "Disabled", icon: "○" },
};

export function StatusPill({ state }: { state: keyof typeof STATE_STYLE }) {
  const s = STATE_STYLE[state];
  return (
    <span className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium text-ink" style={{ borderColor: s.color }}>
      <span style={{ color: s.color }} aria-hidden>{s.icon}</span>
      {s.label}
    </span>
  );
}

export function Tag({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "warn" | "bad" | "info" | "good" }) {
  const border = { neutral: "border-white/15", warn: "border-warning/70", bad: "border-critical/80", info: "border-accent/70", good: "border-good/70" }[tone];
  return <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-medium text-ink ${border}`}>{children}</span>;
}

export function Meter({ value, color = "#338ced", label }: { value: number; color?: string; label?: string }) {
  const v = Math.max(0, Math.min(1, value));
  return (
    <div className="flex w-full min-w-12 items-center gap-2" title={label}>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
        <div className="h-full rounded-full transition-all duration-500" style={{ width: `${v * 100}%`, background: color }} />
      </div>
    </div>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-6 text-sm text-ink-2" role="status">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/20 border-t-accent" />
      {label}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border border-critical/60 bg-critical/10 px-3 py-2 text-sm text-ink" role="alert">
      <span><span className="mr-1 text-critical">✕</span>{message}</span>
      {onRetry && <button onClick={onRetry} className="rounded border border-white/20 px-2 py-0.5 text-xs hover:bg-white/10">Retry</button>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-white/15 px-4 py-8 text-center text-sm text-ink-2">{children}</div>;
}

export function Button({ children, onClick, disabled, variant = "primary", type = "button", className = "" }: {
  children: ReactNode; onClick?: () => void; disabled?: boolean; variant?: "primary" | "ghost" | "danger"; type?: "button" | "submit"; className?: string;
}) {
  const v = {
    primary: "bg-accent text-white hover:bg-[#257de0] disabled:bg-accent/40",
    ghost: "border border-white/15 text-ink hover:bg-white/5 disabled:opacity-40",
    danger: "border border-critical/70 text-ink hover:bg-critical/15 disabled:opacity-40",
  }[variant];
  return (
    <button type={type} onClick={onClick} disabled={disabled}
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors disabled:cursor-not-allowed ${v} ${className}`}>
      {children}
    </button>
  );
}

export function Segmented<T extends string | number>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg border border-white/15 p-0.5">
      {options.map((o) => (
        <button key={String(o.value)} role="radio" aria-checked={o.value === value} onClick={() => onChange(o.value)}
          className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${o.value === value ? "bg-white/15 text-ink" : "text-ink-2 hover:text-ink"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
