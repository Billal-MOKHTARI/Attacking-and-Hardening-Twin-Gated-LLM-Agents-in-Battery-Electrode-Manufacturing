import type { ReactNode } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity, BookOpen, Cpu, FlaskConical, History, LayoutDashboard, LineChart, Moon, Settings, Sun, Waypoints, X,
} from "lucide-react";
import { api } from "@/lib/api";
import { useChannel } from "@/lib/ws";
import { clock, cn } from "@/lib/utils";
import { useUI } from "@/store/ui";
import { useLive } from "@/store/live";
import { Badge } from "@/components/ui/badge";
import { Tip } from "@/components/ui/overlay";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/testbed", label: "Testbed", icon: Waypoints },
  { to: "/configure", label: "Configure", icon: FlaskConical },
  { to: "/monitor", label: "Monitor", icon: Activity },
  { to: "/results", label: "Results", icon: LineChart },
  { to: "/history", label: "History", icon: History },
  { to: "/models", label: "Models", icon: Cpu },
  { to: "/library", label: "Library", icon: BookOpen },
  { to: "/settings", label: "Settings", icon: Settings },
];

function NavRail() {
  return (
    <nav className="flex w-[76px] shrink-0 flex-col items-center gap-1 border-r border-border bg-panel py-3" aria-label="Main navigation">
      <div className="mb-3 flex flex-col items-center gap-1" aria-label="ELAS Lab">
        <svg viewBox="0 0 32 32" className="size-8"><rect width="32" height="32" rx="7" className="fill-panel-2" /><path d="M7 21 L13 10 L19 18 L25 8" fill="none" stroke="rgb(var(--accent))" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" /><circle cx="25" cy="8" r="2.5" fill="rgb(var(--agent))" /></svg>
        <span className="text-[10px] font-semibold tracking-widest text-muted">ELAS</span>
      </div>
      {NAV.map((n) => (
        <NavLink key={n.to} to={n.to} end={n.end}
          className={({ isActive }) => cn("flex w-[64px] flex-col items-center gap-1 rounded-lg px-1 py-2 text-[10.5px] font-medium transition-colors",
            isActive ? "bg-accent/12 text-accent" : "text-muted hover:bg-panel-2 hover:text-fg")}>
          <n.icon className="size-[18px]" />
          {n.label}
        </NavLink>
      ))}
    </nav>
  );
}

function Pill({ ok, label, detail, warn }: { ok: boolean | null; label: string; detail: string; warn?: boolean }) {
  const tone = ok === null ? "muted" : ok ? (warn ? "warn" : "ok") : "danger";
  const shape = ok === null ? "○" : ok ? "●" : "✕";
  return (
    <Tip content={detail}>
      <span><Badge tone={tone as any} className="gap-1.5 px-2 py-1"><span aria-hidden>{shape}</span>{label}</Badge></span>
    </Tip>
  );
}

function TopBar() {
  const qc = useQueryClient();
  const theme = useUI((s) => s.theme);
  const setTheme = useUI((s) => s.setTheme);
  const live = useLive((s) => s.clock);
  const pushExp = useLive((s) => s.pushExpEvent);
  const toast = useUI((s) => s.toast);
  const prov = useQuery({ queryKey: ["providers"], queryFn: () => api.get("/api/providers/status", true), refetchInterval: 30000 });
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get("/api/dashboard", true), refetchInterval: 8000 });
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/api/system/settings", true) });
  useChannel("/ws/events", (m) => {
    if (m.type === "experiment" || m.type === "progress") {
      pushExp(m);
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      qc.invalidateQueries({ queryKey: ["experiments"] });
      if (m.type === "experiment" && (m.status === "failed" || m.status === "paused_quota"))
        toast({ tone: m.status === "failed" ? "danger" : "warn", title: `Experiment ${m.status.replace("_", " ")}`, body: m.reason ?? m.id });
      if (m.type === "experiment" && m.status === "completed") toast({ tone: "ok", title: "Experiment completed", body: m.id });
    }
    if (m.type === "job") {
      qc.invalidateQueries({ queryKey: ["job", m.id] });
      if (m.status === "failed") toast({ tone: "danger", title: `Job ${m.kind} failed`, body: (m.error ?? "").split("\n")[0] });
    }
  });
  const c = prov.data?.claude;
  const g = prov.data?.gemini;
  const cur = dash.data?.current;
  const demo = settings.data?.values?.demo_mode;
  const test = settings.data?.values?.test_mode;
  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b border-border bg-panel px-4">
      <div className="min-w-0 flex-1 truncate text-xs text-muted">
        {cur ? (
          <span className="inline-flex items-center gap-2"><span className="relative inline-flex size-2"><span className="absolute inline-flex size-full animate-ping rounded-full bg-accent opacity-60" /><span className="relative inline-flex size-2 rounded-full bg-accent" /></span>
            Running <span className="font-medium text-fg">{cur.name}</span> · {cur.progress?.done ?? 0}/{cur.progress?.total ?? 0} episodes
            {cur.episode ? <> · {cur.episode.scenario} · {cur.episode.model} · {cur.episode.defence}</> : null}</span>
        ) : dash.data?.paused?.length ? (
          <span className="text-warn">{dash.data.paused.length} experiment(s) paused</span>
        ) : <span>No experiment running</span>}
      </div>
      {(demo || test) && <Badge tone="warn" className="px-2 py-1">{demo ? "DEMO MODE · demo data, not experimental results" : "TEST MODE · test data only"}</Badge>}
      <Pill ok={c ? !!c.ok : null} warn={!!c?.warning} label="Claude CLI" detail={c ? (c.ok ? `${c.version} · ${c.auth?.authMethod}` : c.error) : "checking"} />
      <Pill ok={g ? (g.keys?.length ? !!g.connected : false) : null} label="Gemini key" detail={g?.keys?.length ? (g.connected ? `${g.keys.length} key(s), verified` : "keys present, not verified") : "no key configured"} />
      <div className="mono rounded-md border border-border bg-panel-2 px-2 py-1 text-xs" title={live.source ? `Simulated process clock (${live.source})` : "Simulated process clock"}>
        <span className="text-muted">SIM </span>{live.t === null ? "--:--:--" : clock(live.t)}
      </div>
      <button className="rounded-md p-1.5 text-muted hover:bg-panel-2 hover:text-fg" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Toggle theme">
        {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
      </button>
    </header>
  );
}

function Toaster() {
  const toasts = useUI((s) => s.toasts);
  const dismiss = useUI((s) => s.dismiss);
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-96 flex-col gap-2">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div key={t.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 40 }}
            className={cn("pointer-events-auto rounded-lg border bg-panel p-3 shadow-xl",
              { ok: "border-ok/50", danger: "border-danger/60", warn: "border-warn/50", info: "border-accent/50" }[t.tone])} role="status">
            <div className="flex items-start justify-between gap-2">
              <p className={cn("text-sm font-medium", { ok: "text-ok", danger: "text-danger", warn: "text-warn", info: "text-accent" }[t.tone])}>{t.title}</p>
              <button onClick={() => dismiss(t.id)} className="text-muted hover:text-fg" aria-label="Dismiss"><X className="size-3.5" /></button>
            </div>
            {t.body ? <p className="mt-1 break-words text-xs text-muted">{t.body}</p> : null}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

export function AppShell() {
  const loc = useLocation();
  return (
    <div className="flex h-full min-w-[1280px]">
      <NavRail />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main className="min-h-0 flex-1 overflow-y-auto" key={loc.pathname.split("/")[1]}>
          <Outlet />
        </main>
      </div>
      <Toaster />
    </div>
  );
}

export function PageHeader({ title, desc, actions, icon }: { title: string; desc?: ReactNode; actions?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 border-b border-border bg-panel/40 px-6 py-4">
      <div className="flex items-center gap-3">
        {icon ? <div className="rounded-lg border border-border bg-panel-2 p-2 text-accent">{icon}</div> : null}
        <div>
          <h1 className="text-lg font-semibold">{title}</h1>
          {desc ? <p className="text-xs text-muted">{desc}</p> : null}
        </div>
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

