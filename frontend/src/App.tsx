import { useEffect, useState } from "react";
import { usePolling } from "./hooks/usePolling";
import Benchmark from "./pages/Benchmark";
import Models from "./pages/Models";
import Optimization from "./pages/Optimization";
import Overview from "./pages/Overview";
import Playground from "./pages/Playground";
import Simulation from "./pages/Simulation";
import { api } from "./services/api";

const PAGES = [
  { id: "overview", label: "Overview", icon: "◧", el: <Overview /> },
  { id: "playground", label: "Playground", icon: "▶", el: <Playground /> },
  { id: "models", label: "Model health", icon: "◉", el: <Models /> },
  { id: "optimization", label: "Optimization", icon: "↗", el: <Optimization /> },
  { id: "simulation", label: "Simulation", icon: "⟳", el: <Simulation /> },
  { id: "benchmark", label: "A/B benchmark", icon: "⇄", el: <Benchmark /> },
] as const;

type PageId = (typeof PAGES)[number]["id"];
const fromHash = (): PageId => (PAGES.find((p) => `#${p.id}` === window.location.hash)?.id ?? "overview");

export default function App() {
  const [page, setPage] = useState<PageId>(fromHash);
  const health = usePolling(() => api.models().then((r) => r.models), 5000);
  useEffect(() => {
    const on = () => setPage(fromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  const healthy = health.data?.filter((m) => m.enabled && m.failure_mode === "none" && m.health.circuit_state === "closed").length ?? 0;
  const total = health.data?.length ?? 0;
  const status = health.error ? { c: "#dc3c3d", t: "API unreachable" } : !health.data ? { c: "#9c9c9c", t: "Connecting…" }
    : healthy === total ? { c: "#0aac23", t: `${healthy}/${total} models healthy` } : { c: "#fbb315", t: `${healthy}/${total} models healthy` };

  const reset = async () => {
    if (!window.confirm("Clear all telemetry, learned state and failure injections?")) return;
    await api.reset();
    window.location.reload();
  };

  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <aside className="border-b border-white/10 bg-[#111] md:w-56 md:shrink-0 md:border-b-0 md:border-r">
        <div className="flex items-center gap-2 px-4 py-4">
          <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden><circle cx="16" cy="16" r="14" fill="#338ced" /><path d="M9 20l5-8 4 6 5-8" stroke="white" strokeWidth="2.5" fill="none" strokeLinecap="round" /></svg>
          <div>
            <div className="text-sm font-semibold leading-tight">NeuroRoute</div>
            <div className="text-[11px] text-ink-2">Inference gateway</div>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-2 pb-2 md:flex-col md:pb-0">
          {PAGES.map((p) => (
            <a key={p.id} href={`#${p.id}`}
              className={`flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm transition-colors ${page === p.id ? "bg-white/10 text-ink" : "text-ink-2 hover:bg-white/5 hover:text-ink"}`}>
              <span className="w-4 text-center" aria-hidden>{p.icon}</span>{p.label}
            </a>
          ))}
        </nav>
        <div className="hidden px-4 py-4 text-xs text-ink-2 md:block">
          <div className="flex items-center gap-2"><span className="h-2 w-2 rounded-full" style={{ background: status.c }} />{status.t}</div>
          <button onClick={reset} className="mt-3 text-ink-2 underline-offset-2 hover:text-ink hover:underline">Reset demo data</button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-4 py-5 md:px-8">
        <div className="mx-auto max-w-7xl">{PAGES.find((p) => p.id === page)!.el}</div>
      </main>
    </div>
  );
}
