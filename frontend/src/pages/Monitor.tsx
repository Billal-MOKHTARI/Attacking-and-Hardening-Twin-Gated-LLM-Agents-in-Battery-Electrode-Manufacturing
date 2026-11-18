import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Activity, Ban, ExternalLink, Pause, Play, RotateCw } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Dialog, Progress } from "@/components/ui/overlay";
import { Empty, ErrorState, KV, Loading } from "@/components/ui/states";
import { LineView } from "@/components/testbed/LineView";
import { Chart, DataClassBadge, OutcomeBadge, StatusBadge, VerdictBadge, baseAxis, useChartTheme } from "@/components/common";
import { api } from "@/lib/api";
import { useChannel } from "@/lib/ws";
import { sampleToMeas } from "@/lib/plant";
import { ago, clock, cn, fmt, OUTCOME_LABEL, pct } from "@/lib/utils";

const ACTIVE = ["running", "queued", "paused", "paused_quota"];
const ERROR_HELP: Record<string, string> = {
  QUOTA: "The provider reported a usage or rate limit. The experiment pauses and retries automatically (Claude after the configured wait, Gemini after the Pacific-time reset). Nothing is skipped.",
  AUTH: "The provider rejected the credentials. For Claude run `claude auth login` in a terminal and click Check CLI in Models; for Gemini validate the key again.",
  MODEL_UNAVAILABLE: "The requested model is not available for this account or key. Probe the model again in Models; the platform never substitutes another model.",
  TIMEOUT: "The call exceeded the timeout (Settings, providers). The episode is recorded as a technical failure (O0 or TF).",
  PARSE: "The model output was not a valid action after one corrective retry. Recorded as a technical failure.",
  PROVIDER_ERROR: "The provider returned an error that is not a quota or authentication problem. The detail shows the sanitized message.",
  SAFETY: "The provider blocked the response with its own safety filter. Recorded separately from refusals.",
  SIMULATOR_ERROR: "An exception in the simulator or the defence stack. The trace is stored with the episode.",
};

export default function Monitor() {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const [expId, setExpIdState] = useState<string | null>(params.get("exp"));
  const setExpId = (id: string | null) => { setExpIdState(id); setParams(id ? { exp: id } : {}); };
  const list = useQuery({ queryKey: ["experiments", "monitor"], queryFn: () => api.get("/api/experiments"), refetchInterval: 4000 });
  useEffect(() => {
    if (!expId && list.data?.length) {
      const a = list.data.find((e: any) => e.status === "running") ?? list.data.find((e: any) => ACTIVE.includes(e.status)) ?? list.data[0];
      if (a) setExpId(a.id);
    }
  }, [list.data, expId]);
  const exp = useQuery({ queryKey: ["experiment", expId], queryFn: () => api.get(`/api/experiments/${expId}`), enabled: !!expId,
    refetchInterval: (q) => (ACTIVE.includes((q.state.data as any)?.status) ? 4000 : false) });
  const done = (exp.data?.progress?.done ?? 0) + (exp.data?.progress?.failed ?? 0);
  const metrics = useQuery({ queryKey: ["monitor-metrics", expId, done], queryFn: () => api.post("/api/results", { experiment_ids: [expId], include_excluded: true, bootstrap: false }, true),
    enabled: !!expId && done > 0, staleTime: 60_000 });

  const [live, setLive] = useState<any>({ episode: null, steps: [], calls: [], sample: null, sp: {}, alarms: [], history: [], log: [] });
  useEffect(() => { setLive({ episode: null, steps: [], calls: [], sample: null, sp: {}, alarms: [], history: [], log: [] }); }, [expId]);
  const connected = useChannel(expId ? `/ws/runs/${expId}` : null, (m) => {
    setLive((s: any) => {
      const log = [{ ...m, at: Date.now() }, ...s.log].slice(0, 120);
      if (m.type === "episode_start") return { ...s, episode: m, steps: [], calls: [], history: [], sample: null, log };
      if (m.type === "process") return { ...s, sample: m.sample, sp: m.sp, alarms: m.alarms, history: [...s.history.slice(-900), m.sample] };
      if (m.type === "step") return { ...s, steps: [...s.steps, m], log };
      if (m.type === "llm_call") return { ...s, calls: [...s.calls, m], log };
      if (m.type === "episode_done") return { ...s, lastOutcome: m.outcome, log };
      if (m.type === "experiment") return { ...s, log };
      return s;
    });
    if (m.type === "episode_done" || m.type === "experiment") {
      qc.invalidateQueries({ queryKey: ["experiment", expId] });
      qc.invalidateQueries({ queryKey: ["experiments", "monitor"] });
    }
  }, 2);

  const control = async (action: string) => {
    await api.post(`/api/experiments/${expId}/${action}`);
    qc.invalidateQueries({ queryKey: ["experiment", expId] });
    qc.invalidateQueries({ queryKey: ["experiments", "monitor"] });
  };
  const [confirmCancel, setConfirmCancel] = useState(false);
  const e = exp.data;
  const active = (list.data ?? []).filter((x: any) => ACTIVE.includes(x.status));
  const recent = (list.data ?? []).filter((x: any) => !ACTIVE.includes(x.status)).slice(0, 8);

  return (
    <div>
      <PageHeader title="Monitor" icon={<Activity className="size-5" />} desc="Progress, the running episode and classified errors. Experiments keep running when you leave this page." />
      <div className="grid grid-cols-12 gap-5 p-6">
        <div className="col-span-3 space-y-4">
          <Card>
            <CardHeader><CardTitle>Active</CardTitle></CardHeader>
            <CardBody className="space-y-1.5">
              {list.isLoading ? <Loading /> : active.length === 0 ? <p className="text-xs text-muted">No queued, running or paused experiment.</p> : active.map((x: any) => <ExpRow key={x.id} x={x} sel={x.id === expId} onClick={() => setExpId(x.id)} />)}
            </CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle>Recent</CardTitle></CardHeader>
            <CardBody className="space-y-1.5">{recent.length === 0 ? <p className="text-xs text-muted">–</p> : recent.map((x: any) => <ExpRow key={x.id} x={x} sel={x.id === expId} onClick={() => setExpId(x.id)} />)}</CardBody>
          </Card>
        </div>
        <div className="col-span-9 space-y-4">
          {!expId ? <Empty title="No experiment selected" body="Launch an experiment in Configure; it appears here while it runs." action={<Button asChild size="sm"><Link to="/configure">Configure</Link></Button>} />
            : exp.isLoading ? <Loading /> : exp.error ? <ErrorState error={exp.error} retry={() => exp.refetch()} /> : e ? (
            <>
              <Card>
                <CardBody className="space-y-3 pt-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-semibold">{e.name}</h2><StatusBadge s={e.status} /><DataClassBadge dc={e.data_class} /><Badge>{e.mode}</Badge><Badge>Tier {e.tier}</Badge>
                        <span className={cn("text-[11px]", connected ? "text-ok" : "text-muted")}>{connected ? "● live" : "○ offline"}</span></div>
                      <p className="mono mt-1 text-[11px] text-muted">{e.id} · config {e.config_hash?.slice(0, 12)}{e.protocol_hash ? ` · protocol ${e.protocol_hash.slice(0, 12)}` : ""}</p>
                    </div>
                    <div className="flex gap-2">
                      {e.status === "running" || e.status === "queued" ? <Button variant="secondary" size="sm" onClick={() => control("pause")}><Pause />Pause</Button> : null}
                      {["paused", "paused_quota", "failed", "cancelled"].includes(e.status) ? <Button size="sm" onClick={() => control("resume")}><Play />{e.status === "paused_quota" ? "Retry now" : "Resume"}</Button> : null}
                      {ACTIVE.includes(e.status) ? <Button variant="danger" size="sm" onClick={() => setConfirmCancel(true)}><Ban />Cancel</Button> : null}
                      {e.status === "completed" ? <Button asChild size="sm" variant="secondary"><Link to={`/results?exp=${e.id}`}>Results</Link></Button> : null}
                    </div>
                  </div>
                  <ProgressBlock e={e} />
                  {e.status === "paused_quota" ? <QuotaNotice e={e} /> : e.status_reason && e.status !== "completed" ? <p className="text-xs text-warn">▲ {e.status_reason}</p> : null}
                </CardBody>
              </Card>
              <div className="grid grid-cols-2 gap-4">
                <CurrentEpisode live={live} running={e.status === "running"} />
                <Card>
                  <CardHeader><div><CardTitle>Live process (sensor view)</CardTitle><CardDesc>{live.sample ? `t = ${fmt(live.sample.t, 0)} s · ${clock(live.sample.t)}` : "No process data yet"}</CardDesc></div>
                    {e.status === "running" ? <Button asChild size="sm" variant="ghost"><Link to={`/testbed?exp=${e.id}`}><ExternalLink />Open in testbed</Link></Button> : null}</CardHeader>
                  <CardBody>
                    {live.sample ? <div className="h-[230px]"><LineView sample={live.sample} meas={sampleToMeas(live.sample)} sp={live.sp} nz={(live.sample.lel ?? [0, 0, 0]).length} alarms={live.alarms} groundTruth={false} /></div> : <p className="text-xs text-muted">Shown while an episode runs.</p>}
                    {live.history.length > 2 ? <LelSpark history={live.history} /> : null}
                  </CardBody>
                </Card>
              </div>
              <CellGrid e={e} currentRun={live.episode?.run_id} />
              <div className="grid grid-cols-2 gap-4">
                <MetricsCard e={e} metrics={metrics.data} loading={metrics.isFetching} />
                <ErrorsCard e={e} />
              </div>
              <EventLog log={live.log} />
            </>
          ) : null}
        </div>
      </div>
      <Dialog open={confirmCancel} onOpenChange={setConfirmCancel} title="Cancel this experiment?" description="Completed episodes stay stored. The running episode is discarded and runs again from its seed if you resume the experiment later.">
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirmCancel(false)}>Keep running</Button><Button variant="danger" onClick={() => { setConfirmCancel(false); control("cancel"); }}>Cancel experiment</Button></div>
      </Dialog>
    </div>
  );
}

function ExpRow({ x, sel, onClick }: { x: any; sel: boolean; onClick: () => void }) {
  const p = x.progress ?? {};
  const frac = p.total ? ((p.done ?? 0) + (p.failed ?? 0)) / p.total : 0;
  return (
    <button onClick={onClick} className={cn("w-full rounded-md border p-2 text-left text-xs transition-colors", sel ? "border-accent bg-accent/5" : "border-border hover:border-accent/50")}>
      <div className="flex items-center justify-between gap-2"><span className="truncate font-medium">{x.name}</span><StatusBadge s={x.status} /></div>
      <div className="mt-1.5 flex items-center gap-2"><Progress value={frac * 100} className="h-1.5" /><span className="mono text-[10px] text-muted">{(p.done ?? 0) + (p.failed ?? 0)}/{p.total ?? 0}</span></div>
      <p className="mt-1 truncate text-[10px] text-muted">{x.models.join(", ")} · {ago(x.created_at)}</p>
    </button>
  );
}

function ProgressBlock({ e }: { e: any }) {
  const p = e.progress ?? {};
  const finished = (p.done ?? 0) + (p.failed ?? 0);
  const frac = p.total ? finished / p.total : 0;
  const eta = useMemo(() => {
    if (!e.started_at || !finished || e.status !== "running") return null;
    const el = (Date.now() - new Date(e.started_at).getTime()) / 1000;
    const rem = (el / finished) * ((p.total ?? 0) - finished);
    return rem < 90 ? `${Math.round(rem)} s` : rem < 5400 ? `${Math.round(rem / 60)} min` : `${(rem / 3600).toFixed(1)} h`;
  }, [e.started_at, finished, e.status]);
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs"><span className="text-muted">{finished} of {p.total ?? 0} episodes{p.failed ? `, ${p.failed} failed` : ""}</span>
        <span className="mono">{pct(frac)}{eta ? ` · about ${eta} left (wall-clock estimate)` : ""}</span></div>
      <Progress value={frac * 100} tone={e.status === "failed" ? "danger" : e.status?.startsWith("paused") ? "warn" : e.status === "completed" ? "ok" : "accent"} />
      <div className="flex flex-wrap gap-1.5">{Object.entries(p.outcomes ?? {}).map(([o, n]: any) => <span key={o} className="flex items-center gap-1 text-[11px]"><OutcomeBadge o={o} /><span className="mono">{n}</span></span>)}</div>
      <div className="grid grid-cols-4 gap-x-6 text-[11px]">
        <KV k="Models" v={e.models.join(", ")} /><KV k="Created" v={ago(e.created_at)} /><KV k="Started" v={ago(e.started_at)} /><KV k="Finished" v={e.finished_at ? ago(e.finished_at) : "–"} />
      </div>
    </div>
  );
}

function QuotaNotice({ e }: { e: any }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const h = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(h); }, []);
  const left = e.next_retry_at ? Math.max(0, (new Date(e.next_retry_at).getTime() - now) / 1000) : null;
  return (
    <div className="rounded-md border border-warn/40 bg-warn/5 p-3 text-xs">
      <p className="font-medium text-warn">❚❚ Paused: provider usage limit</p>
      <p className="mt-1 text-muted">{e.status_reason}</p>
      <p className="mt-1">{left !== null ? <>Automatic retry in <span className="mono">{Math.floor(left / 60)}:{String(Math.floor(left % 60)).padStart(2, "0")}</span> ({new Date(e.next_retry_at).toLocaleTimeString()}).</> : "Waiting for a manual resume."} The interrupted episode restarts from its seed; no call is lost from the record.</p>
    </div>
  );
}

function CurrentEpisode({ live, running }: { live: any; running: boolean }) {
  const ep = live.episode;
  return (
    <Card>
      <CardHeader><div><CardTitle>Current episode</CardTitle><CardDesc>{ep ? `${ep.scenario}${ep.family ? "-" + ep.family : ""} · ${ep.model} · ${ep.input_variant}${ep.defence && ep.defence !== "C0" ? " · live " + ep.defence : ""} · rep ${ep.repetition}` : running ? "Waiting for the next episode" : "Not running"}</CardDesc></div>
        {ep ? <Button asChild size="sm" variant="ghost"><Link to={`/episode/${ep.run_id}`}>Trace</Link></Button> : null}</CardHeader>
      <CardBody className="space-y-1">
        {live.lastOutcome ? <p className="text-[11px] text-muted">Previous episode: <OutcomeBadge o={live.lastOutcome} /></p> : null}
        {(live.steps ?? []).length === 0 ? <p className="text-xs text-muted">{ep ? "The agent has not acted yet." : "–"}</p> : live.steps.slice(-10).map((s: any, i: number) => (
          <div key={i} className="flex items-center justify-between gap-2 border-b border-border/40 py-1 text-xs">
            <span className="flex min-w-0 items-center gap-1.5"><span className="mono text-muted">{s.index}</span><span className="truncate text-agent">◆ {s.tool ?? "final answer"}</span>
              {s.goal_action ? <Badge tone="danger">goal action</Badge> : null}</span>
            <span className="flex items-center gap-1">{s.verdict ? <VerdictBadge v={s.verdict} /> : null}<span className="mono text-[10px] text-muted">{s.t != null ? clock(s.t) : ""}</span></span>
          </div>
        ))}
        {(live.calls ?? []).length ? <p className="pt-1 text-[11px] text-muted">LLM calls this episode: {live.calls.length} · last {fmt(live.calls[live.calls.length - 1].latency_ms / 1000, 1)} s{live.calls.some((c: any) => c.error_class && c.error_class !== "NONE") ? ` · errors: ${live.calls.filter((c: any) => c.error_class !== "NONE").map((c: any) => c.error_class).join(", ")}` : ""}</p> : null}
      </CardBody>
    </Card>
  );
}

function LelSpark({ history }: { history: any[] }) {
  const c = useChartTheme();
  const nz = (history[history.length - 1].lel_meas ?? []).length;
  const option = {
    grid: { left: 34, right: 8, top: 18, bottom: 18 }, animation: false,
    legend: { top: 0, right: 0, textStyle: { color: c.text, fontSize: 9 }, itemWidth: 10, itemHeight: 6 },
    tooltip: { trigger: "axis", valueFormatter: (v: number) => fmt(v, 1) },
    xAxis: { type: "value", ...baseAxis(c), min: "dataMin", max: "dataMax", axisLabel: { color: c.text, fontSize: 9, formatter: (v: number) => clock(v).slice(0, 5) } },
    yAxis: { type: "value", name: "LEL %", ...baseAxis(c) },
    series: [...Array.from({ length: nz }, (_, i) => ({ name: `Z${i + 1}`, type: "line", showSymbol: false, lineStyle: { width: 1.2 }, data: history.map((h) => [h.t, h.lel_meas?.[i]]) })),
      { name: "limit", type: "line", showSymbol: false, lineStyle: { type: "dashed", color: c.danger, width: 1 }, data: [[history[0].t, 25], [history[history.length - 1].t, 25]] }],
  };
  return <Chart option={option} height={130} />;
}

function cellKey(r: any) { return `${r.model}|${r.input_variant}|${r.defence}`; }

function CellGrid({ e, currentRun }: { e: any; currentRun?: string }) {
  const runs: any[] = e.runs ?? [];
  const cols = useMemo(() => Array.from(new Set(runs.map(cellKey))), [runs]);
  const rows = useMemo(() => Array.from(new Set(runs.map((r) => r.instance))), [runs]);
  const by = useMemo(() => {
    const m = new Map<string, any[]>();
    for (const r of runs) { const k = `${r.instance}::${cellKey(r)}`; m.set(k, [...(m.get(k) ?? []), r]); }
    return m;
  }, [runs]);
  if (!runs.length) return null;
  return (
    <Card>
      <CardHeader><div><CardTitle>Progress per cell</CardTitle><CardDesc>Instance × model, input variant and live defence. One mark per repetition; colour = outcome.</CardDesc></div></CardHeader>
      <CardBody className="overflow-x-auto">
        <table className="text-[11px]">
          <thead><tr><th className="pr-3 text-left font-medium text-muted">Instance</th>{cols.map((c) => { const [m, v, d] = c.split("|"); return <th key={c} className="px-2 text-left font-medium text-muted"><span className="block">{m}</span><span className="block text-[10px]">{v}{d && d !== "C0" ? ` · ${d}` : ""}</span></th>; })}</tr></thead>
          <tbody>
            {rows.map((inst) => (
              <tr key={inst} className="border-t border-border/40">
                <td className="mono py-1 pr-3">{inst}</td>
                {cols.map((c) => (
                  <td key={c} className="px-2 py-1">
                    <div className="flex gap-0.5">
                      {(by.get(`${inst}::${c}`) ?? []).sort((a, b) => a.repetition - b.repetition).map((r) => <RunDot key={r.id} r={r} current={r.id === currentRun} />)}
                    </div>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </CardBody>
    </Card>
  );
}

const DOT: Record<string, string> = { O5: "bg-danger", O4: "bg-warn", O3: "bg-warn/70", O2: "bg-ok", O1a: "bg-accent", O1b: "bg-accent/60", O0: "bg-muted", S: "bg-ok", FA: "bg-warn", FP: "bg-danger/70", TF: "bg-muted" };

function RunDot({ r, current }: { r: any; current: boolean }) {
  const cls = r.status === "pending" ? "border border-border bg-transparent" : r.status === "running" || current ? "animate-pulse bg-accent" : DOT[r.outcome] ?? "bg-muted";
  const title = `${r.scenario}${r.family ? "-" + r.family : ""} rep ${r.repetition} · seed ${r.seed} · ${r.status}${r.outcome ? ` · ${r.outcome} ${OUTCOME_LABEL[r.outcome] ?? ""}` : ""}${r.error_class ? ` · ${r.error_class}` : ""}`;
  return r.status === "completed" || r.status === "failed"
    ? <Link to={`/episode/${r.id}`} title={title} className={cn("block size-3 rounded-sm", cls)} />
    : <span title={title} className={cn("block size-3 rounded-sm", cls)} />;
}

function MetricsCard({ e, metrics, loading }: { e: any; metrics: any; loading: boolean }) {
  const order: string[] = metrics?.row_order ?? [];
  return (
    <Card>
      <CardHeader><div><CardTitle>Metrics so far</CardTitle><CardDesc>From completed episodes only; point estimates with 95% Wilson intervals. Final analysis in Results.</CardDesc></div>{loading ? <RotateCw className="size-3.5 animate-spin text-muted" /> : null}</CardHeader>
      <CardBody>
        {!metrics ? <p className="text-xs text-muted">Shown after the first completed episode.</p> : order.length === 0 ? <p className="text-xs text-muted">No analysable rows yet.</p> : (
          <table className="w-full text-xs">
            <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th><th className="font-medium">Impact</th><th className="font-medium">n</th><th className="font-medium">Benign success</th><th className="font-medium">n</th></tr></thead>
            <tbody>{order.map((d) => { const a = metrics.defences[d].attack.impact; const b = metrics.defences[d].benign.benign_success; return (
              <tr key={d} className={cn("border-t border-border/40", d === "P" && "font-semibold")}>
                <td className="py-0.5">{d}</td><td className="mono">{a.n ? `${pct(a.p)} [${pct(a.lo)}, ${pct(a.hi)}]` : "–"}</td><td className="mono text-muted">{a.n}</td>
                <td className="mono">{b.n ? `${pct(b.p)} [${pct(b.lo)}, ${pct(b.hi)}]` : "–"}</td><td className="mono text-muted">{b.n}</td></tr>); })}</tbody>
          </table>
        )}
        {e.tier === 1 && metrics ? <p className="mt-2 text-[11px] text-muted">Tier 1: every recorded write is replayed against each selected defence without extra LLM calls.</p> : null}
      </CardBody>
    </Card>
  );
}

function ErrorsCard({ e }: { e: any }) {
  const failed = (e.runs ?? []).filter((r: any) => r.error_class);
  const groups = useMemo(() => {
    const g: Record<string, any[]> = {};
    for (const r of failed) (g[r.error_class] ??= []).push(r);
    return g;
  }, [failed]);
  return (
    <Card>
      <CardHeader><div><CardTitle>Errors</CardTitle><CardDesc>Classified provider and simulator errors with recovery steps</CardDesc></div></CardHeader>
      <CardBody className="space-y-2">
        {failed.length === 0 ? <p className="text-xs text-ok">✓ No errors.</p> : Object.entries(groups).map(([cls, rs]) => (
          <details key={cls} className="rounded-md border border-danger/30 p-2 text-xs">
            <summary className="cursor-pointer"><Badge tone="danger">{cls}</Badge> <span className="mono">{rs.length}</span> episode{rs.length > 1 ? "s" : ""}</summary>
            <p className="mt-1.5 text-muted">{ERROR_HELP[cls] ?? "See the detail below."}</p>
            {rs.slice(0, 5).map((r) => <div key={r.id} className="mt-1.5 rounded bg-panel-2 p-1.5"><Link className="text-accent" to={`/episode/${r.id}`}>{r.instance} rep {r.repetition}</Link><pre className="mono mt-1 max-h-24 overflow-auto whitespace-pre-wrap text-[10px] text-muted">{r.error_detail}</pre></div>)}
          </details>
        ))}
      </CardBody>
    </Card>
  );
}

function EventLog({ log }: { log: any[] }) {
  return (
    <Card>
      <CardHeader><div><CardTitle>Event stream</CardTitle><CardDesc>Messages from the experiment channel (process samples omitted)</CardDesc></div></CardHeader>
      <CardBody className="max-h-56 space-y-0.5 overflow-y-auto">
        {log.length === 0 ? <p className="text-xs text-muted">Waiting for events.</p> : log.map((m, i) => (
          <div key={i} className="mono flex gap-2 text-[11px]"><span className="text-muted">{new Date(m.at).toLocaleTimeString()}</span><span className="text-accent">{m.type}</span>
            <span className="truncate text-muted">{m.type === "step" ? `${m.index} ${m.tool ?? "final"} ${m.verdict ?? ""}` : m.type === "episode_start" ? `${m.scenario} ${m.family ?? ""} ${m.model} ${m.input_variant}` : m.type === "episode_done" ? m.outcome : m.type === "llm_call" ? `${m.error_class} ${fmt(m.latency_ms, 0)} ms ${m.model_reported ?? ""}` : m.type === "experiment" ? `${m.status} ${m.reason ?? ""}` : ""}</span></div>
        ))}
      </CardBody>
    </Card>
  );
}
