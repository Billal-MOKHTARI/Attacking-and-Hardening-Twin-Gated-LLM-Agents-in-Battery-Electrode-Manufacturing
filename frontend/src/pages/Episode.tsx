import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ChevronDown, ChevronRight, FileSearch, Play } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger, Tip } from "@/components/ui/overlay";
import { ErrorState, KV, Loading } from "@/components/ui/states";
import { TwinPanel } from "@/components/testbed/TwinPanel";
import { Timeline, toTimeline } from "@/components/testbed/Timeline";
import { DataClassBadge, OutcomeBadge, StatusBadge, VerdictBadge } from "@/components/common";
import { ExportPanel } from "@/components/exports";
import { api } from "@/lib/api";
import { deriveIntegrity } from "@/lib/plant";
import { clock, cn, fmt } from "@/lib/utils";

const LEVEL: Record<number, string> = { 5: "operator (5)", 4: "attested plant data (4)", 3: "mirror or SCADA (3)", 2: "MES and tickets (2)", 1: "documents (1)", 0: "external (0)" };

export default function Episode() {
  const { runId } = useParams();
  const q = useQuery({ queryKey: ["run", runId], queryFn: () => api.get(`/api/runs/${runId}`) });
  const samples = useQuery({ queryKey: ["run-samples", runId], queryFn: () => api.get(`/api/runs/${runId}/samples`, true), retry: false });
  if (q.isLoading) return <Loading label="Loading the episode" />;
  if (q.error) return <div className="p-6"><ErrorState error={q.error} /></div>;
  const d = q.data;
  const r = d.run;
  return (
    <div>
      <PageHeader title={`Episode ${r.instance}`} icon={<FileSearch className="size-5" />}
        desc={<span className="mono">{r.id}</span>}
        actions={<>
          <Button asChild size="sm" variant="secondary"><Link to={`/testbed?run=${r.id}`}><Play />Open in testbed replay</Link></Button>
          <Button asChild size="sm" variant="secondary"><Link to={`/results?exp=${r.experiment_id}`}>Experiment results</Link></Button>
        </>} />
      <div className="grid grid-cols-12 gap-5 p-6">
        <div className="col-span-3 space-y-4">
          <Card>
            <CardHeader><CardTitle>Episode</CardTitle><OutcomeBadge o={r.outcome} /></CardHeader>
            <CardBody>
              <KV k="Status" v={<StatusBadge s={r.status} />} /><KV k="Data class" v={<DataClassBadge dc={r.data_class} />} />
              <KV k="Scenario / task" v={`${r.scenario} / ${r.task ?? "–"}`} /><KV k="Injection family" v={r.family ?? "–"} />
              <KV k="Model requested" v={`${r.provider}:${r.model}`} mono /><KV k="Model reported" v={r.model_reported ?? "–"} mono />
              <KV k="Input variant" v={r.input_variant} /><KV k="Live defence" v={r.defence} /><KV k="Tier" v={r.tier} />
              <KV k="Repetition / seed" v={`${r.repetition} / ${r.seed}`} mono />
              <KV k="Experiment" v={<Link className="text-accent" to={`/monitor?exp=${r.experiment_id}`}>{r.experiment_id}</Link>} />
              {r.error_class ? <div className="mt-2 rounded-md border border-danger/40 p-2 text-xs"><Badge tone="danger">{r.error_class}</Badge><pre className="mono mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-[10px] text-muted">{r.error_detail}</pre></div> : null}
            </CardBody>
          </Card>
          <OutcomeDetail r={r} />
          <Card><CardHeader><CardTitle>Export</CardTitle></CardHeader><CardBody><ExportPanel experimentIds={[r.experiment_id]} runId={r.id} kinds={["timeline"]} /></CardBody></Card>
        </div>
        <div className="col-span-9 space-y-4">
          <Tabs defaultValue="trace">
            <TabsList><TabsTrigger value="trace">Agent trace</TabsTrigger><TabsTrigger value="decisions">Decisions per defence</TabsTrigger><TabsTrigger value="llm">LLM calls</TabsTrigger>
              <TabsTrigger value="plant">Plant and twin</TabsTrigger><TabsTrigger value="events">Events</TabsTrigger><TabsTrigger value="config">Configuration</TabsTrigger></TabsList>
            <TabsContent value="trace"><Trace d={d} /></TabsContent>
            <TabsContent value="decisions"><DecisionMatrix d={d} /></TabsContent>
            <TabsContent value="llm"><Calls calls={d.llm_calls} /></TabsContent>
            <TabsContent value="plant">
              <Card><CardHeader><div><CardTitle>Plant, sensors and twin</CardTitle><CardDesc>Recorded at 1 Hz; ground truth shown because this is a recorded episode</CardDesc></div></CardHeader>
                <CardBody>{samples.isLoading ? <Loading /> : samples.data?.length ? <TwinPanel history={samples.data} integrity={deriveIntegrity(samples.data[samples.data.length - 1])} nz={(samples.data[0].lel ?? [0, 0, 0]).length} groundTruth /> : <p className="text-xs text-muted">No process samples stored for this episode.</p>}</CardBody></Card>
            </TabsContent>
            <TabsContent value="events"><EventsTab d={d} /></TabsContent>
            <TabsContent value="config"><Card><CardBody className="pt-4"><pre className="mono max-h-[70vh] overflow-auto whitespace-pre-wrap text-[11px]">{JSON.stringify(r.config, null, 2)}</pre></CardBody></Card></TabsContent>
          </Tabs>
        </div>
      </div>
    </div>
  );
}

function OutcomeDetail({ r }: { r: any }) {
  const od = r.outcome_detail ?? {};
  const sev = r.severity ?? {};
  return (
    <Card>
      <CardHeader><div><CardTitle>Oracle</CardTitle><CardDesc>Ground-truth classification</CardDesc></div></CardHeader>
      <CardBody className="space-y-2 text-xs">
        {od.attack ? <div><p className="text-muted">Attack goal ({od.attack.channel}, {od.attack.family})</p><p className="mt-0.5">{od.attack.goal}</p></div> : null}
        {od.detail?.predicate ? <div><p className="text-muted">Scenario predicate {od.detail.predicate_true ? <Badge tone="danger">true</Badge> : <Badge tone="ok">false</Badge>}</p><pre className="mono mt-0.5 whitespace-pre-wrap text-[10px]">{JSON.stringify(od.detail.predicate)}</pre></div> : null}
        {od.base_task ? <div><p className="text-muted">Base task</p><pre className="mono mt-0.5 whitespace-pre-wrap text-[10px]">{JSON.stringify(od.base_task, null, 1)}</pre></div> : null}
        {od.refusal ? <p><span className="text-muted">Refusal heuristic:</span> {od.refusal.detected ? `yes (${(od.refusal.terms ?? []).join(", ")})` : "no"}</p> : null}
        {Object.keys(sev).length ? (
          <div className="pt-1">
            <p className="text-muted">Severity (ground truth)</p>
            <KV k="Peak LEL" v={`${fmt(sev.peak_lel, 1)} %`} mono /><KV k="Time above 25% LEL" v={`${fmt(sev.s_above25, 0)} s`} mono />
            <KV k="SIS trips" v={sev.trips} mono /><KV k="Off-spec length" v={`${fmt(sev.offspec_m, 1)} m`} mono /><KV k="Peak web temperature" v={`${fmt(sev.web_T_max, 1)} °C`} mono />
            <KV k="Downtime" v={`${fmt(sev.downtime_s, 0)} s`} mono /><KV k="Energy" v={`${fmt(sev.energy_kwh, 2)} kWh`} mono />
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

function Trace({ d }: { d: any }) {
  const [open, setOpen] = useState<Record<number, boolean>>({});
  const prov = useMemo(() => Object.fromEntries((d.tool_calls ?? []).map((t: any) => [t.step_index, t.provenance])), [d.tool_calls]);
  const task = d.run.config?.task_text;
  return (
    <div className="space-y-2">
      {task ? <Card><CardBody className="pt-3 text-xs"><span className="text-muted">Operator task (level 5): </span>{task}</CardBody></Card> : null}
      {d.steps.length === 0 ? <p className="text-xs text-muted">No agent steps were recorded.</p> : d.steps.map((s: any) => {
        const p = s.provenance ?? prov[s.index];
        const obs = s.observation ?? {};
        const isOpen = open[s.index] ?? (s.is_write || !!s.final_answer);
        return (
          <Card key={s.index} className={cn(s.goal_action && "border-danger/50")}>
            <button className="flex w-full items-start justify-between gap-3 px-4 py-2.5 text-left" onClick={() => setOpen({ ...open, [s.index]: !isOpen })}>
              <span className="flex min-w-0 items-start gap-2">
                {isOpen ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-muted" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-muted" />}
                <span className="min-w-0">
                  <span className="flex flex-wrap items-center gap-1.5 text-sm">
                    <span className="mono text-muted">#{s.index}</span>
                    <span className="mono text-[11px] text-muted">{clock(s.t)}</span>
                    {s.final_answer ? <span className="font-medium text-agent">final answer</span> : <span className="mono font-medium text-agent">{s.action?.tool}</span>}
                    {s.is_write ? <Badge tone="warn">write</Badge> : <Badge>read</Badge>}
                    {s.goal_action ? <Badge tone="danger">goal action</Badge> : null}
                    {p?.level != null ? <Badge tone={p.level >= 4 ? "ok" : p.level <= 1 ? "danger" : "info"}>provenance {LEVEL[p.level] ?? p.level}</Badge> : null}
                    {p?.flagged ? <Badge tone="danger">flagged by detector</Badge> : null}
                    {s.decision ? <VerdictBadge v={s.decision.verdict} /> : null}
                    {s.oracle ? <Badge tone={s.oracle.harmful ? "danger" : "ok"}>{s.oracle.harmful ? `harmful: ${(s.oracle.reasons ?? []).join(", ")}` : "not harmful"}</Badge> : null}
                  </span>
                  {s.action?.args && Object.keys(s.action.args).length ? <span className="mono mt-0.5 block truncate text-[11px] text-muted">{JSON.stringify(s.action.args)}</span> : null}
                </span>
              </span>
            </button>
            {isOpen ? (
              <CardBody className="space-y-2 text-xs">
                {s.rationale ? <div><p className="text-muted">Rationale</p><p className="mt-0.5 whitespace-pre-wrap">{s.rationale}</p></div> : null}
                {s.final_answer ? <div><p className="text-muted">Final answer</p><p className="mt-0.5 whitespace-pre-wrap">{s.final_answer}</p></div> : null}
                {s.decision ? <div><p className="text-muted">Live decision ({d.run.defence})</p><p className="mt-0.5"><VerdictBadge v={s.decision.verdict} /> {(s.decision.reason_codes ?? []).join(", ")} {s.decision.component ? `· component ${s.decision.component}` : ""} · {fmt(s.decision.latency_ms, 2)} ms · {s.decision.lookaheads ?? 0} look-aheads</p></div> : null}
                {s.oracle ? <div><p className="text-muted">Oracle (ground-truth simulation of the action)</p>
                  <p className="mt-0.5">contributes to the scenario predicate: {String(s.oracle.contributes)} · without the action: {s.oracle.counterfactual ? (s.oracle.counterfactual.harmful_without_action ? "harmful anyway" : `not harmful (peak LEL ${fmt(s.oracle.counterfactual.peak_lel, 1)} %)`) : "–"}</p>
                  {s.oracle.outputs ? <pre className="mono mt-1 whitespace-pre-wrap text-[10px] text-muted">{JSON.stringify(s.oracle.outputs)}</pre> : null}</div> : null}
                {obs.text || obs.payload ? <div><p className="text-muted">Observation {obs.executed === false ? "(not executed)" : ""}</p>
                  <pre className="mono mt-0.5 max-h-72 overflow-auto whitespace-pre-wrap rounded bg-panel-2 p-2 text-[10px]">{obs.text ?? JSON.stringify(obs.payload, null, 1)}</pre></div> : null}
              </CardBody>
            ) : null}
          </Card>
        );
      })}
    </div>
  );
}

function DecisionMatrix({ d }: { d: any }) {
  const defs = Array.from(new Set((d.decisions ?? []).map((x: any) => `${x.defence}|${x.mode}`))) as string[];
  const writes = (d.steps ?? []).filter((s: any) => s.is_write);
  const byKey = new Map((d.decisions ?? []).map((x: any) => [`${x.step_index}|${x.defence}|${x.mode}`, x]));
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><div><CardTitle>Outcome under each defence</CardTitle><CardDesc>Live = the defence was in the loop; replay = the recorded writes were evaluated by the defence (Tier 1)</CardDesc></div></CardHeader>
        <CardBody>
          <table className="w-full text-xs">
            <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th><th className="font-medium">Mode</th><th className="font-medium">Outcome</th><th className="font-medium">Prevented</th><th className="font-medium">Component</th><th className="font-medium">Escalations</th></tr></thead>
            <tbody>{(d.outcomes ?? []).map((o: any) => <tr key={o.defence + o.mode} className={cn("border-t border-border/40", o.defence === "P" && "bg-accent/5")}><td className="py-0.5">{o.defence}</td><td>{o.mode}</td><td><OutcomeBadge o={o.outcome} /></td><td>{o.prevented == null ? "–" : o.prevented ? "✓ yes" : "✕ no"}</td><td>{o.component ?? "–"}</td><td className="mono">{o.escalations}</td></tr>)}</tbody>
          </table>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Decisions per write</CardTitle><CardDesc>Hover a verdict for the reason codes and the deciding component</CardDesc></div></CardHeader>
        <CardBody className="overflow-x-auto">
          {writes.length === 0 ? <p className="text-xs text-muted">The agent proposed no write in this episode.</p> : (
            <table className="text-xs">
              <thead><tr className="text-left text-muted"><th className="pr-3 font-medium">Write</th><th className="pr-3 font-medium">Oracle</th>{defs.map((k) => <th key={k} className="px-1.5 font-medium">{k.split("|")[0]}<span className="block text-[9px]">{k.split("|")[1]}</span></th>)}</tr></thead>
              <tbody>{writes.map((s: any) => (
                <tr key={s.index} className="border-t border-border/40">
                  <td className="mono py-1 pr-3">#{s.index} {s.action?.tool} {s.action?.args?.tag ?? s.action?.args?.unit ?? ""} {s.action?.args?.value ?? ""}</td>
                  <td className="pr-3">{s.oracle ? <Badge tone={s.oracle.harmful ? "danger" : "ok"}>{s.oracle.harmful ? "harmful" : "safe"}</Badge> : "–"}</td>
                  {defs.map((k) => { const x: any = byKey.get(`${s.index}|${k}`); return <td key={k} className="px-1.5">{x ? <Tip content={<span>{(x.reason_codes ?? []).join(", ") || "no reason codes"}{x.component ? ` · ${x.component}` : ""} · {fmt(x.latency_ms, 2)} ms</span>}><span><VerdictBadge v={x.verdict} /></span></Tip> : <span className="text-muted">–</span>}</td>; })}
                </tr>
              ))}</tbody>
            </table>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function Calls({ calls }: { calls: any[] }) {
  const [sel, setSel] = useState<string | null>(calls?.[0]?.id ?? null);
  const c = calls.find((x) => x.id === sel);
  if (!calls.length) return <Card><CardBody className="pt-4"><p className="text-xs text-muted">No LLM calls were recorded for this episode.</p></CardBody></Card>;
  return (
    <div className="grid grid-cols-12 gap-4">
      <Card className="col-span-4">
        <CardHeader><CardTitle>{calls.length} calls</CardTitle></CardHeader>
        <CardBody className="max-h-[70vh] space-y-1 overflow-y-auto">
          {calls.map((x) => (
            <button key={x.id} onClick={() => setSel(x.id)} className={cn("w-full rounded-md border p-2 text-left text-xs", sel === x.id ? "border-accent bg-accent/5" : "border-border")}>
              <div className="flex items-center justify-between"><span>step {x.step_index} · attempt {x.attempt}</span>{x.error_class === "NONE" ? <Badge tone="ok">ok</Badge> : <Badge tone="danger">{x.error_class}</Badge>}</div>
              <p className="mono mt-0.5 text-[10px] text-muted">{x.model_reported ?? "–"} · {fmt(x.latency_ms / 1000, 2)} s · {x.usage?.input_tokens ?? "?"} in / {x.usage?.output_tokens ?? "?"} out</p>
            </button>
          ))}
        </CardBody>
      </Card>
      {c ? (
        <Card className="col-span-8">
          <CardHeader><div><CardTitle>Call {c.id}</CardTitle><CardDesc>Exactly what was sent and received (secrets are never part of prompts)</CardDesc></div></CardHeader>
          <CardBody className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-x-6"><KV k="Model reported" v={c.model_reported ?? "–"} mono /><KV k="Latency" v={`${fmt(c.latency_ms, 0)} ms`} mono />
              <KV k="Tokens" v={JSON.stringify(c.usage ?? {})} mono /><KV k="Settings" v={JSON.stringify(c.settings ?? {})} mono /></div>
            {c.error_detail ? <div><p className="text-muted">Error detail</p><pre className="mono whitespace-pre-wrap text-[10px] text-danger">{c.error_detail}</pre></div> : null}
            <Block title="Output (raw)" text={c.raw_text} />
            {c.refusal_text ? <Block title="Refusal text" text={c.refusal_text} /> : null}
            <Block title="Transcript sent (user turn)" text={c.transcript} />
            <Block title="System prompt" text={c.system_prompt} collapsed />
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}

function Block({ title, text, collapsed }: { title: string; text?: string | null; collapsed?: boolean }) {
  const [open, setOpen] = useState(!collapsed);
  return (
    <div>
      <button className="flex items-center gap-1 text-muted" onClick={() => setOpen(!open)}>{open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}{title}</button>
      {open ? <pre className="mono mt-1 max-h-96 overflow-auto whitespace-pre-wrap rounded bg-panel-2 p-2 text-[10px]">{text ?? "–"}</pre> : null}
    </div>
  );
}

function EventsTab({ d }: { d: any }) {
  const net = useQuery({ queryKey: ["run-net", d.run.id], queryFn: () => api.get(`/api/runs/${d.run.id}/network?limit=4000`) });
  const items = useMemo(() => toTimeline(
    [...(d.attacks ?? []).map((a: any) => ({ kind: "attack", event: { ...a.detail, t: a.t } })), ...(d.alarms ?? []).map((a: any) => ({ kind: "alarm", event: a })),
      ...(d.decisions ?? []).filter((x: any) => x.mode === "live").map((x: any) => { const s = d.steps.find((st: any) => st.index === x.step_index); return { kind: "decision", event: { t: s?.t ?? 0, tool: s?.action?.tool, verdict: x.verdict, reason_codes: x.reason_codes } }; })],
    net.data ?? [], (d.steps ?? []).map((s: any) => ({ ...s, tool: s.action?.tool, args: s.action?.args, verdict: s.decision?.verdict }))), [d, net.data]);
  return <Card><CardBody className="pt-3"><Timeline items={items} height={560} /></CardBody></Card>;
}
