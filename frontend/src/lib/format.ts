export const fmtPct = (x: number | null | undefined, digits = 1) =>
  x == null || Number.isNaN(x) ? "—" : `${(x * 100).toFixed(digits)}%`;

export const fmtMs = (x: number | null | undefined) => {
  if (x == null || Number.isNaN(x)) return "—";
  return x >= 1000 ? `${(x / 1000).toFixed(2)} s` : `${Math.round(x)} ms`;
};

/** USD with precision that adapts to tiny per-request amounts. */
export const fmtUsd = (x: number | null | undefined) => {
  if (x == null || Number.isNaN(x)) return "—";
  const a = Math.abs(x);
  const sign = x < 0 ? "-" : "";
  if (a === 0) return "$0";
  if (a >= 100) return `${sign}$${a.toFixed(0)}`;
  if (a >= 1) return `${sign}$${a.toFixed(2)}`;
  if (a >= 0.01) return `${sign}$${a.toFixed(3)}`;
  if (a >= 0.0001) return `${sign}$${a.toFixed(5)}`;
  return `${sign}$${a.toExponential(1)}`;
};

export const fmtNum = (x: number | null | undefined, digits = 2) =>
  x == null || Number.isNaN(x) ? "—" : x.toFixed(digits);

export const fmtInt = (x: number | null | undefined) => (x == null ? "—" : Math.round(x).toLocaleString("en-US"));

export const fmtRelChange = (rel: number) => `${rel > 0 ? "+" : ""}${(rel * 100).toFixed(1)}%`;

export const timeAgo = (epochSeconds: number, now = Date.now() / 1000) => {
  const d = Math.max(0, now - epochSeconds);
  if (d < 60) return `${Math.floor(d)}s ago`;
  if (d < 3600) return `${Math.floor(d / 60)}m ago`;
  if (d < 86400) return `${Math.floor(d / 3600)}h ago`;
  return `${Math.floor(d / 86400)}d ago`;
};

export const prettyTask = (t: string) => t.replace(/_/g, " ");
