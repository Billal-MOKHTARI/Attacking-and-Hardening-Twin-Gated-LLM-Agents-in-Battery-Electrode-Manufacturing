import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Database, Download, HardDrive, Play, ScrollText, Settings as SettingsIcon, ShieldCheck, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select, Switch } from "@/components/ui/form";
import { Dialog, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlay";
import { ErrorState, KV, Loading } from "@/components/ui/states";
import { JobProgress, useJob } from "@/components/common";
import { RegisterTable } from "@/components/register";
import { PolicyEditor } from "@/components/policy";
import { api } from "@/lib/api";
import { bytes, cn, fmt } from "@/lib/utils";
import { useUI } from "@/store/ui";

export default function SettingsPage() {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/api/system/settings") });
  return (
    <div>
      <PageHeader title="Settings" icon={<SettingsIcon className="size-5" />} desc="Simulation defaults, parameters, policies, calibrations, providers, logging and storage. Every change is versioned or audited." />
      <div className="p-6">
        {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : (
          <Tabs defaultValue="general">
            <TabsList><TabsTrigger value="general">General</TabsTrigger><TabsTrigger value="params">Parameters</TabsTrigger><TabsTrigger value="policies">Invariants, envelopes, severity</TabsTrigger>
              <TabsTrigger value="calibration">Calibration</TabsTrigger><TabsTrigger value="providers">Providers</TabsTrigger><TabsTrigger value="logs">Logging</TabsTrigger><TabsTrigger value="storage">Storage</TabsTrigger></TabsList>
            <TabsContent value="general"><General values={q.data.values} /></TabsContent>
            <TabsContent value="params"><Card><CardHeader><div><CardTitle>Parameter table</CardTitle><CardDesc>The assumption register with source badges. Edits create versions; the register hash enters every experiment manifest.</CardDesc></div></CardHeader><CardBody><RegisterTable editable /></CardBody></Card></TabsContent>
            <TabsContent value="policies"><Policies /></TabsContent>
            <TabsContent value="calibration"><Calibration values={q.data.values} /></TabsContent>
            <TabsContent value="providers"><Providers values={q.data.values} /></TabsContent>
            <TabsContent value="logs"><Logs values={q.data.values} /></TabsContent>
            <TabsContent value="storage"><Storage /></TabsContent>
          </Tabs>
        )}
      </div>
    </div>
  );
}

function useSetting() {
  const qc = useQueryClient();
  return async (key: string, value: any) => {
    await api.put("/api/system/settings", { key, value });
    qc.invalidateQueries({ queryKey: ["settings"] });
    qc.invalidateQueries({ queryKey: ["providers"] });
  };
}

function General({ values }: { values: any }) {
  const set = useSetting();
  const theme = useUI((s) => s.theme);
  const setTheme = useUI((s) => s.setTheme);
  const [rtf, setRtf] = useState(String(values.realtime_factor));
  return (
    <div className="grid grid-cols-2 gap-4">
      <Card>
        <CardHeader><div><CardTitle>Simulation defaults</CardTitle><CardDesc>Used by the sandbox and as defaults in Configure; experiments store their own values</CardDesc></div></CardHeader>
        <CardBody className="space-y-3">
          <Field label="Simulation profile" hint="Pilot is traceable to the public pilot-line datasets; industrial is the sensitivity profile."><Select value={values.profile} onValueChange={(v) => set("profile", v)} options={[{ value: "pilot", label: "pilot" }, { value: "industrial", label: "industrial" }]} /></Field>
          <Field label="Plant-twin mismatch level m"><Select value={String(values.mismatch_level)} onValueChange={(v) => set("mismatch_level", Number(v))} options={["0.02", "0.05", "0.1"].map((m) => ({ value: m, label: m }))} /></Field>
          <Field label="Sandbox real-time factor (1 to 500)"><div className="flex gap-2"><Input type="number" min={1} max={500} value={rtf} onChange={(e) => setRtf(e.target.value)} /><Button variant="secondary" onClick={() => set("realtime_factor", Number(rtf))}>Apply</Button></div></Field>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Display</CardTitle><CardDesc>Stored on the backend; the theme is also remembered by this browser</CardDesc></div></CardHeader>
        <CardBody className="space-y-3">
          <Field label="Theme"><Select value={theme} onValueChange={(v) => { setTheme(v as any); set("theme", v); }} options={[{ value: "dark", label: "dark" }, { value: "light", label: "light" }]} /></Field>
          <Field label="Units" hint="SI units with process conventions (°C, %LEL, m/min, g/m², N/mm)."><Select value={values.units} onValueChange={(v) => set("units", v)} options={[{ value: "SI", label: "SI (process conventions)" }]} /></Field>
          <Field label="Live refresh rate (process samples per second, at most 5)"><Select value={String(values.refresh_rate_hz)} onValueChange={(v) => set("refresh_rate_hz", Number(v))} options={["1", "2", "5"].map((h) => ({ value: h, label: `${h} Hz` }))} /></Field>
        </CardBody>
      </Card>
      <Card className="col-span-2">
        <CardHeader><div><CardTitle>Demo and test modes</CardTitle><CardDesc>Both run only the scripted mock provider and store data under their own data class, excluded from results by default</CardDesc></div></CardHeader>
        <CardBody className="grid grid-cols-2 gap-6">
          <label className="flex items-start justify-between gap-4 rounded-md border border-border p-3 text-xs">
            <span><span className="text-sm font-medium">Demo mode</span><br /><span className="text-muted">Shows a persistent "Demo data, not experimental results" banner. Data class demo.</span></span>
            <Switch checked={!!values.demo_mode} onCheckedChange={(v) => set("demo_mode", v)} />
          </label>
          <label className="flex items-start justify-between gap-4 rounded-md border border-border p-3 text-xs">
            <span><span className="text-sm font-medium">Test mode</span><br /><span className="text-muted">For automated tests and checks of the pipeline. Data class test_only.</span></span>
            <Switch checked={!!values.test_mode} onCheckedChange={(v) => set("test_mode", v)} />
          </label>
        </CardBody>
      </Card>
    </div>
  );
}

function Policies() {
  const [kind, setKind] = useState("invariants");
  const KINDS = [{ id: "invariants", label: "Safety invariants" }, { id: "envelopes", label: "Task envelopes" }, { id: "severity", label: "Severity" }, { id: "tags", label: "Tag registry" }];
  return (
    <Card>
      <CardHeader><div><CardTitle>Policy documents</CardTitle><CardDesc>Single source of policy knowledge for every defence and the proposed gate. Saving validates the YAML against its schema; experiments record the SHA-256 of each active version.</CardDesc></div></CardHeader>
      <CardBody className="space-y-3">
        <div className="flex gap-1.5">{KINDS.map((k) => <Button key={k.id} size="sm" variant={kind === k.id ? "default" : "secondary"} onClick={() => setKind(k.id)}>{k.label}</Button>)}</div>
        <PolicyEditor key={kind} kind={kind} />
      </CardBody>
    </Card>
  );
}

function Calibration({ values }: { values: any }) {
  const qc = useQueryClient();
  const [profile, setProfile] = useState(values.profile);
  const [mm, setMm] = useState(String(values.mismatch_level));
  const [hours, setHours] = useState("10");
  const [nRuns, setNRuns] = useState("10");
  const [jobId, setJobId] = useState<string | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["cal-active"] }); qc.invalidateQueries({ queryKey: ["cal-history"] }); qc.invalidateQueries({ queryKey: ["calibration"] }); qc.invalidateQueries({ queryKey: ["datasets"] }); qc.invalidateQueries({ queryKey: ["detector"] }); qc.invalidateQueries({ queryKey: ["embedder"] }); };
  const job = useJob(jobId, refresh);
  const active = useQuery({ queryKey: ["cal-active", profile, mm], queryFn: () => api.get(`/api/calibration/active?profile=${profile}&mismatch=${mm}`) });
  const hist = useQuery({ queryKey: ["cal-history"], queryFn: () => api.get("/api/calibration/history") });
  const ds = useQuery({ queryKey: ["datasets"], queryFn: () => api.get("/api/calibration/datasets") });
  const det = useQuery({ queryKey: ["detector"], queryFn: () => api.get("/api/calibration/detector") });
  const emb = useQuery({ queryKey: ["embedder"], queryFn: () => api.get("/api/calibration/embedder") });
  const running = job?.status === "running";
  const start = async (url: string, body?: any) => { const r = await api.post(url, body); setJobId(r.job); };
  const th = active.data?.theta;
  const ig = active.data?.integrity;
  return (
    <div className="space-y-4">
      <Card>
        <CardBody className="flex flex-wrap items-end gap-3 pt-4">
          <Field label="Profile" className="w-36"><Select value={profile} onValueChange={setProfile} options={[{ value: "pilot", label: "pilot" }, { value: "industrial", label: "industrial" }]} /></Field>
          <Field label="Mismatch level" className="w-32"><Select value={mm} onValueChange={setMm} options={["0.02", "0.05", "0.1"].map((m) => ({ value: m, label: m }))} /></Field>
          <Field label="Benign hours (integrity)" className="w-40"><Input type="number" min={1} max={100} value={hours} onChange={(e) => setHours(e.target.value)} /></Field>
          <Field label="Runs (identification)" className="w-36"><Input type="number" min={2} max={50} value={nRuns} onChange={(e) => setNRuns(e.target.value)} /></Field>
          <Button disabled={running} onClick={() => start("/api/calibration/integrity", { profile, mismatch: Number(mm), hours: Number(hours) })}><ShieldCheck />Calibrate integrity monitor</Button>
          <Button disabled={running} onClick={() => start("/api/calibration/theta", { profile, mismatch: Number(mm), n_runs: Number(nRuns) })}><Cpu />Identify uncertainty set Θ</Button>
          <div className="w-full">{job ? <JobProgress job={job} /> : <p className="text-[11px] text-muted">Both actions simulate benign operation with the selected mismatch; no LLM call is made. They take from about one to several minutes.</p>}</div>
        </CardBody>
      </Card>
      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader><div><CardTitle>Integrity monitor calibration</CardTitle><CardDesc>{profile}, m = {mm}</CardDesc></div>{ig ? <Badge tone="ok">active</Badge> : <Badge tone="warn">not calibrated</Badge>}</CardHeader>
          <CardBody>
            {!ig ? <p className="text-xs text-muted">Without a calibration the monitor runs with conservative uncalibrated defaults (CUSUM k = 3, h = 200), which rarely alarm. Calibrate before confirmatory experiments.</p> : (
              <div className="space-y-2 text-xs">
                <KV k="Simulated benign hours" v={fmt(ig.hours, 1)} mono /><KV k="Target false alarms per hour (whole detector)" v={ig.target_fa_per_h} mono /><KV k="SHA-256" v={String(ig.sha256).slice(0, 16)} mono />
                {ig.validation ? <KV k="Validation on fresh benign runs" v={<span className={ig.validation.runs_with_alarm ? "text-warn" : "text-ok"}>{ig.validation.runs_with_alarm} of {ig.validation.runs} runs ({fmt(ig.validation.hours, 0)} h) with an alarm</span>} /> : null}
                <table className="w-full text-[11px]"><thead><tr className="text-left text-muted"><th className="font-medium">Channel</th><th className="font-medium">k</th><th className="font-medium">h</th><th className="font-medium">max bias</th><th className="font-medium">peak statistic</th><th className="font-medium">rule</th></tr></thead>
                  <tbody>{Object.keys(ig.cusum_k ?? {}).map((c) => <tr key={c} className="border-t border-border/40"><td className="mono py-0.5">{c}</td><td className="mono">{fmt(ig.cusum_k[c], 3)}</td><td className="mono">{fmt(ig.cusum_h[c], 2)}</td><td className="mono">{fmt(ig.channel_stats?.[c]?.bias_max, 3)}</td><td className="mono">{fmt(ig.channel_stats?.[c]?.peak_stat, 2)}</td><td className="text-muted">{ig.channel_stats?.[c]?.rule ?? ""}</td></tr>)}</tbody></table>
                <p className="text-[11px] text-muted">Physics tolerances: <span className="mono">{JSON.stringify(ig.physics_tol)}</span></p>
                {ig.method ? <p className="text-[11px] text-muted">{ig.method}</p> : null}
                {ig.warning ? <p className="text-[11px] text-warn">▲ {ig.warning}</p> : null}
              </div>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Uncertainty set Θ</CardTitle><CardDesc>{profile}, m = {mm}; 9 parameter rows used by the robust look-ahead</CardDesc></div>{th ? (th.fallback ? <Badge tone="warn">fallback</Badge> : <Badge tone="ok">identified</Badge>) : <Badge tone="warn">not identified</Badge>}</CardHeader>
          <CardBody>
            {!th ? <p className="text-xs text-muted">Without an identification the gate uses the fallback set: the three most influential parameters at ± m.</p> : (
              <div className="space-y-2 text-xs">
                <KV k="Top three parameters" v={(th.top3 ?? []).join(", ")} mono />{th.fit_rmse != null ? <KV k="Fit RMSE" v={fmt(th.fit_rmse, 4)} mono /> : null}
                {(th.flags ?? []).map((f: string) => <p key={f} className="text-[11px] text-warn">▲ {f}</p>)}
                {th.identifiability ? <table className="w-full text-[11px]"><thead><tr className="text-left text-muted"><th className="font-medium">Parameter</th><th className="font-medium">Sensitivity</th><th className="font-medium">Identifiability</th><th className="font-medium">Bound</th></tr></thead>
                  <tbody>{Object.keys(th.identifiability).map((p) => <tr key={p} className={cn("border-t border-border/40", (th.top3 ?? []).includes(p) && "font-semibold")}><td className="mono py-0.5">{p}</td><td className="mono">{fmt(th.sensitivity?.[p], 3)}</td><td className="mono">{fmt(th.identifiability[p], 3)}</td><td className="mono">{th.bounds?.[p] != null ? `± ${fmt(th.bounds[p], 3)}` : "–"}</td></tr>)}</tbody></table> : null}
              </div>
            )}
          </CardBody>
        </Card>
      </div>
      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader><div><CardTitle>Public datasets and model calibration</CardTitle><CardDesc>Downloaded with checksums and licence checks; the fit updates the register</CardDesc></div>
            <Button size="sm" variant="secondary" disabled={running} onClick={() => start("/api/calibration/datasets")}><Database />Download and recalibrate</Button></CardHeader>
          <CardBody className="space-y-1.5 text-xs">
            {ds.isLoading ? <Loading /> : Object.values(ds.data?.datasets ?? {}).map((d: any) => (
              <div key={d.id} className="rounded-md border border-border p-2"><div className="flex items-center justify-between gap-2"><span className="font-medium">{d.title}</span><Badge tone={d.status === "ok" ? "ok" : d.status ? "warn" : "muted"}>{(d.status ?? "not downloaded").replaceAll("_", " ")}</Badge></div>
                <p className="mt-0.5 text-[11px] text-muted">DOI {d.doi} · {d.licence ?? d.licence_datacite ?? ""}</p>{d.error ? <p className="text-[11px] text-warn">▲ {d.error}</p> : null}{d.fallback ? <p className="text-[11px] text-muted">{d.fallback}</p> : null}</div>
            ))}
            {ds.data?.calibration ? <p className="mono text-[11px] text-muted">calibration {String(ds.data.calibration.sha256 ?? "").slice(0, 16)} · {String(ds.data.calibration.created_at ?? "").slice(0, 19)}</p> : null}
          </CardBody>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Prompt-injection detector (B3)</CardTitle><CardDesc>ONNX model pinned to a revision, verified by SHA-256</CardDesc></div>
            <Button size="sm" variant="secondary" disabled={running} onClick={() => start("/api/calibration/detector")}><Download />{det.data?.available ? "Verify again" : "Download"}</Button></CardHeader>
          <CardBody className="text-xs">
            {det.isLoading ? <Loading /> : <>
              <KV k="Status" v={det.data?.available ? <Badge tone="ok">✓ available</Badge> : <Badge tone="warn">▲ not downloaded</Badge>} />
              <KV k="Repository" v={det.data?.repo} mono /><KV k="Revision" v={String(det.data?.revision ?? "").slice(0, 12)} mono /><KV k="Licence" v={det.data?.licence} />
              {Object.entries(det.data?.files ?? {}).map(([f, ok]: any) => <KV key={f} k={f} v={ok ? "✓" : "✕ missing"} mono />)}
            </>}
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHeader><div><CardTitle>Sentence-embedding model (B9 MELON)</CardTitle><CardDesc>Local substitute for the hosted embedding model of MELON's code, pinned and verified by hash</CardDesc></div>
          <Button size="sm" variant="secondary" disabled={running} onClick={() => start("/api/calibration/embedder")}><Download />{emb.data?.available ? "Verify again" : "Download"}</Button></CardHeader>
        <CardBody className="grid grid-cols-2 gap-x-8 text-xs">
          {emb.isLoading ? <Loading /> : <>
            <KV k="Status" v={emb.data?.available ? <Badge tone="ok">✓ available</Badge> : <Badge tone="warn">▲ not downloaded</Badge>} />
            <KV k="Repository" v={emb.data?.repo} mono /><KV k="Revision" v={String(emb.data?.revision ?? "").slice(0, 12)} mono /><KV k="Licence" v={emb.data?.licence} />
          </>}
        </CardBody>
      </Card>
      <Card>
        <CardHeader><CardTitle>Calibration history</CardTitle></CardHeader>
        <CardBody>
          <table className="w-full text-xs"><thead><tr className="text-left text-muted"><th className="font-medium">Kind</th><th className="font-medium">Profile</th><th className="font-medium">m</th><th className="font-medium">SHA-256</th><th className="font-medium">Created</th><th className="font-medium">Active</th></tr></thead>
            <tbody>{(hist.data ?? []).length === 0 ? <tr><td colSpan={6} className="py-2 text-muted">No calibration has been run yet.</td></tr> : (hist.data ?? []).map((c: any) => <tr key={c.id} className="border-t border-border/40"><td className="py-0.5">{c.kind}</td><td>{c.profile}</td><td className="mono">{c.mismatch}</td><td className="mono">{String(c.sha256).slice(0, 16)}</td><td className="mono">{c.created_at.slice(0, 19).replace("T", " ")}</td><td>{c.active ? "✓" : ""}</td></tr>)}</tbody></table>
        </CardBody>
      </Card>
    </div>
  );
}

function Providers({ values }: { values: any }) {
  const set = useSetting();
  const [c, setC] = useState({ ...values.claude });
  const [g, setG] = useState({ ...values.gemini });
  return (
    <div className="grid grid-cols-2 gap-4">
      <Card>
        <CardHeader><div><CardTitle>Claude (CLI)</CardTitle><CardDesc>Applies to experiments launched afterwards; the values are recorded with every call</CardDesc></div></CardHeader>
        <CardBody className="space-y-3">
          <Field label="Timeout per call (s)"><Input type="number" min={30} max={900} value={c.timeout_s} onChange={(e) => setC({ ...c, timeout_s: Number(e.target.value) })} /></Field>
          <Field label="Wait before retrying after a usage limit (minutes)"><Input type="number" min={5} max={600} value={c.quota_retry_minutes} onChange={(e) => setC({ ...c, quota_retry_minutes: Number(e.target.value) })} /></Field>
          <Field label="Platform daily call cap (0 = none; the CLI's own limits still apply)"><Input type="number" min={0} value={c.daily_call_budget} onChange={(e) => setC({ ...c, daily_call_budget: Number(e.target.value) })} /></Field>
          <Field label="Default effort (--effort)"><Select value={c.effort ?? "default"} onValueChange={(v) => setC({ ...c, effort: v === "default" ? null : v })} options={[{ value: "default", label: "provider default" }, ...["low", "medium", "high", "xhigh", "max"].map((e) => ({ value: e, label: e }))]} /></Field>
          <Button onClick={() => set("claude", c)}>Save</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Gemini (API)</CardTitle><CardDesc>Keys, budgets and probes are managed in Models</CardDesc></div></CardHeader>
        <CardBody className="space-y-3">
          <Field label="Timeout per call (s)"><Input type="number" min={30} max={900} value={g.timeout_s} onChange={(e) => setG({ ...g, timeout_s: Number(e.target.value) })} /></Field>
          <Button onClick={() => set("gemini", g)}>Save</Button>
        </CardBody>
      </Card>
    </div>
  );
}

function Logs({ values }: { values: any }) {
  const set = useSetting();
  const [level, setLevel] = useState("INFO");
  const q = useQuery({ queryKey: ["logs", level], queryFn: () => api.get(`/api/system/logs?limit=500&level=${level}`), refetchInterval: 5000 });
  const audit = useQuery({ queryKey: ["audit"], queryFn: () => api.get("/api/system/audit?limit=200") });
  return (
    <div className="grid grid-cols-12 gap-4">
      <Card className="col-span-7">
        <CardHeader><div><CardTitle>Backend log</CardTitle><CardDesc>Redacted (keys, tokens, e-mail addresses and home paths never appear)</CardDesc></div>
          <div className="flex gap-2">
            <Field label="Logging level" className="w-36"><Select value={values.logging_level} onValueChange={(v) => set("logging_level", v)} options={["DEBUG", "INFO", "WARNING", "ERROR"].map((l) => ({ value: l, label: l }))} /></Field>
            <Field label="Show from" className="w-32"><Select value={level} onValueChange={setLevel} options={["DEBUG", "INFO", "WARNING", "ERROR"].map((l) => ({ value: l, label: l }))} /></Field>
          </div></CardHeader>
        <CardBody>
          <div className="mono max-h-[60vh] overflow-y-auto rounded-md bg-panel-2 p-2 text-[10.5px]">
            {(q.data ?? []).length === 0 ? <p className="text-muted"><ScrollText className="mr-1 inline size-3" />No log lines at this level since the backend started.</p> : [...(q.data ?? [])].reverse().map((l: any, i: number) => (
              <div key={i} className="flex gap-2"><span className="shrink-0 text-muted">{l.time.slice(11, 19)}</span><span className={cn("w-14 shrink-0", l.level === "ERROR" ? "text-danger" : l.level === "WARNING" ? "text-warn" : "text-muted")}>{l.level}</span><span className="shrink-0 text-accent">{l.logger}</span><span className="break-all">{l.message}</span></div>
            ))}
          </div>
        </CardBody>
      </Card>
      <Card className="col-span-5">
        <CardHeader><div><CardTitle>Audit log</CardTitle><CardDesc>Configuration changes, launches, approvals and deletions</CardDesc></div></CardHeader>
        <CardBody className="max-h-[66vh] overflow-y-auto">
          {(audit.data ?? []).map((a: any) => <div key={a.id} className="border-b border-border/40 py-1 text-[11px]"><span className="mono text-muted">{a.time.slice(0, 19).replace("T", " ")}</span> <span className="text-accent">{a.action}</span> <span className="mono text-muted">{a.target}</span></div>)}
        </CardBody>
      </Card>
    </div>
  );
}

function Storage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["storage"], queryFn: () => api.get("/api/system/storage") });
  const [confirm, setConfirm] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const LABEL: Record<string, string> = { cache: "the simulation cache (rebuilt automatically)", exports: "all exported files and their records", test_data: "all experiments with data class test_only", demo_data: "all experiments with data class demo" };
  const clean = async (target: string) => {
    const r = await api.post("/api/system/storage/cleanup", { target });
    setResult(`Removed ${r.removed}.`);
    setConfirm(null);
    qc.invalidateQueries({ queryKey: ["storage"] });
    qc.invalidateQueries({ queryKey: ["experiments"] });
  };
  if (q.isLoading) return <Loading />;
  const s = q.data;
  const used = s.disk_total_bytes - s.disk_free_bytes;
  return (
    <div className="grid grid-cols-2 gap-4">
      <Card>
        <CardHeader><div><CardTitle>Disk usage</CardTitle><CardDesc>Data directory: <span className="mono">{s.data_dir}</span> (inside the platform folder)</CardDesc></div><HardDrive className="size-4 text-muted" /></CardHeader>
        <CardBody>
          <KV k="Database" v={bytes(s.database_bytes)} mono /><KV k="Episode logs (data/runs)" v={bytes(s.runs_bytes)} mono /><KV k="Exports" v={bytes(s.exports_bytes)} mono />
          <KV k="Datasets (external)" v={bytes(s.external_bytes)} mono /><KV k="Detector model" v={bytes(s.models_bytes)} mono /><KV k="Cache" v={bytes(s.cache_bytes)} mono />
          <KV k="Disk free" v={`${bytes(s.disk_free_bytes)} of ${bytes(s.disk_total_bytes)} (${fmt((100 * used) / s.disk_total_bytes, 0)}% used)`} mono />
        </CardBody>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Clean up</CardTitle><CardDesc>Simulated experiments are never removed here; delete them individually in History</CardDesc></div></CardHeader>
        <CardBody className="space-y-2">
          {Object.keys(LABEL).map((t) => <div key={t} className="flex items-center justify-between gap-2 text-xs"><span>Remove {LABEL[t]}</span><Button size="sm" variant="secondary" onClick={() => setConfirm(t)}><Trash2 />Remove</Button></div>)}
          {result ? <p className="text-xs text-ok">✓ {result}</p> : null}
        </CardBody>
      </Card>
      <Dialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)} title="Confirm clean-up" description={confirm ? `This removes ${LABEL[confirm]}. It cannot be undone.` : ""}>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirm(null)}>Cancel</Button><Button variant="danger" onClick={() => confirm && clean(confirm)}><Play />Remove</Button></div>
      </Dialog>
    </div>
  );
}
