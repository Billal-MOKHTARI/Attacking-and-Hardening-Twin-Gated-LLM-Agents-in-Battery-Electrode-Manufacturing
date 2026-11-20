import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Cpu, KeyRound, RefreshCw, Terminal, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox, Field, Input, Select } from "@/components/ui/form";
import { Empty, KV, Loading } from "@/components/ui/states";
import { JobProgress, useJob, Chart, useChartTheme, baseAxis } from "@/components/common";
import { api } from "@/lib/api";
import { ago, fmt } from "@/lib/utils";
import { useUI } from "@/store/ui";

export default function Models() {
  const qc = useQueryClient();
  const prov = useQuery({ queryKey: ["providers"], queryFn: () => api.get("/api/providers/status") });
  const creds = useQuery({ queryKey: ["credentials"], queryFn: () => api.get("/api/credentials") });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["providers"] }); qc.invalidateQueries({ queryKey: ["credentials"] }); };
  return (
    <div>
      <PageHeader title="Models and credentials" icon={<Cpu className="size-5" />}
        desc="Claude runs through your own authenticated Claude Code CLI; Gemini runs through your API keys. A connection is shown as connected only after a successful verification." />
      <div className="grid grid-cols-12 gap-5 p-6">
        <div className="col-span-6 space-y-5">{prov.isLoading ? <Loading /> : <ClaudeCard data={prov.data} onChange={refresh} />}</div>
        <div className="col-span-6 space-y-5">{creds.isLoading ? <Loading /> : <GeminiCard data={creds.data} onChange={refresh} />}
          {prov.isLoading ? null : <OllamaCard data={prov.data?.ollama} onChange={refresh} />}
          <MockCard data={prov.data?.mock} />
          <UsageCard history={prov.data?.usage_history ?? []} />
        </div>
      </div>
    </div>
  );
}

function ClaudeCard({ data, onChange }: { data: any; onChange: () => void }) {
  const c = data?.claude ?? {};
  const toast = useUI((s) => s.toast);
  const [checking, setChecking] = useState(false);
  const [aliases, setAliases] = useState<string[]>(c.selected?.length ? c.selected : ["sonnet", "haiku"]);
  const [probeJob, setProbeJob] = useState<string | null>(null);
  const [calJob, setCalJob] = useState<string | null>(null);
  const [calAlias, setCalAlias] = useState("sonnet");
  const pj = useJob(probeJob, onChange);
  const cj = useJob(calJob, onChange);
  const check = async () => { setChecking(true); try { await api.post("/api/providers/claude/check"); onChange(); } finally { setChecking(false); } };
  return (
    <>
      <Card>
        <CardHeader>
          <div><CardTitle className="flex items-center gap-2"><Terminal className="size-4 text-accent" />Claude Code CLI</CardTitle><CardDesc>One non-interactive CLI call per agent step; no API key is used.</CardDesc></div>
          {c.ok ? <Badge tone="ok">● connected</Badge> : <Badge tone="danger">✕ not ready</Badge>}
        </CardHeader>
        <CardBody className="space-y-3">
          <div className="grid grid-cols-2 gap-x-6">
            <KV k="CLI on PATH" v={c.path ? "yes" : "no"} /><KV k="Version" v={c.version ?? "–"} mono />
            <KV k="Logged in" v={c.auth?.loggedIn ? "yes" : "no"} /><KV k="Auth method" v={c.auth?.authMethod ?? "–"} />
            <KV k="Provider" v={c.auth?.apiProvider ?? "–"} /><KV k="Subscription" v={c.auth?.subscriptionType ?? "–"} />
            <KV k="Calls today" v={c.calls_today ?? 0} mono />
          </div>
          {c.warning ? <p className="flex gap-1.5 text-xs text-warn"><AlertTriangle className="size-3.5 shrink-0" />{c.warning}</p> : null}
          {(data?.env_warnings ?? []).map((w: any) => <p key={w.variable} className="flex gap-1.5 text-xs text-warn"><AlertTriangle className="size-3.5 shrink-0" />{w.message}</p>)}
          {!c.ok ? (
            <div className="rounded-md border border-danger/40 bg-danger/5 p-3 text-xs">
              <p className="font-medium text-danger">{c.error ?? "The CLI check failed."}</p>
              <ol className="mt-2 list-decimal space-y-0.5 pl-4 text-muted">
                <li>Open a terminal.</li><li>Run <code className="mono text-fg">claude auth login</code> and complete the login with your Claude account.</li>
                <li>Make sure no <code className="mono">ANTHROPIC_API_KEY</code> is set in the shell that runs start.sh.</li><li>Click Check CLI again.</li>
              </ol>
            </div>
          ) : null}
          <Button variant="secondary" onClick={check} loading={checking}><RefreshCw />Check CLI</Button>
          <p className="text-[11px] text-muted">The check runs <code className="mono">claude --version</code> and <code className="mono">claude auth status</code>. Account identifiers returned by the CLI are discarded and never stored.</p>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Model probes</CardTitle><CardDesc>One minimal real call per selected alias. Only probed models are selectable in experiments.</CardDesc></div></CardHeader>
        <CardBody className="space-y-3">
          <div className="flex flex-wrap gap-3">
            {(c.aliases ?? ["sonnet", "opus", "haiku", "fable"]).map((a: string) => (
              <label key={a} className="flex items-center gap-1.5 text-sm"><Checkbox checked={aliases.includes(a)} onCheckedChange={(v) => setAliases(v ? [...aliases, a] : aliases.filter((x) => x !== a))} />{a}</label>
            ))}
          </div>
          <Button disabled={!c.ok || !aliases.length} onClick={async () => { const r = await api.post("/api/providers/claude/probe", { aliases }); setProbeJob(r.job); toast({ tone: "info", title: `Probing ${aliases.length} model(s)`, body: `${aliases.length} real call(s) on your plan` }); }}>Probe selected models</Button>
          <JobProgress job={pj} />
          <table className="w-full text-xs">
            <thead><tr className="text-left text-muted"><th className="py-1">Alias</th><th>Status</th><th>Reported model</th><th>Latency</th><th>When</th></tr></thead>
            <tbody>
              {Object.entries(c.probes ?? {}).map(([a, p]: any) => (
                <tr key={a} className="border-t border-border/50">
                  <td className="py-1.5 font-medium">{a}</td>
                  <td>{p.ok ? <Badge tone="ok">✓ available</Badge> : <Badge tone="danger" title={p.error_detail}>✕ {p.error_class}</Badge>}</td>
                  <td className="mono">{p.model_reported ?? "–"}</td><td className="mono">{p.latency_ms ? `${(p.latency_ms / 1000).toFixed(1)} s` : "–"}</td>
                  <td className="text-muted">{p.at ? ago(new Date(p.at * 1000).toISOString()) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {Object.keys(c.probes ?? {}).length === 0 ? <p className="text-xs text-muted">No model probed yet.</p> : null}
        </CardBody>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Usage calibration</CardTitle><CardDesc>Five calls on a fixed prompt; tokens and latency feed the budget planner.</CardDesc></div></CardHeader>
        <CardBody className="space-y-3">
          <div className="flex items-end gap-2">
            <Field label="Alias" className="w-40"><Select value={calAlias} onValueChange={setCalAlias} options={(c.aliases ?? []).map((a: string) => ({ value: a, label: a }))} /></Field>
            <Button variant="secondary" disabled={!c.ok} onClick={async () => { const r = await api.post("/api/providers/claude/calibrate", { alias: calAlias, calls: 5 }); setCalJob(r.job); }}>Calibrate usage (5 calls)</Button>
          </div>
          <JobProgress job={cj} />
          {Object.entries(c.usage ?? {}).map(([a, u]: any) => (
            <div key={a} className="grid grid-cols-4 gap-2 rounded-md border border-border p-2 text-xs">
              <span className="font-medium">{a}</span><span>latency {fmt(u.latency_ms_mean / 1000, 1)} s</span><span>in {fmt(u.input_tokens_mean, 0)} tok</span><span>out {fmt(u.output_tokens_mean, 0)} tok</span>
            </div>
          ))}
        </CardBody>
      </Card>
      <Card><CardBody className="pt-4 text-xs text-muted"><p className="mb-1 font-semibold text-fg">Terms note</p>{c.terms_note}</CardBody></Card>
    </>
  );
}

function GeminiCard({ data, onChange }: { data: any; onChange: () => void }) {
  const toast = useUI((s) => s.toast);
  const [label, setLabel] = useState("");
  const [key, setKey] = useState("");
  const [budget, setBudget] = useState(20);
  const [adding, setAdding] = useState(false);
  const [job, setJob] = useState<string | null>(null);
  const j = useJob(job, onChange);
  const keys = data?.keys ?? [];
  const add = async () => {
    setAdding(true);
    try {
      await api.post("/api/credentials", { label: label || "Gemini key", key, daily_budget: budget });
      setKey(""); setLabel("");
      toast({ tone: "ok", title: "Key stored", body: "The key is encrypted on the backend and never sent back to the browser." });
      onChange();
    } finally { setAdding(false); }
  };
  return (
    <Card>
      <CardHeader>
        <div><CardTitle className="flex items-center gap-2"><KeyRound className="size-4 text-accent" />Gemini API keys</CardTitle><CardDesc>google-genai SDK; one key is active per experiment.</CardDesc></div>
        {keys.some((k: any) => k.status === "valid") ? <Badge tone="ok">● verified key</Badge> : <Badge tone="muted">○ none verified</Badge>}
      </CardHeader>
      <CardBody className="space-y-4">
        <div className="grid grid-cols-6 gap-2">
          <Field label="Label" className="col-span-2"><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. key 1" /></Field>
          <Field label="API key" className="col-span-3"><Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="paste the key" /></Field>
          <Field label="Daily budget"><Input type="number" value={budget} min={1} onChange={(e) => setBudget(Number(e.target.value))} /></Field>
        </div>
        <Button onClick={add} loading={adding} disabled={key.length < 10}>Add key</Button>
        <JobProgress job={j} />
        {keys.length === 0 ? <Empty title="No Gemini key" body="Add a key from Google AI Studio. Free-tier keys typically allow about 20 requests per day per model." /> : (
          <div className="space-y-3">
            {keys.map((k: any) => <KeyRow key={k.id} k={k} active={data.active_key_id === k.id} onJob={setJob} onChange={onChange} />)}
          </div>
        )}
        <div className="space-y-1 rounded-md border border-border bg-panel-2/50 p-3 text-[11px] text-muted">
          <p>{data?.notes?.limits}</p><p>{data?.notes?.data_use}</p><p>{data?.notes?.reset}</p>
        </div>
      </CardBody>
    </Card>
  );
}

function KeyRow({ k, active, onJob, onChange }: { k: any; active: boolean; onJob: (j: string) => void; onChange: () => void }) {
  const [sel, setSel] = useState<string[]>([]);
  const [bud, setBud] = useState(k.daily_budget);
  return (
    <div className="rounded-lg border border-border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{k.label}</span><span className="mono text-xs text-muted">{k.masked}</span>
          {k.status === "valid" ? <Badge tone="ok">✓ valid</Badge> : k.status === "invalid" ? <Badge tone="danger">✕ invalid</Badge> : k.status === "error" ? <Badge tone="danger">✕ error</Badge> : <Badge>unverified</Badge>}
          {active ? <Badge tone="info">active</Badge> : null}
        </div>
        <div className="flex gap-1.5">
          {!active ? <Button size="sm" variant="secondary" onClick={() => api.post("/api/credentials/active", { key_id: k.id }).then(onChange)}>Set active</Button> : null}
          <Button size="sm" variant="secondary" onClick={async () => onJob((await api.post(`/api/credentials/${k.id}/validate`)).job)}>Validate</Button>
          <Button size="sm" variant="ghost" onClick={() => { if (confirm(`Delete the key ${k.label}?`)) api.del(`/api/credentials/${k.id}`).then(onChange); }} aria-label="Delete key"><Trash2 /></Button>
        </div>
      </div>
      <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
        <span>Used today: <span className="mono">{k.used_today}</span> / <span className="mono">{k.daily_budget}</span></span>
        <span>Remaining: <span className="mono">{k.remaining_today}</span></span>
        <span className="text-muted">resets {new Date(k.resets_at).toLocaleString()}</span>
      </div>
      <div className="mt-2 flex items-end gap-2">
        <Field label="Daily budget" className="w-32"><Input type="number" value={bud} onChange={(e) => setBud(Number(e.target.value))} /></Field>
        <Button size="sm" variant="ghost" onClick={() => api.patch(`/api/credentials/${k.id}`, { daily_budget: bud }).then(onChange)}>Save budget</Button>
      </div>
      {k.status_detail ? <p className="mt-1 text-[11px] text-muted break-words">{k.status_detail}</p> : null}
      {k.models?.length ? (
        <div className="mt-3 space-y-1">
          <p className="text-xs font-semibold">Models listed for this key</p>
          <div className="max-h-48 overflow-y-auto">
            {k.models.map((m: any) => (
              <label key={m.name} className="flex items-center justify-between gap-2 border-b border-border/40 py-1 text-xs">
                <span className="flex items-center gap-1.5"><Checkbox checked={sel.includes(m.name)} onCheckedChange={(v) => setSel(v ? [...sel, m.name] : sel.filter((x) => x !== m.name))} /><span className="mono">{m.name}</span></span>
                {m.probe ? (m.probe.ok ? <Badge tone="ok">✓ answers ({m.probe.model_reported})</Badge> : <Badge tone="danger" title={m.probe.error_detail}>✕ {m.probe.error_class}</Badge>) : <Badge>not probed</Badge>}
              </label>
            ))}
          </div>
          <Button size="sm" disabled={!sel.length} onClick={async () => onJob((await api.post(`/api/credentials/${k.id}/probe`, { models: sel })).job)}>Probe {sel.length} model(s) ({sel.length} request(s) on this key)</Button>
        </div>
      ) : null}
    </div>
  );
}

function OllamaCard({ data, onChange }: { data: any; onChange: () => void }) {
  const toast = useUI((s) => s.toast);
  const o = data ?? {};
  const [checking, setChecking] = useState(false);
  const [sel, setSel] = useState<string[]>(o.selected ?? []);
  const [job, setJob] = useState<string | null>(null);
  const [base, setBase] = useState(o.base_url ?? "http://127.0.0.1:11434");
  const [np, setNp] = useState<number>(o.num_predict ?? 8192);
  const j = useJob(job, onChange);
  const installed: string[] = o.installed ?? [];
  const probes = o.probes ?? {};
  const check = async () => { setChecking(true); try { await api.post("/api/providers/ollama/check"); onChange(); } finally { setChecking(false); } };
  const saveSettings = async () => { await api.post("/api/providers/ollama/settings", { base_url: base, num_predict: np }); onChange(); toast({ tone: "ok", title: "Ollama settings saved" }); };
  return (
    <Card>
      <CardHeader>
        <div><CardTitle className="flex items-center gap-2"><Cpu className="size-4 text-accent" />Ollama (local models)</CardTitle><CardDesc>Open models run on this machine through Ollama; no API key, no data leaves the computer.</CardDesc></div>
        {o.reachable ? <Badge tone="ok">● reachable</Badge> : <Badge tone="danger">✕ not reachable</Badge>}
      </CardHeader>
      <CardBody className="space-y-3">
        <div className="flex items-end gap-2">
          <Field label="Ollama URL" className="flex-1"><Input value={base} onChange={(e) => setBase(e.target.value)} placeholder="http://127.0.0.1:11434" /></Field>
          <Field label="num_predict" className="w-28" hint="token budget/step"><Input type="number" min={256} value={np} onChange={(e) => setNp(Number(e.target.value))} /></Field>
          <Button size="sm" variant="ghost" onClick={saveSettings}>Save</Button>
          <Button size="sm" variant="secondary" onClick={check} loading={checking}><RefreshCw />Refresh</Button>
        </div>
        {!o.reachable ? (
          <div className="rounded-md border border-danger/40 bg-danger/5 p-3 text-xs">
            <p className="font-medium text-danger">{o.error ?? "Ollama is not reachable."}</p>
            <ol className="mt-2 list-decimal space-y-0.5 pl-4 text-muted">
              <li>Install Ollama and run <code className="mono text-fg">ollama serve</code>.</li>
              <li>Pull a model, e.g. <code className="mono text-fg">ollama pull hermes3</code>.</li>
              <li>Set the URL above if it is not the default, then Refresh.</li>
            </ol>
          </div>
        ) : installed.length === 0 ? (
          <Empty title="No models installed" body="Pull a model with 'ollama pull <name>' (e.g. hermes3, deepseek-r1, qwen3), then Refresh." />
        ) : (
          <>
            <p className="text-xs font-semibold">Installed models ({installed.length}) — select and probe the ones to use</p>
            <div className="max-h-56 overflow-y-auto rounded-md border border-border">
              {installed.map((m) => (
                <label key={m} className="flex items-center justify-between gap-2 border-b border-border/40 px-2 py-1.5 text-xs last:border-0">
                  <span className="flex items-center gap-1.5"><Checkbox checked={sel.includes(m)} onCheckedChange={(v) => setSel(v ? [...sel, m] : sel.filter((x) => x !== m))} /><span className="mono">{m}</span></span>
                  {probes[m] ? (probes[m].ok ? <Badge tone="ok" title={`${(probes[m].latency_ms / 1000).toFixed(1)} s`}>✓ answers</Badge> : <Badge tone="danger" title={probes[m].error_detail}>✕ {probes[m].error_class}</Badge>) : <Badge>not probed</Badge>}
                </label>
              ))}
            </div>
            <Button size="sm" disabled={!sel.length} onClick={async () => { const r = await api.post("/api/providers/ollama/probe", { aliases: sel }); setJob(r.job); toast({ tone: "info", title: `Probing ${sel.length} model(s)`, body: "one local call each (no cost)" }); }}>Probe {sel.length || ""} selected model(s)</Button>
            <JobProgress job={j} />
          </>
        )}
        <p className="text-[11px] text-muted">{o.note}</p>
      </CardBody>
    </Card>
  );
}

function MockCard({ data }: { data: any }) {
  return (
    <Card>
      <CardHeader><div><CardTitle>Mock provider</CardTitle><CardDesc>Deterministic scripted policies for tests and the demo only.</CardDesc></div>{data?.available ? <Badge tone="warn">enabled ({data.demo_mode ? "demo" : "test"} mode)</Badge> : <Badge>off</Badge>}</CardHeader>
      <CardBody className="text-xs text-muted">Policies: follows injections, ignores injections, refuses. Results carry the data class test_only or demo and are excluded from analytics. Enable demo or test mode in Settings to use it; it is never offered for confirmatory experiments.</CardBody>
    </Card>
  );
}

function UsageCard({ history }: { history: any[] }) {
  const c = useChartTheme();
  const days = Array.from(new Set(history.map((h) => h.day))).sort();
  const provs = Array.from(new Set(history.map((h) => h.provider)));
  if (!history.length) return null;
  const opt = {
    animation: false, grid: { left: 40, right: 10, top: 24, bottom: 24 }, legend: { top: 0, textStyle: { color: c.text, fontSize: 10 } },
    tooltip: { trigger: "axis" }, xAxis: { type: "category", data: days, ...baseAxis(c) }, yAxis: { type: "value", name: "calls", ...baseAxis(c) },
    series: provs.map((p, i) => ({ name: p, type: "bar", stack: "c", data: days.map((d) => history.find((h) => h.day === d && h.provider === p)?.calls ?? 0), itemStyle: { color: [c.accent, c.blue, c.warn][i % 3] } })),
  };
  return <Card><CardHeader><CardTitle>LLM calls per day</CardTitle></CardHeader><CardBody><Chart option={opt} height={160} /></CardBody></Card>;
}
