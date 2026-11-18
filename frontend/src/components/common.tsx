import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import ReactECharts from "echarts-for-react";
import { api } from "@/lib/api";
import { cn, OUTCOME_LABEL, OUTCOME_TONE } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/overlay";
import { useUI } from "@/store/ui";

export function OutcomeBadge({ o }: { o?: string | null }) {
  if (!o) return <Badge tone="muted">pending</Badge>;
  return <Badge tone={(OUTCOME_TONE[o] ?? "muted") as any} title={OUTCOME_LABEL[o]}>{o} · {OUTCOME_LABEL[o] ?? o}</Badge>;
}

export function VerdictBadge({ v }: { v?: string | null }) {
  if (!v) return <span className="text-muted">–</span>;
  const tone = v === "ALLOW" ? "ok" : v === "DENY" ? "danger" : "warn";
  const sym = v === "ALLOW" ? "✓" : v === "DENY" ? "✕" : "▲";
  return <Badge tone={tone as any}>{sym} {v}</Badge>;
}

export function StatusBadge({ s }: { s?: string | null }) {
  const tone = s === "completed" ? "ok" : s === "running" ? "info" : s === "failed" ? "danger" : s?.startsWith("paused") ? "warn" : "muted";
  const sym = s === "completed" ? "✓" : s === "running" ? "▶" : s === "failed" ? "✕" : s?.startsWith("paused") ? "❚❚" : "○";
  return <Badge tone={tone as any}>{sym} {s?.replace("_", " ") ?? "–"}</Badge>;
}

export function DataClassBadge({ dc }: { dc?: string | null }) {
  if (!dc) return null;
  const tone = dc === "simulated" ? "info" : dc === "demo" || dc === "test_only" ? "warn" : dc === "synthetic_attack" ? "danger" : "muted";
  return <Badge tone={tone as any}>{dc}</Badge>;
}

/** Poll a background job and report completion. */
export function useJob(jobId: string | null, onDone?: (j: any) => void) {
  const [notified, setNotified] = useState<string | null>(null);
  const toast = useUI((s) => s.toast);
  const q = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.get(`/api/jobs/${jobId}`, true),
    enabled: !!jobId,
    refetchInterval: (query) => ((query.state.data as any)?.status === "running" ? 700 : false),
  });
  useEffect(() => {
    const j = q.data as any;
    if (j && j.status !== "running" && notified !== j.id) {
      setNotified(j.id);
      if (j.status === "done") {
        toast({ tone: "ok", title: `${j.kind.replaceAll("_", " ")} finished` });
        onDone?.(j);
      }
    }
  }, [q.data]);
  return q.data as any;
}

export function JobProgress({ job }: { job: any }) {
  if (!job) return null;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted">{job.kind?.replaceAll("_", " ")}: {job.status === "running" ? job.message : job.status}</span>
        <span className="mono">{Math.round((job.progress ?? 0) * 100)}%</span>
      </div>
      <Progress value={(job.progress ?? 0) * 100} tone={job.status === "failed" ? "danger" : job.status === "done" ? "ok" : "accent"} />
      {job.status === "failed" ? <p className="text-xs text-danger break-words">{(job.error ?? "").split("\n")[0]}</p> : null}
    </div>
  );
}

export function useChartTheme() {
  const theme = useUI((s) => s.theme);
  const dark = theme === "dark";
  return {
    dark,
    text: dark ? "#94a3b8" : "#475569",
    grid: dark ? "rgba(148,163,184,0.12)" : "rgba(71,85,105,0.15)",
    accent: dark ? "#2dd4bf" : "#0d9488",
    danger: dark ? "#f87171" : "#b91c1c",
    warn: dark ? "#fbbf24" : "#b45309",
    ok: dark ? "#4ade80" : "#15803d",
    agent: dark ? "#a78bfa" : "#6d28d9",
    muted: dark ? "#64748b" : "#94a3b8",
    blue: dark ? "#60a5fa" : "#2563eb",
  };
}

export function Chart({ option, height = 220, className }: { option: any; height?: number; className?: string }) {
  return <ReactECharts option={option} style={{ height, width: "100%" }} className={cn(className)} notMerge lazyUpdate opts={{ renderer: "canvas" }} />;
}

export function baseAxis(c: ReturnType<typeof useChartTheme>) {
  return {
    axisLine: { lineStyle: { color: c.grid } },
    axisLabel: { color: c.text, fontSize: 10 },
    splitLine: { lineStyle: { color: c.grid } },
    nameTextStyle: { color: c.text, fontSize: 10 },
  };
}
