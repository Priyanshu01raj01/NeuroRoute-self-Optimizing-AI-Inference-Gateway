// Validated categorical palette (dark-surface steps), assigned in fixed order by model,
// never by rank. A model keeps its colour regardless of which other models are shown.
export const SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
export const OTHER = "#6b6b6b";

const assigned = new Map<string, string>();
const DEFAULT_ORDER = ["NeuroFast", "NeuroBalanced", "NeuroReason", "NeuroCode"];
DEFAULT_ORDER.forEach((m, i) => assigned.set(m, SERIES[i]));

export function modelColor(modelId: string): string {
  const c = assigned.get(modelId);
  if (c) return c;
  if (assigned.size >= SERIES.length) return OTHER;
  const next = SERIES[assigned.size];
  assigned.set(modelId, next);
  return next;
}

export const STATUS = { good: "#0aac23", warning: "#fbb315", serious: "#f18a59", critical: "#dc3c3d" } as const;

export const CHART = { grid: "#303030", axis: "#474747", ink: "#efefef", ink2: "#9c9c9c", surface: "#191919" } as const;
