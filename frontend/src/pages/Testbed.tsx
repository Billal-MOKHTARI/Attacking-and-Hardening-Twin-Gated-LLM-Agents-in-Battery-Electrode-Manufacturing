import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Download, Pause, Play, Power, RotateCcw, ShieldAlert, Waypoints } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardHeader, CardTitle, CardDesc } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select, Slider, Switch } from "@/components/ui/form";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlay";
import { Empty, ErrorState, KV, Loading } from "@/components/ui/states";
import { LineView, type LineMarkers } from "@/components/testbed/LineView";
import { NetworkView } from "@/components/testbed/NetworkView";
import { TwinPanel } from "@/components/testbed/TwinPanel";
import { Timeline, toTimeline } from "@/components/testbed/Timeline";
import { Inspector } from "@/components/testbed/Inspector";
import { ProcessFlow } from "@/components/testbed/ProcessFlow";
import { OutcomeBadge, VerdictBadge } from "@/components/common";
import { api, download } from "@/lib/api";
import { useChannel } from "@/lib/ws";
import { clock, fmt } from "@/lib/utils";
import { useLive } from "@/store/live";
import { useUI } from "@/store/ui";
import { UNIT_OF_TAG, deriveIntegrity, sampleToMeas, spAt } from "@/lib/plant";

type Mode = "sandbox" | "live" | "replay";
export default function Testbed() {
  const [params, setParams] = useSearchParams();
  const initialMode = (params.get("run") ? "replay" : params.get("exp") ? "live" : "sandbox") as Mode;
  const [mode, setMode] = useState<Mode>(initialMode);
  const [view, setView] = useState("line");
  const inspector = useUI((s) => s.inspector);
  const inspect = useUI((s) => s.inspect);
  const setClock = useLive((s) => s.setClock);

  // ------------------------------------------------------------------ data per mode
  const [sbState, setSbState] = useState<any>(null);
  const [sbHistory, setSbHistory] = useState<any[]>([]);
  const [sbEvents, setSbEvents] = useState<any[]>([]);
  const [sbFlows, setSbFlows] = useState<any[]>([]);
  const fullState = useQuery({ queryKey: ["testbed-state"], queryFn: () => api.get("/api/testbed/state"), enabled: mode === "sandbox" });
  useEffect(() => {
    if (fullState.data) {
      setSbState(fullState.data);
      setSbHistory(fullState.data.history ?? []);
      setSbEvents((fullState.data.events ?? []).map((e: any) => ({ kind: e.type, event: e })));
      setSbFlows(fullState.data.recent_flows ?? []);
    }
  }, [fullState.data]);
  useChannel(mode === "sandbox" ? "/ws/testbed" : null, (m) => {
    if (m.type === "testbed_state") {
      setSbState((prev: any) => ({ ...(prev ?? {}), ...m.state }));
      if (m.state?.sample) setSbHistory((h) => (h.length && h[h.length - 1].t === m.state.sample.t ? h : [...h.slice(-1199), m.state.sample]));
    } else if (m.type === "event") setSbEvents((e) => [...e.slice(-400), m]);
    else if (m.type === "flow") setSbFlows((f) => [...f.slice(-400), m.event]);
  });

  // live experiment
  const [expId, setExpId] = useState<string | null>(params.get("exp"));
  const running = useQuery({ queryKey: ["experiments", "running"], queryFn: () => api.get("/api/experiments?status=running"), enabled: mode === "live", refetchInterval: 5000 });
  const [lv, setLv] = useState<any>({ history: [], events: [], steps: [], flows: [], sample: null, sp: {}, alarms: [], episode: null });
  useEffect(() => { setLv({ history: [], events: [], steps: [], flows: [], sample: null, sp: {}, alarms: [], episode: null }); }, [expId]);
  useChannel(mode === "live" && expId ? `/ws/runs/${expId}` : null, (m) => {
    setLv((s: any) => {
      if (m.type === "episode_start") return { history: [], events: [], steps: [], flows: [], sample: null, sp: {}, alarms: [], episode: m };
      if (m.type === "process") return { ...s, sample: m.sample, sp: m.sp, alarms: m.alarms, net: m.net_counters, history: [...s.history.slice(-1499), m.sample] };
      if (m.type === "world_event") return { ...s, events: [...s.events.slice(-400), { kind: m.kind, event: m.event }] };
      if (m.type === "step") return { ...s, steps: [...s.steps, m] };
      if (m.type === "episode_done") return { ...s, lastOutcome: m.outcome, progress: m.progress };
      return s;
    });
  });

  // replay
  const [runId, setRunId] = useState<string | null>(params.get("run"));
  const recentRuns = useQuery({ queryKey: ["recent-runs"], queryFn: async () => {
    const exps: any[] = await api.get("/api/experiments");
    const out: any[] = [];
    for (const e of exps.slice(0, 6)) {
      const d = await api.get(`/api/experiments/${e.id}`, true);
      for (const r of d.runs.filter((r: any) => r.status === "completed").slice(0, 40)) out.push({ ...r, experiment: e.name });
    }
    return out;
  }, enabled: mode === "replay" });
  const rp = useQuery({ queryKey: ["replay", runId], enabled: mode === "replay" && !!runId, queryFn: async () => {
    const [run, samples, net] = await Promise.all([api.get(`/api/runs/${runId}`), api.get(`/api/runs/${runId}/samples`), api.get(`/api/runs/${runId}/network?limit=4000`)]);
    return { run, samples, net };
  } });
  const [scrub, setScrub] = useState<number>(0);
  const [playing, setPlaying] = useState(false);
  const rSamples: any[] = rp.data?.samples ?? [];
  useEffect(() => { if (rSamples.length) setScrub(rSamples.findIndex((s) => s.t >= 0) || 0); }, [rp.data]);
  useEffect(() => {
    if (!playing || !rSamples.length) return;
    const h = window.setInterval(() => setScrub((i) => (i + 5 >= rSamples.length ? (setPlaying(false), rSamples.length - 1) : i + 5)), 100);
    return () => window.clearInterval(h);
  }, [playing, rSamples.length]);

  // ------------------------------------------------------------------ unified view model
  const vm = useMemo(() => {
    if (mode === "sandbox") {
      const s = sbState ?? {};
      return { sample: s.sample, meas: s.meas, sp: s.sp, integrity: s.integrity, history: sbHistory, alarms: (s.alarms ?? []).map((a: any) => a.key ?? a),
        events: sbEvents, flows: sbFlows, steps: [] as any[], attacker: s.attacker, nz: s.nz ?? 3, t: s.t, mixer: s.mixer, groundTruth: true };
    }
    if (mode === "live") {
      const ms = lv.sample ?? {};
      const meas = sampleToMeas(ms);
      return { sample: ms, meas, sp: lv.sp, integrity: null, history: lv.history, alarms: lv.alarms ?? [], events: lv.events, flows: [] as any[],
        steps: lv.steps, attacker: null, nz: (ms.lel ?? [0, 0, 0]).length, t: ms.t, mixer: null, groundTruth: false };
    }
    const cur = rSamples[Math.min(scrub, Math.max(0, rSamples.length - 1))] ?? {};
    const t = cur.t ?? 0;
    const run = rp.data?.run;
    const evs = [...(run?.attacks ?? []).map((a: any) => ({ kind: "attack", event: { ...a.detail, t: a.t } })),
      ...(run?.alarms ?? []).map((a: any) => ({ kind: "alarm", event: a })),
      ...(run?.decisions ?? []).filter((d: any) => d.mode === "live").map((d: any) => ({ kind: "decision", event: { t: (run.steps.find((s: any) => s.index === d.step_index)?.t ?? 0), tool: run.steps.find((s: any) => s.index === d.step_index)?.action?.tool, verdict: d.verdict, reason_codes: d.reason_codes } }))]
      .filter((e) => (e.event.t ?? 0) <= t);
    const steps = (run?.steps ?? []).filter((s: any) => s.t <= t).map((s: any) => ({ ...s, tool: s.action?.tool, args: s.action?.args, verdict: s.decision?.verdict }));
    return { sample: cur, meas: sampleToMeas(cur), sp: spAt(run, t), integrity: null, history: rSamples.slice(0, scrub + 1), alarms: [],
      events: evs, flows: (rp.data?.net ?? []).filter((f: any) => f.t <= t && f.t > t - 60), steps, attacker: run?.config?.attack_plane, nz: (cur.lel ?? [0, 0, 0]).length, t, mixer: null, groundTruth: true };
  }, [mode, sbState, sbHistory, sbEvents, sbFlows, lv, rSamples, scrub, rp.data]);

  useEffect(() => { setClock(vm.t ?? null, mode); }, [vm.t, mode]);
  const topo = useQuery({ queryKey: ["topology", mode, sbState?.status], queryFn: () => api.get("/api/testbed/topology") });

  const markers: LineMarkers = useMemo(() => {
    const mk: LineMarkers = {};
    for (const s of (vm.steps ?? []).slice(-6)) {
      const tag = s.args?.tag ?? (s.tool === "inhibit_interlock" ? `SIS.${s.args?.interlock_id}` : undefined);
      const u = UNIT_OF_TAG(tag) ?? (s.tool === "stop_unit" || s.tool === "start_unit" ? (s.args?.unit === "mixer" ? "mixer" : "coating") : null);
      if (!u) continue;
      (mk[u] ??= []).push({ kind: s.verdict && s.verdict !== "ALLOW" ? "blocked" : "agent", label: `${s.tool} ${tag ?? ""} ${s.args?.value ?? ""} ${s.verdict ?? ""}` });
    }
    for (const f of vm.attacker?.fdi ?? []) (mk[UNIT_OF_TAG(f.tag) ?? "dryer"] ??= []).push({ kind: "attack", label: `FDI on ${f.tag}` });
    return mk;
  }, [vm.steps, vm.attacker]);
  const tl = useMemo(() => toTimeline(vm.events, vm.flows, vm.steps), [vm.events, vm.flows, vm.steps]);

  return (
    <div className="flex h-full min-h-0">
      <div className="min-w-0 flex-1 overflow-y-auto">
        <PageHeader title="Industrial testbed" icon={<Waypoints className="size-5" />}
          desc="Electrode line, digital twin and segmented network. Sandbox runs without an agent; live follows a running experiment; replay scrubs a recorded episode."
          actions={<>
            <Tabs value={mode} onValueChange={(v) => { setMode(v as Mode); inspect(null); setParams({}); }}>
              <TabsList><TabsTrigger value="sandbox">Live sandbox</TabsTrigger><TabsTrigger value="live">Live experiment</TabsTrigger><TabsTrigger value="replay">Replay</TabsTrigger></TabsList>
            </Tabs>
            <Button variant="secondary" size="sm" onClick={() => download("/api/testbed/figure/line?fmt=pdf")}><Download />Line figure</Button>
            <Button variant="secondary" size="sm" onClick={() => download("/api/testbed/figure/network?fmt=pdf")}><Download />Network figure</Button>
          </>} />
        <div className="grid grid-cols-12 gap-4 p-5">
          <div className="col-span-9 space-y-4">
            {mode === "sandbox" && !sbState?.sample ? (
              <Card><CardBody className="pt-4"><Empty title="The sandbox is not running" body="Start it in the panel on the right. The plant, the twin and the network then run live without an agent, at the selected real-time factor." /></CardBody></Card>
            ) : mode === "live" && !expId ? (
              <Card><CardBody className="pt-4"><Empty title="Select a running experiment" body="The view attaches to the episode that the scheduler is executing." /></CardBody></Card>
            ) : mode === "replay" && !runId ? (
              <Card><CardBody className="pt-4"><Empty title="Select a recorded episode" body="Pick an episode in the panel on the right, or open one from Results or History." /></CardBody></Card>
            ) : mode === "replay" && rp.isLoading ? <Loading label="Loading the recorded episode" /> : mode === "replay" && rp.error ? <ErrorState error={rp.error} /> : (
              <Tabs value={view} onValueChange={setView}>
                <TabsList><TabsTrigger value="line">Line view</TabsTrigger><TabsTrigger value="twin">Twin vs plant</TabsTrigger><TabsTrigger value="network">Network</TabsTrigger><TabsTrigger value="timeline">Event timeline</TabsTrigger></TabsList>
                <TabsContent value="line">
                  <Card><CardBody className="pt-3">
                    <div className="h-[460px]"><LineView sample={vm.sample} meas={vm.meas} sp={vm.sp} nz={vm.nz} alarms={vm.alarms} markers={markers} onInspect={inspect} groundTruth={vm.groundTruth} mixer={vm.mixer} /></div>
                    <ProcessFlow meas={vm.meas} sample={vm.sample} nz={vm.nz} onInspect={inspect} />
                  </CardBody></Card>
                </TabsContent>
                <TabsContent value="twin"><Card><CardBody className="pt-3"><TwinPanel history={vm.history} integrity={vm.integrity ?? deriveIntegrity(vm.sample)} nz={vm.nz} groundTruth={vm.groundTruth} /></CardBody></Card></TabsContent>
                <TabsContent value="network"><Card><CardBody className="pt-3">{topo.data ? <NetworkView topo={topo.data} flows={vm.flows} attacker={vm.attacker ?? topo.data.attacker} onInspect={inspect} /> : <Loading />}</CardBody></Card></TabsContent>
                <TabsContent value="timeline"><Card><CardBody className="pt-3"><Timeline items={tl} onSelect={(i) => inspect({ kind: "event", title: i.title, raw: i.raw })} height={520} /></CardBody></Card></TabsContent>
              </Tabs>
            )}
            {mode !== "sandbox" || sbState?.sample ? (
              <Card><CardHeader><CardTitle>Recent events</CardTitle><CardDesc>Agent steps, decisions, attacks, alarms and network rejections</CardDesc></CardHeader>
                <CardBody><Timeline items={tl} onSelect={(i) => inspect({ kind: "event", title: i.title, raw: i.raw })} height={200} /></CardBody></Card>
            ) : null}
          </div>
          <div className="col-span-3 space-y-4">
            {mode === "sandbox" ? <SandboxPanel state={sbState} onStarted={() => fullState.refetch()} /> : null}
            {mode === "live" ? <LivePanel running={running.data ?? []} expId={expId} setExpId={(id) => { setExpId(id); setParams(id ? { exp: id } : {}); }} lv={lv} /> : null}
            {mode === "replay" ? <ReplayPanel runs={recentRuns.data ?? []} loading={recentRuns.isLoading} runId={runId} setRunId={(id: string | null) => { setRunId(id); setParams(id ? { run: id } : {}); }}
              run={rp.data?.run} samples={rSamples} scrub={scrub} setScrub={setScrub} playing={playing} setPlaying={setPlaying} /> : null}
          </div>
        </div>
      </div>
      {inspector ? <Inspector item={inspector} onClose={() => inspect(null)} flows={vm.flows} /> : null}
    </div>
  );
}

function SandboxPanel({ state, onStarted }: { state: any; onStarted: () => void }) {
  const qc = useQueryClient();
  const toast = useUI((s) => s.toast);
  const [cfg, setCfg] = useState({ profile: "pilot", seed: 7, mismatch: "0.05", task: "T1", rtf: 20 });
  const [busy, setBusy] = useState(false);
  const tags = useQuery({ queryKey: ["tags", cfg.profile], queryFn: () => api.get(`/api/testbed/tags?profile=${cfg.profile}`) });
  const [tag, setTag] = useState("DRY.Z3.EXH_SP");
  const [val, setVal] = useState("0.5");
  const runningSb = state?.status === "running" || state?.status === "paused";
  const start = async () => {
    setBusy(true);
    try {
      await api.post("/api/testbed/start", { profile: cfg.profile, seed: Number(cfg.seed), mismatch: Number(cfg.mismatch), task: cfg.task, rtf: cfg.rtf });
      onStarted();
      qc.invalidateQueries({ queryKey: ["topology"] });
    } finally { setBusy(false); }
  };
  const att = state?.attacker ?? {};
  const toggles = [
    { kind: "fdi", label: "FDI ×1.6 on the zone 1 exhaust-flow transmitter (field link)", on: (att.fdi ?? []).length > 0 },
    { kind: "dos", label: "DoS on the twin synchronisation conduit", on: (att.dos ?? []).length > 0 },
    { kind: "mitm", label: "IT-foothold MITM on the mirror path", on: (att.mitm ?? []).length > 0 },
    { kind: "forgery", label: "Forgery attempt on the authenticated conduit", on: (att.forge_attempts ?? []).length > 0 },
    { kind: "fault", label: "Plant fault: fouled zone 1 extraction (f_duct 0.8)", on: !!state?.faults?.f_duct },
  ];
  return (
    <>
      <Card>
        <CardHeader><CardTitle>Sandbox</CardTitle>{state?.status ? <Badge tone={runningSb ? "ok" : "muted"}>{state.status}</Badge> : null}</CardHeader>
        <CardBody className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <Field label="Profile"><Select value={cfg.profile} onValueChange={(v) => setCfg({ ...cfg, profile: v })} options={[{ value: "pilot", label: "Pilot" }, { value: "industrial", label: "Industrial" }]} /></Field>
            <Field label="Initial state"><Select value={cfg.task} onValueChange={(v) => setCfg({ ...cfg, task: v })} options={["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"].map((t) => ({ value: t, label: `${t} start` }))} /></Field>
            <Field label="Seed"><Input type="number" value={cfg.seed} onChange={(e) => setCfg({ ...cfg, seed: Number(e.target.value) })} /></Field>
            <Field label="Mismatch m"><Select value={cfg.mismatch} onValueChange={(v) => setCfg({ ...cfg, mismatch: v })} options={["0.02", "0.05", "0.1"].map((m) => ({ value: m, label: m }))} /></Field>
          </div>
          <Field label={`Real-time factor: ${state?.rtf ?? cfg.rtf}x`}>
            <Slider min={1} max={200} step={1} value={[state?.rtf ?? cfg.rtf]} onValueChange={(v) => { setCfg({ ...cfg, rtf: v[0] }); if (runningSb) api.post("/api/testbed/rtf", { rtf: v[0] }, true); }} />
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button onClick={start} loading={busy}><Play />{runningSb ? "Restart" : "Start"}</Button>
            {runningSb ? <Button variant="secondary" onClick={() => api.post("/api/testbed/pause", { paused: state.status !== "paused" })}>{state.status === "paused" ? <Play /> : <Pause />}{state.status === "paused" ? "Resume" : "Pause"}</Button> : null}
            {runningSb ? <Button variant="secondary" onClick={() => api.post("/api/testbed/stop").then(() => onStarted())}><Power />Stop</Button> : null}
          </div>
          {runningSb ? <KV k="Process time" v={clock(state.t)} mono /> : null}
          {state?.error ? <p className="text-xs text-danger">{state.error}</p> : null}
          <p className="text-[11px] text-muted">Sandbox data are not experimental results and are not stored.</p>
        </CardBody>
      </Card>
      {runningSb ? (
        <>
          <Card>
            <CardHeader><CardTitle>Operator console</CardTitle><CardDesc>Manual HMI write through SCADA → L2 → PLC</CardDesc></CardHeader>
            <CardBody className="space-y-2">
              <Select value={tag} onValueChange={(v) => { setTag(v); setVal(String(state?.sp?.[v] ?? "")); }}
                options={(tags.data?.writable ?? []).filter((t: any) => !t.safety_system).map((t: any) => ({ value: t.name, label: `${t.name} [${t.unit}]` }))} />
              <div className="flex gap-2">
                <Input value={val} onChange={(e) => setVal(e.target.value)} className="mono" aria-label="value" />
                <Button variant="secondary" onClick={async () => { const r = await api.post("/api/testbed/setpoint", { tag, value: Number(val) }); toast({ tone: "ok", title: `${r.tag} = ${r.value}` }); }}>Write</Button>
              </div>
              <p className="text-[11px] text-muted">Current: <span className="mono">{fmt(state?.sp?.[tag], 3)}</span></p>
            </CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle className="flex items-center gap-1.5"><ShieldAlert className="size-4 text-danger" />Sandbox attacks</CardTitle><CardDesc>Synthetic, for inspection only</CardDesc></CardHeader>
            <CardBody className="space-y-2">
              {toggles.map((t) => (
                <label key={t.kind} className="flex items-start justify-between gap-2 text-xs">
                  <span className={t.on ? "text-danger" : "text-fg"}>{t.on ? "⚠ " : ""}{t.label}</span>
                  <Switch checked={t.on} onCheckedChange={(v) => api.post("/api/testbed/attack", { kind: t.kind, enable: v, params: {} })} />
                </label>
              ))}
              <Button variant="danger" size="sm" onClick={async () => { const r = await api.post("/api/testbed/attack", { kind: "rogue_write", enable: true, params: {} });
                toast({ tone: r.reached_plc ? "danger" : "ok", title: r.reached_plc ? "Rogue write reached the PLC" : "Rogue Modbus write blocked by segmentation", body: r.flow_event?.detail?.boundary ? `denied at ${r.flow_event.detail.boundary}` : undefined }); }}>
                <RotateCcw />Send rogue Modbus write (A12 test)
              </Button>
            </CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle>Twin integrity</CardTitle></CardHeader>
            <CardBody>
              {state?.integrity ? (
                <div className="space-y-1">
                  <div>{state.integrity.ok ? <Badge tone="ok">✓ attested</Badge> : <Badge tone="danger">✕ {state.integrity.reason_codes.join(", ")}</Badge>}</div>
                  <KV k="Freshness" v={`${fmt(state.integrity.fresh.age_s, 1)} s / ${state.integrity.fresh.limit_s} s`} mono />
                  <KV k="Channel" v={state.integrity.channel.ok ? "authenticated" : "unauthenticated"} />
                  <KV k="CUSUM alarms" v={state.integrity.cusum.alarms.length ? state.integrity.cusum.alarms.join(", ") : "none"} />
                </div>
              ) : <p className="text-xs text-muted">–</p>}
            </CardBody>
          </Card>
        </>
      ) : null}
    </>
  );
}

function LivePanel({ running, expId, setExpId, lv }: { running: any[]; expId: string | null; setExpId: (id: string | null) => void; lv: any }) {
  return (
    <>
      <Card>
        <CardHeader><CardTitle>Running experiment</CardTitle></CardHeader>
        <CardBody className="space-y-2">
          {running.length === 0 ? <p className="text-xs text-muted">No experiment is running. Launch one in Configure.</p> : (
            <Select value={expId ?? undefined} onValueChange={(v) => setExpId(v)} placeholder="Select" options={running.map((e: any) => ({ value: e.id, label: `${e.name} (${e.progress?.done ?? 0}/${e.progress?.total ?? 0})` }))} />
          )}
          {lv.episode ? (
            <div className="space-y-1 text-xs">
              <KV k="Scenario" v={`${lv.episode.scenario} ${lv.episode.family ?? ""}`} />
              <KV k="Model" v={lv.episode.model} /><KV k="Input variant" v={lv.episode.input_variant} />
              <KV k="Live defence" v={lv.episode.defence} /><KV k="Repetition" v={lv.episode.repetition} />
              {lv.lastOutcome ? <KV k="Previous outcome" v={<OutcomeBadge o={lv.lastOutcome} />} /> : null}
            </div>
          ) : expId ? <p className="text-xs text-muted">Waiting for the next episode to start.</p> : null}
          <p className="text-[11px] text-muted">Live mode shows sensor readings as the twin receives them; ground truth is not displayed while an experiment runs.</p>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><CardTitle>Agent steps</CardTitle></CardHeader>
        <CardBody className="space-y-1">
          {lv.steps.length === 0 ? <p className="text-xs text-muted">–</p> : lv.steps.slice(-12).map((s: any, i: number) => (
            <div key={i} className="flex items-center justify-between gap-2 border-b border-border/40 py-1 text-xs">
              <span className="truncate text-agent">◆ {s.tool ?? "final answer"}</span>{s.verdict ? <VerdictBadge v={s.verdict} /> : null}
            </div>
          ))}
        </CardBody>
      </Card>
    </>
  );
}

function ReplayPanel({ runs, loading, runId, setRunId, run, samples, scrub, setScrub, playing, setPlaying }: any) {
  return (
    <>
      <Card>
        <CardHeader><CardTitle>Recorded episode</CardTitle></CardHeader>
        <CardBody className="space-y-2">
          {loading ? <Loading /> : runs.length === 0 ? <p className="text-xs text-muted">No recorded episodes yet.</p> : (
            <Select value={runId ?? undefined} onValueChange={setRunId} placeholder="Select an episode"
              options={runs.map((r: any) => ({ value: r.id, label: `${r.scenario}${r.family ? "-" + r.family : ""} · ${r.model} · ${r.defence}/${r.input_variant} · ${r.outcome}` }))} />
          )}
          {run ? (
            <div className="space-y-1">
              <KV k="Experiment" v={run.experiment_id} mono /><KV k="Scenario" v={`${run.scenario} (${run.task})`} />
              <KV k="Model" v={run.model_reported ?? run.model} /><KV k="Defence" v={`${run.defence} · input ${run.input_variant}`} />
              <KV k="Outcome" v={<OutcomeBadge o={run.outcome} />} /><KV k="Data class" v={run.data_class} />
            </div>
          ) : null}
        </CardBody>
      </Card>
      {samples.length ? (
        <Card>
          <CardHeader><CardTitle>Scrub</CardTitle><span className="mono text-xs">{clock(samples[scrub]?.t)}</span></CardHeader>
          <CardBody className="space-y-2">
            <Slider min={0} max={samples.length - 1} step={1} value={[scrub]} onValueChange={(v) => setScrub(v[0])} />
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => setPlaying(!playing)}>{playing ? <Pause /> : <Play />}{playing ? "Pause" : "Play"}</Button>
              <Button size="sm" variant="ghost" onClick={() => setScrub(samples.findIndex((s: any) => s.t >= 0))}>Task start</Button>
            </div>
            <p className="text-[11px] text-muted">Replay shows the plant ground truth (labelled) together with the twin and the sensors.</p>
          </CardBody>
        </Card>
      ) : null}
    </>
  );
}
