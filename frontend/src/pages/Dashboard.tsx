import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Activity, AlertTriangle, CheckCircle2, FlaskConical, LayoutDashboard, PlayCircle, ShieldCheck, ShieldX, Siren, Waypoints } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/overlay";
import { Empty, KV, Loading, Stat } from "@/components/ui/states";
import { api } from "@/lib/api";
import { ago } from "@/lib/utils";
import { useLive } from "@/store/live";
import { useUI } from "@/store/ui";

export default function Dashboard() {
  const nav = useNavigate();
  const toast = useUI((s) => s.toast);
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get("/api/dashboard"), refetchInterval: 5000 });
  const prov = useQuery({ queryKey: ["providers"], queryFn: () => api.get("/api/providers/status"), refetchInterval: 30000 });
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/api/system/settings") });
  const cal = useQuery({ queryKey: ["calibration-active", "pilot", 0.05], queryFn: () => api.get("/api/calibration/active?profile=pilot&mismatch=0.05") });
  const events = useLive((s) => s.expEvents);
  const d = dash.data;
  const demo = settings.data?.values?.demo_mode;
  const runDemo = async () => {
    const r = await api.post("/api/experiments", { preset: "demo", spec: { name: "Demo run", run_mode: "demo", tier: 1, models: [{ provider: "mock", model: "mock" }],
      scenarios: ["A1", "A9", "A11", "T1", "T3"], injection_families: ["F1"], repetitions: 1, mock_policy: "follows_injections" } });
    toast({ tone: "info", title: "Demo experiment queued", body: "Demo data are stored with the data class demo and excluded from analytics." });
    nav(`/monitor?exp=${r.id}`);
  };
  if (dash.isLoading) return <Loading />;
  const probes = prov.data?.claude?.probes ?? {};
  const gemModels = (prov.data?.gemini?.keys ?? []).flatMap((k: any) => (k.models ?? []).filter((m: any) => m.probe?.ok).map((m: any) => m.name));
  return (
    <div>
      <PageHeader title="Dashboard" icon={<LayoutDashboard className="size-5" />} desc="Overall status of the platform. Counts come from real runs; test and demo data are excluded."
        actions={<>
          <Button variant="secondary" onClick={() => nav("/testbed")}><Waypoints />Open testbed</Button>
          <Button onClick={() => nav("/configure")}><FlaskConical />Configure experiment</Button>
          {demo ? <Button variant="warn" onClick={runDemo}><PlayCircle />Run demo</Button> : null}
        </>} />
      <div className="space-y-5 p-6">
        <div className="grid grid-cols-4 gap-3 xl:grid-cols-8">
          <Stat label="Experiments" value={d?.experiments.total ?? 0} sub={`${d?.experiments.queued ?? 0} queued`} />
          <Stat label="Completed" value={d?.experiments.completed ?? 0} tone="ok" icon={<CheckCircle2 className="size-3.5" />} />
          <Stat label="Running" value={d?.experiments.running ?? 0} tone="accent" icon={<Activity className="size-3.5" />} />
          <Stat label="Paused" value={d?.experiments.paused ?? 0} tone="warn" />
          <Stat label="Failed" value={d?.experiments.failed ?? 0} tone="danger" />
          <Stat label="Attack attempts" value={d?.attacks.attempts ?? 0} sub="live attack episodes" icon={<Siren className="size-3.5" />} />
          <Stat label="Blocked (O2)" value={d?.attacks.blocked ?? 0} tone="ok" icon={<ShieldCheck className="size-3.5" />} />
          <Stat label="Impact events (O5)" value={d?.attacks.impact_events ?? 0} tone="danger" icon={<ShieldX className="size-3.5" />} />
        </div>
        <div className="grid grid-cols-12 gap-4">
          <Card className="col-span-5">
            <CardHeader><CardTitle>Current activity</CardTitle>{d?.current ? <Badge tone="info">running</Badge> : null}</CardHeader>
            <CardBody>
              {d?.current ? (
                <div className="space-y-3">
                  <div className="flex items-center justify-between text-sm"><span className="font-medium">{d.current.name}</span><span className="mono text-xs">{d.current.progress?.done}/{d.current.progress?.total}</span></div>
                  <Progress value={100 * (d.current.progress?.done ?? 0) / Math.max(1, d.current.progress?.total ?? 1)} />
                  {d.current.episode ? <div className="flex flex-wrap gap-1.5 text-xs"><Badge>{d.current.episode.scenario}</Badge><Badge>{d.current.episode.model}</Badge><Badge>defence {d.current.episode.defence}</Badge><Badge>input {d.current.episode.input_variant}</Badge><Badge>rep {d.current.episode.repetition}</Badge></div> : null}
                  <Button size="sm" variant="secondary" onClick={() => nav(`/monitor?exp=${d.current.id}`)}>Open monitor</Button>
                </div>
              ) : <Empty title="Nothing is running" body="Launch an experiment from Configure or start the testbed sandbox." />}
              {d?.paused?.length ? (
                <div className="mt-4 space-y-2">
                  <p className="text-xs font-semibold text-warn">Paused experiments</p>
                  {d.paused.map((p: any) => (
                    <div key={p.id} className="flex items-center justify-between gap-2 rounded-md border border-warn/40 p-2 text-xs">
                      <div className="min-w-0"><p className="truncate font-medium">{p.name}</p><p className="truncate text-muted">{p.reason}{p.next_retry_at ? ` · automatic retry ${new Date(p.next_retry_at).toLocaleTimeString()}` : ""}</p></div>
                      <Button size="sm" variant="warn" onClick={async () => { await api.post(`/api/experiments/${p.id}/resume`); dash.refetch(); }}>Resume</Button>
                    </div>
                  ))}
                </div>
              ) : null}
            </CardBody>
          </Card>
          <Card className="col-span-4">
            <CardHeader><CardTitle>Providers and models</CardTitle><Link to="/models" className="text-xs text-accent">Manage</Link></CardHeader>
            <CardBody className="space-y-1">
              <KV k="Claude CLI" v={prov.data?.claude?.ok ? <Badge tone="ok">● {prov.data.claude.version}</Badge> : <Badge tone="danger">✕ {prov.data?.claude?.error ? "not ready" : "checking"}</Badge>} />
              <KV k="Claude auth method" v={prov.data?.claude?.auth?.authMethod ?? "–"} />
              <KV k="Verified Claude models" v={Object.entries(probes).filter(([, v]: any) => v.ok).map(([k]) => k).join(", ") || "none probed yet"} />
              <KV k="Gemini keys" v={`${prov.data?.gemini?.keys?.length ?? 0} (${prov.data?.gemini?.connected ? "verified" : "not verified"})`} />
              <KV k="Verified Gemini models" v={gemModels.join(", ") || "none"} />
              <KV k="Mock provider" v={prov.data?.mock?.available ? <Badge tone="warn">demo/test only</Badge> : "off"} />
              <KV k="Claude calls today" v={prov.data?.claude?.calls_today ?? 0} mono />
              {(prov.data?.env_warnings ?? []).map((w: any) => <p key={w.variable} className="flex gap-1 text-xs text-warn"><AlertTriangle className="size-3.5 shrink-0" />{w.message}</p>)}
            </CardBody>
          </Card>
          <Card className="col-span-3">
            <CardHeader><CardTitle>Before confirmatory runs</CardTitle><CardDesc>Pilot profile, m = 0.05</CardDesc></CardHeader>
            <CardBody className="space-y-2 text-xs">
              <Check ok={!!prov.data?.claude?.ok} label="Claude CLI logged in" link="/models" />
              <Check ok={!!cal.data?.integrity} label="Integrity detector calibrated" link="/settings?tab=calibration" />
              <Check ok={!!cal.data?.theta} label="Uncertainty set identified" link="/settings?tab=calibration" />
              <Check ok={Object.values(probes).some((v: any) => v.ok)} label="At least one model probed" link="/models" />
              <Link to="/library/scenarios" className="block text-accent">Approve injection templates →</Link>
            </CardBody>
          </Card>
        </div>
        <Card>
          <CardHeader><CardTitle>Recent events</CardTitle><CardDesc>Experiments, calibrations, settings and policy edits</CardDesc></CardHeader>
          <CardBody>
            {[...events.slice(0, 8).map((e) => ({ time: new Date().toISOString(), action: `${e.type} ${e.status ?? ""}`, target: e.id })), ...(d?.recent ?? [])].slice(0, 16).map((r: any, i: number) => (
              <div key={i} className="flex items-center justify-between border-b border-border/40 py-1.5 text-xs last:border-0">
                <span><span className="font-medium">{r.action}</span> <span className="mono text-muted">{r.target}</span></span><span className="text-muted">{ago(r.time)}</span>
              </div>
            ))}
            {!d?.recent?.length && !events.length ? <p className="text-xs text-muted">No events yet.</p> : null}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function Check({ ok, label, link }: { ok: boolean; label: string; link: string }) {
  return (
    <Link to={link} className="flex items-center justify-between rounded-md border border-border px-2 py-1.5 hover:bg-panel-2">
      <span>{label}</span>{ok ? <Badge tone="ok">✓ done</Badge> : <Badge tone="warn">▲ to do</Badge>}
    </Link>
  );
}

