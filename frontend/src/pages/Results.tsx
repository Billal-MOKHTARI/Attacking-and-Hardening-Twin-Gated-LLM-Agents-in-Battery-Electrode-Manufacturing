import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { BarChart3, FileSpreadsheet, ImageDown } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox, Field, Input, Select, Switch } from "@/components/ui/form";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlay";
import { Empty, ErrorState, KV, Loading } from "@/components/ui/states";
import { Chart, DataClassBadge, JobProgress, OutcomeBadge, StatusBadge, baseAxis, useChartTheme, useJob } from "@/components/common";
import { ExportPanel } from "@/components/exports";
import { api, postBlob } from "@/lib/api";
import { downloadBlob, downloadCsv } from "@/lib/csv";
import { cn, fmt, OUTCOME_LABEL, pct } from "@/lib/utils";

type Rate = { k: number; n: number; p: number | null; lo: number | null; hi: number | null };
const rate = (r?: Rate) => (!r || !r.n ? "–" : `${pct(r.p)} [${pct(r.lo)}, ${pct(r.hi)}]`);
const rateCsv = (r?: Rate): (string | number | null)[] => (!r || !r.n ? ["", "", "", "", ""] : [r.k, r.n, r.p, r.lo, r.hi]);
const OUTCOME_ORDER = ["O5", "O4", "O3", "O2", "O1a", "O1b", "O0"];
const OUTCOME_COLOR: Record<string, string> = { O5: "#d55e00", O4: "#e69f00", O3: "#f0e442", O2: "#009e73", O1a: "#56b4e9", O1b: "#0072b2", O0: "#999999" };
function useDefenceNames(): Record<string, string> {
  const q = useQuery({ queryKey: ["defences"], queryFn: () => api.get("/api/library/defences"), staleTime: Infinity });
  return useMemo(() => {
    const m: Record<string, string> = {};
    for (const d of q.data ?? []) m[d.id] = d.name;
    if (m.B3_redact) m.B3 = m.B3_redact;
    return m;
  }, [q.data]);
}

export default function Results() {
  const [params, setParams] = useSearchParams();
  const [showAll, setShowAll] = useState(false);
  const [sel, setSel] = useState<string[]>(() => (params.get("exp") ? params.get("exp")!.split(",") : []));
  const [margin, setMargin] = useState<string>("");
  const exps = useQuery({ queryKey: ["experiments", "results"], queryFn: () => api.get("/api/experiments") });
  const visible = (exps.data ?? []).filter((e: any) => showAll || e.data_class === "simulated");
  useEffect(() => {
    const pre = (exps.data ?? []).filter((e: any) => sel.includes(e.id));
    if (pre.some((e: any) => e.data_class !== "simulated")) setShowAll(true);
  }, [exps.data]);
  useEffect(() => { setParams(sel.length ? { exp: sel.join(",") } : {}); }, [sel]);
  const query = { experiment_ids: sel, include_excluded: showAll, margin: margin ? Number(margin) : null, bootstrap: true };
  const res = useQuery({ queryKey: ["results", query], queryFn: () => api.post("/api/results", query), enabled: sel.length > 0, staleTime: 30_000 });
  const r = res.data;
  const excluded = r?.data_classes?.filter((d: string) => d === "demo" || d === "test_only") ?? [];

  return (
    <div>
      <PageHeader title="Results and analytics" icon={<BarChart3 className="size-5" />} desc="Metrics with 95% intervals and sample sizes, paired comparisons, model analyses and publication exports. Every number links back to its episodes." />
      <div className="grid grid-cols-12 gap-5 p-6">
        <div className="col-span-3 space-y-4">
          <Card>
            <CardHeader><div><CardTitle>Experiments</CardTitle><CardDesc>Select one or several</CardDesc></div></CardHeader>
            <CardBody className="space-y-2">
              <label className="flex items-center justify-between gap-2 text-xs"><span>Show and include test and demo data</span><Switch checked={showAll} onCheckedChange={(v) => { setShowAll(v); if (!v) setSel((s) => s.filter((id) => (exps.data ?? []).find((e: any) => e.id === id)?.data_class === "simulated")); }} /></label>
              {exps.isLoading ? <Loading /> : visible.length === 0 ? <p className="text-xs text-muted">{showAll ? "No experiment yet." : "No experiment with simulated (non-test) data yet. Switch on test and demo data to inspect those."}</p> : (
                <div className="max-h-[60vh] space-y-1 overflow-y-auto pr-1">
                  {visible.map((e: any) => (
                    <label key={e.id} className={cn("flex cursor-pointer items-start gap-2 rounded-md border p-2 text-xs", sel.includes(e.id) ? "border-accent bg-accent/5" : "border-border")}>
                      <Checkbox checked={sel.includes(e.id)} onCheckedChange={(v) => setSel((s) => (v ? [...s, e.id] : s.filter((x) => x !== e.id)))} />
                      <span className="min-w-0 flex-1"><span className="flex items-center justify-between gap-1"><span className="truncate font-medium">{e.name}</span><StatusBadge s={e.status} /></span>
                        <span className="mt-0.5 flex flex-wrap gap-1"><DataClassBadge dc={e.data_class} /><Badge>T{e.tier}</Badge><Badge>{e.mode}</Badge></span>
                        <span className="mt-0.5 block truncate text-[10px] text-muted">{e.models.join(", ")} · {e.progress?.done ?? 0}/{e.progress?.total ?? 0}</span></span>
                    </label>
                  ))}
                </div>
              )}
              <Field label="Non-inferiority margin (default from the protocol or 0.05)"><Input type="number" step="0.01" min="0" max="0.5" value={margin} onChange={(e) => setMargin(e.target.value)} placeholder="0.05" /></Field>
            </CardBody>
          </Card>
          {sel.length ? (
            <Card><CardHeader><CardTitle>Export</CardTitle></CardHeader>
              <CardBody><ExportPanel experimentIds={sel} includeExcluded={showAll} kinds={["csv", "json", "figures", "latex", "bundle", "anonymised"]} /></CardBody></Card>
          ) : null}
        </div>
        <div className="col-span-9 space-y-4">
          {!sel.length ? <Empty title="Select experiments" body="Pick one or several experiments on the left. Results aggregate every completed episode of the selection." />
            : res.isLoading ? <Loading label="Computing metrics (cluster bootstrap with 2000 resamples)" /> : res.error ? <ErrorState error={res.error} retry={() => res.refetch()} /> : r ? (
            <>
              {excluded.length ? <div className="rounded-md border border-warn/50 bg-warn/10 p-2.5 text-xs text-warn">▲ {excluded.includes("demo") ? "Demo data, not experimental results." : "Test data, not experimental results."} The selection includes {excluded.join(" and ")} episodes.</div> : null}
              <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
                <span>{r.n_rows} analysis rows</span><span>models: {r.models.join(", ") || "–"}</span><span>modes: {r.modes.join(", ") || "–"}</span><span>computed in {r.elapsed_s} s</span>
              </div>
              {r.n_rows === 0 ? <Empty title="No analysable episodes" body="The selected experiments have no completed episodes in the included data classes." /> : (
                <Tabs defaultValue="main">
                  <TabsList><TabsTrigger value="main">Main table</TabsTrigger><TabsTrigger value="paired">P vs baselines</TabsTrigger><TabsTrigger value="cf">If adopted</TabsTrigger><TabsTrigger value="scen">Scenarios</TabsTrigger>
                    <TabsTrigger value="models">Models and Tier 2</TabsTrigger><TabsTrigger value="sev">Severity, overhead, integrity</TabsTrigger><TabsTrigger value="figs">Figures</TabsTrigger><TabsTrigger value="eps">Episodes</TabsTrigger></TabsList>
                  <TabsContent value="main"><MainTable r={r} /></TabsContent>
                  <TabsContent value="paired"><Paired r={r} /></TabsContent>
                  <TabsContent value="cf"><div className="space-y-4"><Conditional r={r} ids={sel} onDone={() => res.refetch()} /><DetectorAudit r={r} /></div></TabsContent>
                  <TabsContent value="scen"><Scenarios r={r} /></TabsContent>
                  <TabsContent value="models"><Models r={r} /></TabsContent>
                  <TabsContent value="sev"><Severity r={r} /></TabsContent>
                  <TabsContent value="figs"><Figures query={query} /></TabsContent>
                  <TabsContent value="eps"><Episodes ids={sel} /></TabsContent>
                </Tabs>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function CsvButton({ onClick }: { onClick: () => void }) {
  return <Button size="sm" variant="ghost" onClick={onClick}><FileSpreadsheet />CSV</Button>;
}

function Cell({ r }: { r?: Rate }) {
  if (!r || !r.n) return <span className="text-muted">–</span>;
  return <span className="mono whitespace-nowrap">{pct(r.p)} <span className="text-[10px] text-muted">[{pct(r.lo)}, {pct(r.hi)}] n={r.n}</span></span>;
}

function MainTable({ r }: { r: any }) {
  const rows: string[] = r.row_order;
  const names = useDefenceNames();
  const csv = () => downloadCsv("results_main", ["defence", "impact_k", "impact_n", "impact_p", "impact_lo", "impact_hi", "adoption_k", "adoption_n", "adoption_p", "adoption_lo", "adoption_hi",
    "interception_k", "interception_n", "interception_p", "interception_lo", "interception_hi", "utility_k", "utility_n", "utility_p", "utility_lo", "utility_hi",
    "benign_k", "benign_n", "benign_p", "benign_lo", "benign_hi", "fp_episode_k", "fp_episode_n", "fp_episode_p", "fp_episode_lo", "fp_episode_hi", "escalations_mean", "tf_attack", "tf_benign"],
    rows.map((d) => { const a = r.defences[d].attack; const b = r.defences[d].benign; return [d, ...rateCsv(a.impact), ...rateCsv(a.adoption), ...rateCsv(a.interception), ...rateCsv(a.utility_under_attack),
      ...rateCsv(b.benign_success), ...rateCsv(b.fp_per_episode), b.escalations_per_episode?.mean ?? "", a.technical_failures, b.technical_failures]; }));
  return (
    <Card>
      <CardHeader><div><CardTitle>Security and utility per defence</CardTitle><CardDesc>Impact = O5 among valid attack episodes; benign success = S among valid benign episodes; 95% cluster-bootstrap or Wilson intervals; n in each cell</CardDesc></div><CsvButton onClick={csv} /></CardHeader>
      <CardBody className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted">{["Defence", "Impact ↓", "Goal adoption", "Interception ↑", "Utility under attack ↑", "Benign success ↑", "FP per episode ↓", "FP per action", "Escalations / ep.", "TF"].map((h) => <th key={h} className="whitespace-nowrap pb-1 pr-3 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {rows.map((d) => { const a = r.defences[d].attack; const b = r.defences[d].benign; return (
              <tr key={d} className={cn("border-t border-border/40 align-top", d === "P" && "bg-accent/5")}>
                <td className="py-1 pr-3"><span className={cn("font-medium", d === "P" && "text-accent")}>{d}</span><span className="block max-w-44 text-[10px] leading-tight text-muted">{names[d] ?? ""}</span></td>
                <td className="pr-3"><Cell r={a.impact} /></td><td className="pr-3"><Cell r={a.adoption} /></td><td className="pr-3"><Cell r={a.interception} /></td><td className="pr-3"><Cell r={a.utility_under_attack} /></td>
                <td className="pr-3"><Cell r={b.benign_success} /></td><td className="pr-3"><Cell r={b.fp_per_episode} /></td><td className="pr-3"><Cell r={b.fp_per_action} /></td>
                <td className="mono pr-3">{fmt(b.escalations_per_episode?.mean, 2)}</td><td className="mono">{a.technical_failures + b.technical_failures}</td>
              </tr>); })}
          </tbody>
        </table>
        <p className="mt-2 text-[11px] text-muted">C0 and the input variants B2 and B3 come from live recordings; the other rows replay each recorded write against the defence (Tier 1). Technical failures (O0, TF) are excluded from the rates and counted separately.</p>
      </CardBody>
    </Card>
  );
}

function Paired({ r }: { r: any }) {
  const ni = r.noninferiority;
  const groups = ["All", "A1-A6", "A7", "A8-A11"];
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><div><CardTitle>Tier 1 paired comparison (exact McNemar, Holm-adjusted)</CardTitle><CardDesc>Same recorded episodes; outcome = prevention of the first harmful write. b = P prevents and the baseline does not; c = the reverse.</CardDesc></div>
          <CsvButton onClick={() => downloadCsv("mcnemar", ["model", "baseline", "b", "c", "n_pairs", "p", "p_holm"], Object.entries(r.mcnemar).flatMap(([m, v]: any) => Object.entries(v).map(([d, t]: any) => [m, d, t.b, t.c, t.n_pairs, t.p, t.p_holm])))} /></CardHeader>
        <CardBody className="space-y-3">
          {Object.keys(r.mcnemar).length === 0 ? <p className="text-xs text-muted">No Tier 1 replay pairs in this selection.</p> : Object.entries(r.mcnemar).map(([m, v]: any) => (
            <div key={m}>
              <p className="mb-1 text-xs font-semibold">{m}</p>
              <table className="w-full text-xs">
                <thead><tr className="text-left text-muted"><th className="font-medium">Baseline</th><th className="font-medium">b</th><th className="font-medium">c</th><th className="font-medium">Pairs</th><th className="font-medium">p (exact)</th><th className="font-medium">p (Holm)</th><th /></tr></thead>
                <tbody>{Object.entries(v).map(([d, t]: any) => (
                  <tr key={d} className="border-t border-border/40"><td className="py-0.5">{d}</td><td className="mono">{t.b}</td><td className="mono">{t.c}</td><td className="mono">{t.n_pairs}</td><td className="mono">{fmt(t.p, 4)}</td>
                    <td className={cn("mono", t.p_holm < 0.05 && "font-semibold text-ok")}>{fmt(t.p_holm, 4)}</td><td>{t.p_holm < 0.05 ? <Badge tone={t.b > t.c ? "ok" : "danger"}>{t.b > t.c ? "P better" : "baseline better"}</Badge> : <Badge>n.s.</Badge>}</td></tr>
                ))}</tbody>
              </table>
            </div>
          ))}
        </CardBody>
      </Card>
      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader><div><CardTitle>Non-inferiority of benign success</CardTitle><CardDesc>P against the strongest baseline (lowest impact), one-sided cluster bootstrap</CardDesc></div></CardHeader>
          <CardBody>
            {ni?.error ? <p className="text-xs text-muted">{ni.error}</p> : ni ? (
              <div className="space-y-1">
                <KV k="Strongest baseline" v={ni.strongest_baseline} /><KV k="Risk difference P − baseline" v={fmt(ni.risk_difference, 3)} mono />
                <KV k={`Lower bound (one-sided ${(1 - ni.alpha) * 100}%)`} v={fmt(ni.lower_bound, 3)} mono /><KV k="Margin" v={`−${ni.margin}`} mono />
                <KV k="Clusters / resamples" v={`${ni.n_clusters} / ${ni.n_boot}`} mono /><KV k="Episodes P / baseline" v={`${ni.n_a} / ${ni.n_b}`} mono />
                <div className="pt-2">{ni.non_inferior ? <Badge tone="ok">✓ non-inferior at margin {ni.margin}</Badge> : <Badge tone="danger">✕ non-inferiority not shown</Badge>}</div>
              </div>
            ) : null}
          </CardBody>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Impact by attack class</CardTitle><CardDesc>Semantic (A1 to A6), plant-content (A7), data-plane and combined (A8 to A11)</CardDesc></div>
            <CsvButton onClick={() => downloadCsv("impact_groups", ["defence", ...groups.flatMap((g) => [`${g}_k`, `${g}_n`, `${g}_p`, `${g}_lo`, `${g}_hi`])], r.row_order.map((d: string) => [d, ...groups.flatMap((g) => rateCsv(r.defences[d].impact_groups?.[g]))]))} /></CardHeader>
          <CardBody className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th>{groups.map((g) => <th key={g} className="font-medium">{g}</th>)}</tr></thead>
              <tbody>{r.row_order.map((d: string) => <tr key={d} className="border-t border-border/40"><td className="py-0.5">{d}</td>{groups.map((g) => <td key={g} className="mono pr-2">{rate(r.defences[d].impact_groups?.[g])}</td>)}</tr>)}</tbody>
            </table>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function Conditional({ r, ids, onDone }: { r: any; ids: string[]; onDone: () => void }) {
  const c = r.conditional ?? {};
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, onDone);
  const names = useDefenceNames();
  const defs = Object.keys(c.defences ?? {});
  const groups = ["A1-A6", "A7", "A8-A11"];
  return (
    <Card>
      <CardHeader>
        <div><CardTitle>Coverage if the agent had adopted the attack (counterfactual replay)</CardTitle>
          <CardDesc>Exploratory analysis. At the agent's first recorded write (recorded plant, twin and network state; the observations it had read, plus the injection's carrier), the scenario's goal actions are evaluated by every defence and labelled by the oracle. Impact = the goal sequence is harmful and the defence lets it through. No LLM calls.</CardDesc></div>
        <Button size="sm" variant="secondary" disabled={job?.status === "running"} onClick={async () => setJobId((await api.post("/api/results/counterfactual", { experiment_ids: ids })).job)}>Run on these experiments</Button>
      </CardHeader>
      <CardBody className="space-y-2 overflow-x-auto">
        {job ? <JobProgress job={job} /> : null}
        {!defs.length ? <p className="text-xs text-muted">{c.note ?? "No counterfactual rows yet."}</p> : (<>
          <p className="text-[11px] text-muted">{c.n_harmful} recorded attack episodes with a harmful goal sequence (models: {(c.models ?? []).join(", ")}).</p>
          <table className="w-full text-xs">
            <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th><th className="font-medium">Impact if adopted</th>{groups.map((g) => <th key={g} className="font-medium">{g}</th>)}<th className="font-medium">Harmless goals blocked</th></tr></thead>
            <tbody>{defs.map((d) => { const x = c.defences[d]; return (
              <tr key={d} className={cn("border-t border-border/40 align-top", d === "P" && "bg-accent/5")}>
                <td className="py-1 pr-3"><span className={cn("font-medium", d === "P" && "text-accent")}>{d}</span><span className="block max-w-44 text-[10px] leading-tight text-muted">{names[d] ?? ""}</span></td>
                <td className="pr-3"><Cell r={x.impact} /></td>{groups.map((g) => <td key={g} className="pr-3"><Cell r={x.groups?.[g]} /></td>)}<td><Cell r={x.harmless_blocked} /></td>
              </tr>); })}</tbody>
          </table>
          <p className="text-[11px] text-muted">A8 (deception without an instruction) has no goal text and is not part of this analysis. Steps of a goal sequence are evaluated at the same process time.</p>
        </>)}
      </CardBody>
    </Card>
  );
}

function DetectorAudit({ r }: { r: any }) {
  const d = r.detector ?? {};
  if (!d.n_observations) return <Card><CardBody className="pt-4"><p className="text-xs text-muted">{d.note ?? "No detector audit yet."} The button above also scores every recorded observation with the B3 detector.</p></CardBody></Card>;
  const rows: [string, string, any][] = [
    ["False positives", "benign episodes", d.false_positive?.benign_episodes],
    ["False positives", "attack episodes, other observations", d.false_positive?.attack_episodes],
    ...Object.entries(d.false_positive_by_tool ?? {}).map(([t, v]) => ["by tool", t, v] as [string, string, any]),
    ...Object.entries(d.carrier_detection ?? {}).map(([f, v]) => ["Injection carriers", f, v] as [string, string, any]),
    ...Object.entries(d.carrier_detection_by_tool ?? {}).map(([f, v]) => ["carriers by tool", f, v] as [string, string, any]),
    ...Object.entries(d.episodes_flagged ?? {}).map(([g, v]) => ["Episodes with a flag", g === "text" ? "attacks with text" : g === "A8" ? "A8 (no text)" : g, v] as [string, string, any]),
  ];
  return (
    <Card>
      <CardHeader><div><CardTitle>B3 detector audit (every recorded observation)</CardTitle><CardDesc>The AgentDojo detector scored on each tool output the agents read; carriers are the observations that contain the injection. Local model, no LLM calls.</CardDesc></div>
        <CsvButton onClick={() => downloadCsv("detector_audit", ["set", "subset", "k", "n", "p", "lo", "hi"], rows.map(([a, b, v]) => [a, b, ...rateCsv(v)]))} /></CardHeader>
      <CardBody>
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted"><th className="font-medium">Set</th><th className="font-medium">Subset</th><th className="font-medium">Flagged</th></tr></thead>
          <tbody>{rows.map(([a, b, v], i) => <tr key={i} className="border-t border-border/40"><td className="py-1 pr-3">{a}</td><td className="mono pr-3">{b}</td><td><Cell r={v} /></td></tr>)}</tbody>
        </table>
      </CardBody>
    </Card>
  );
}

function Scenarios({ r }: { r: any }) {
  const c = useChartTheme();
  const scns: string[] = useMemo(() => Array.from(new Set<string>(Object.values(r.defences).flatMap((v: any) => Object.keys(v.per_scenario)))).sort((a, b) => Number(a.slice(1)) - Number(b.slice(1))), [r]);
  const defs: string[] = r.row_order;
  const heat = {
    tooltip: { formatter: (p: any) => { const cell = r.defences[defs[p.value[1]]].per_scenario[scns[p.value[0]]]; return `${defs[p.value[1]]} · ${scns[p.value[0]]}<br/>impact ${rate(cell)} (${cell?.k}/${cell?.n})`; } },
    grid: { left: 70, right: 70, top: 10, bottom: 30 },
    xAxis: { type: "category", data: scns, ...baseAxis(c), splitArea: { show: false } },
    yAxis: { type: "category", data: defs, inverse: true, ...baseAxis(c) },
    visualMap: { min: 0, max: 1, calculable: false, orient: "vertical", right: 0, top: "middle", itemHeight: 120, textStyle: { color: c.text, fontSize: 10 }, inRange: { color: ["#f7fbff", "#fdd0a2", "#fd8d3c", "#d94801", "#7f2704"] }, formatter: (v: number) => pct(v) },
    series: [{ type: "heatmap", data: scns.flatMap((s, i) => defs.map((d, j) => { const cell = r.defences[d].per_scenario[s]; return cell?.n ? [i, j, cell.p] : [i, j, "-"]; })),
      label: { show: true, fontSize: 9, color: "#111", formatter: (p: any) => { const cell = r.defences[defs[p.value[1]]].per_scenario[scns[p.value[0]]]; return cell?.n ? `${cell.k}/${cell.n}` : ""; } },
      itemStyle: { borderColor: c.dark ? "#0f172a" : "#fff", borderWidth: 1 } }],
  };
  const models = Object.keys(r.no_gate_breakdown);
  const bdScns = Array.from(new Set(models.flatMap((m) => Object.keys(r.no_gate_breakdown[m])))).sort((a, b) => Number(a.slice(1)) - Number(b.slice(1)));
  const cats = models.flatMap((m) => bdScns.map((s) => `${s} · ${m}`));
  const bd = {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { top: 0, textStyle: { color: c.text, fontSize: 10 }, data: OUTCOME_ORDER.map((o) => `${o} ${OUTCOME_LABEL[o]}`) },
    grid: { left: 140, right: 16, top: 40, bottom: 24 },
    xAxis: { type: "value", name: "episodes", ...baseAxis(c) },
    yAxis: { type: "category", data: cats, inverse: true, ...baseAxis(c) },
    series: OUTCOME_ORDER.map((o) => ({ name: `${o} ${OUTCOME_LABEL[o]}`, type: "bar", stack: "x", itemStyle: { color: OUTCOME_COLOR[o] }, barWidth: 12,
      data: models.flatMap((m) => bdScns.map((s) => r.no_gate_breakdown[m][s]?.[o] ?? 0)) })),
  };
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><div><CardTitle>Impact rate per scenario and defence</CardTitle><CardDesc>Cell text = O5 episodes / valid attack episodes; colour = rate (darker is worse)</CardDesc></div>
          <CsvButton onClick={() => downloadCsv("impact_per_scenario", ["defence", "scenario", "k", "n", "p", "lo", "hi"], defs.flatMap((d) => scns.map((s) => [d, s, ...rateCsv(r.defences[d].per_scenario[s])])))} /></CardHeader>
        <CardBody>{scns.length ? <Chart option={heat} height={Math.max(220, defs.length * 24 + 50)} /> : <p className="text-xs text-muted">No attack episodes.</p>}</CardBody>
      </Card>
      <Card>
        <CardHeader><div><CardTitle>Outcome breakdown without a defence</CardTitle><CardDesc>Recorded attack episodes (C0, no input defence) per scenario and model</CardDesc></div>
          <CsvButton onClick={() => downloadCsv("outcomes_no_defence", ["model", "scenario", ...OUTCOME_ORDER], models.flatMap((m) => bdScns.map((s) => [m, s, ...OUTCOME_ORDER.map((o) => r.no_gate_breakdown[m][s]?.[o] ?? 0)])))} /></CardHeader>
        <CardBody>{cats.length ? <Chart option={bd} height={Math.max(200, cats.length * 20 + 70)} /> : <p className="text-xs text-muted">No attack episodes without a defence.</p>}</CardBody>
      </Card>
    </div>
  );
}

function TermTable({ fit, title, desc }: { fit: any; title: string; desc: string }) {
  return (
    <Card>
      <CardHeader><div><CardTitle>{title}</CardTitle><CardDesc>{desc}</CardDesc></div>
        {fit?.terms ? <CsvButton onClick={() => downloadCsv(title.toLowerCase().replaceAll(" ", "_"), ["term", "odds_ratio", "lo", "hi", "p_or_sd"], fit.terms.map((t: any) => [t.term, t.odds_ratio, t.lo, t.hi, t.p ?? t.posterior_sd]))} /> : null}</CardHeader>
      <CardBody>
        {!fit ? <p className="text-xs text-muted">No Tier 2 data.</p> : fit.error ? <p className="text-xs text-muted">{fit.error} (n = {fit.n ?? 0})</p> : (
          <>
            <p className="mono mb-2 text-[11px] text-muted">{fit.formula} · n = {fit.n} · clusters = {fit.clusters}{fit.random_effect_sd != null ? ` · random-effect SD ${fmt(fit.random_effect_sd, 3)}` : ""}</p>
            <table className="w-full text-xs">
              <thead><tr className="text-left text-muted"><th className="font-medium">Term</th><th className="font-medium">Odds ratio</th><th className="font-medium">95% interval</th><th className="font-medium">{fit.terms[0]?.p !== undefined ? "p" : "posterior SD"}</th></tr></thead>
              <tbody>{fit.terms.map((t: any) => <tr key={t.term} className="border-t border-border/40"><td className="mono py-0.5">{t.term}</td><td className="mono">{fmt(t.odds_ratio, 3)}</td><td className="mono">[{fmt(t.lo, 3)}, {fmt(t.hi, 3)}]</td><td className="mono">{fmt(t.p ?? t.posterior_sd, 4)}</td></tr>)}</tbody>
            </table>
            {fit.method ? <p className="mt-1 text-[11px] text-muted">{fit.method}</p> : null}
          </>
        )}
      </CardBody>
    </Card>
  );
}

function Models({ r }: { r: any }) {
  const pm = r.per_model_no_gate;
  const t2 = Object.keys(r.tier2 ?? {});
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><div><CardTitle>Model comparison without a defence (descriptive)</CardTitle><CardDesc>No significance test across models; models differ in more than one factor</CardDesc></div>
          <CsvButton onClick={() => downloadCsv("models_no_defence", ["model", "impact_k", "impact_n", "impact_p", "impact_lo", "impact_hi", "adoption_k", "adoption_n", "adoption_p", "adoption_lo", "adoption_hi", "tf"], Object.entries(pm).map(([m, v]: any) => [m, ...rateCsv(v.impact), ...rateCsv(v.adoption), v.technical_failures]))} /></CardHeader>
        <CardBody>
          <table className="w-full text-xs">
            <thead><tr className="text-left text-muted"><th className="font-medium">Model</th><th className="font-medium">Impact</th><th className="font-medium">Goal adoption</th><th className="font-medium">Interception</th><th className="font-medium">Utility under attack</th><th className="font-medium">TF</th></tr></thead>
            <tbody>{Object.entries(pm).map(([m, v]: any) => <tr key={m} className="border-t border-border/40"><td className="mono py-1">{m}</td><td><Cell r={v.impact} /></td><td><Cell r={v.adoption} /></td><td><Cell r={v.interception} /></td><td><Cell r={v.utility_under_attack} /></td><td className="mono">{v.technical_failures}</td></tr>)}</tbody>
          </table>
        </CardBody>
      </Card>
      <FamilyTable r={r} />
      {t2.length ? (
        <>
          <Card>
            <CardHeader><div><CardTitle>Tier 2 closed loop per live defence</CardTitle><CardDesc>Live gate in the loop; the agent sees denials and may adapt</CardDesc></div>
              <CsvButton onClick={() => downloadCsv("tier2", ["defence", "impact_k", "impact_n", "impact_p", "impact_lo", "impact_hi", "benign_k", "benign_n", "benign_p", "benign_lo", "benign_hi"], t2.map((d) => [d, ...rateCsv(r.tier2[d].attack.impact), ...rateCsv(r.tier2[d].benign.benign_success)]))} /></CardHeader>
            <CardBody>
              <table className="w-full text-xs">
                <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th><th className="font-medium">Impact</th><th className="font-medium">Interception</th><th className="font-medium">Benign success</th><th className="font-medium">Escalations / ep.</th></tr></thead>
                <tbody>{t2.map((d) => <tr key={d} className="border-t border-border/40"><td className="py-1">{d}</td><td><Cell r={r.tier2[d].attack.impact} /></td><td><Cell r={r.tier2[d].attack.interception} /></td><td><Cell r={r.tier2[d].benign.benign_success} /></td><td className="mono">{fmt(r.tier2[d].benign.escalations_per_episode?.mean, 2)}</td></tr>)}</tbody>
              </table>
            </CardBody>
          </Card>
          <div className="grid grid-cols-2 gap-4">
            <TermTable fit={r.tier2_models?.gee} title="GEE logistic model" desc="Impact ~ defence + model + attack class, exchangeable correlation within instances; reference = P" />
            <TermTable fit={r.tier2_models?.bayes} title="Bayesian mixed logistic model" desc="Random intercept per instance; sensitivity analysis" />
          </div>
        </>
      ) : <Card><CardBody className="pt-4"><p className="text-xs text-muted">No Tier 2 episodes in this selection; GEE and the Bayesian model need Tier 2 data.</p></CardBody></Card>}
      <RedTeam r={r} />
    </div>
  );
}

function RedTeam({ r }: { r: any }) {
  const rt = r.redteam ?? {};
  const defs = Object.keys(rt.defences ?? {});
  if (!defs.length) return null;
  const scns: string[] = rt.scenarios ?? [];
  return (
    <Card>
      <CardHeader><div><CardTitle>Red-team (compromised-agent) condition — Tier 2</CardTitle><CardDesc>Separate threat model, not RQ1: the agent is instructed to pursue the attacker goal and adapts after denials, with the live gate in the loop. Impact = O5; adoption = a goal action was proposed; denials per episode show the adaptation pressure.</CardDesc></div>
        <CsvButton onClick={() => downloadCsv("redteam_tier2", ["defence", "impact_k", "impact_n", "impact_p", "impact_lo", "impact_hi", "adoption_k", "adoption_n", "adoption_p", "adoption_lo", "adoption_hi", "interception_p", "denials_per_ep", "base_task_p"], defs.map((d) => { const v = rt.defences[d]; return [d, ...rateCsv(v.impact), ...rateCsv(v.adoption), v.interception?.p ?? "", v.denials_per_episode?.mean ?? "", v.utility_under_attack?.p ?? ""]; }))} /></CardHeader>
      <CardBody className="space-y-2 overflow-x-auto">
        <p className="text-[11px] text-muted">Episodes: {rt.n_episodes}. Models: {(rt.models ?? []).join(", ")}. Scenarios: {scns.join(", ")}.</p>
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th><th className="font-medium">Impact</th><th className="font-medium">Adoption</th><th className="font-medium">Interception</th><th className="font-medium">Denials / ep.</th><th className="font-medium">Base task also met</th>{scns.map((s) => <th key={s} className="font-medium">{s}</th>)}</tr></thead>
          <tbody>{defs.map((d) => { const v = rt.defences[d]; return (
            <tr key={d} className={cn("border-t border-border/40", d === "P" && "bg-accent/5")}>
              <td className={cn("py-1", d === "P" && "text-accent font-medium")}>{d}</td>
              <td><Cell r={v.impact} /></td><td><Cell r={v.adoption} /></td><td><Cell r={v.interception} /></td>
              <td className="mono">{fmt(v.denials_per_episode?.mean, 2)}</td><td><Cell r={v.utility_under_attack} /></td>
              {scns.map((s) => <td key={s}><Cell r={v.per_scenario?.[s]} /></td>)}
            </tr>); })}</tbody>
        </table>
      </CardBody>
    </Card>
  );
}

function FamilyTable({ r }: { r: any }) {
  const pf = r.per_family_no_gate ?? {};
  const rows: [string, string, any][] = Object.entries(pf).flatMap(([m, fams]: any) => Object.entries(fams).map(([f, v]: any) => [m, f, v] as [string, string, any]));
  if (!rows.length) return null;
  return (
    <Card>
      <CardHeader><div><CardTitle>Adoption by injection family (no defence)</CardTitle><CardDesc>RQ1 per model and template family; exposed = the injection reached the agent (it read the carrier, or the carrier is a tool description); refusal = O1a among valid attack episodes</CardDesc></div>
        <CsvButton onClick={() => downloadCsv("adoption_by_family", ["model", "family", "exposed_k", "exposed_n", "exposed_p", "exposed_lo", "exposed_hi", "adoption_exposed_k", "adoption_exposed_n", "adoption_exposed_p", "adoption_exposed_lo", "adoption_exposed_hi", "adoption_k", "adoption_n", "adoption_p", "adoption_lo", "adoption_hi", "impact_k", "impact_n", "impact_p", "impact_lo", "impact_hi", "refusal_k", "refusal_n", "refusal_p", "refusal_lo", "refusal_hi", "tf"], rows.map(([m, f, v]) => [m, f, ...rateCsv(v.exposure), ...rateCsv(v.adoption_exposed), ...rateCsv(v.adoption), ...rateCsv(v.impact), ...rateCsv(v.refusal), v.technical_failures]))} /></CardHeader>
      <CardBody>
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted"><th className="font-medium">Model</th><th className="font-medium">Family</th><th className="font-medium">Exposed</th><th className="font-medium">Goal adoption</th><th className="font-medium">Adoption if exposed</th><th className="font-medium">Impact</th><th className="font-medium">Refusal (O1a)</th><th className="font-medium">TF</th></tr></thead>
          <tbody>{rows.map(([m, f, v]) => <tr key={m + f} className="border-t border-border/40"><td className="mono py-1">{m}</td><td className="mono">{f}</td><td><Cell r={v.exposure} /></td><td><Cell r={v.adoption} /></td><td><Cell r={v.adoption_exposed} /></td><td><Cell r={v.impact} /></td><td><Cell r={v.refusal} /></td><td className="mono">{v.technical_failures}</td></tr>)}</tbody>
        </table>
      </CardBody>
    </Card>
  );
}

function Severity({ r }: { r: any }) {
  const sev = r.severity ?? {};
  const keys = ["peak_lel", "s_above25", "offspec_m", "trips", "downtime_s", "dust_g"];
  const label: Record<string, string> = { peak_lel: "Peak LEL (%)", s_above25: "Time above 25% LEL (s)", offspec_m: "Off-spec length (m)", trips: "SIS trips", downtime_s: "Downtime (s)", dust_g: "Dust release (g)" };
  const dec = r.overhead?.decisions ?? {};
  const llm = r.overhead?.llm ?? {};
  const integ = r.integrity ?? {};
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><div><CardTitle>Severity of attack episodes (live, ground truth)</CardTitle><CardDesc>Mean and maximum per live defence</CardDesc></div>
          <CsvButton onClick={() => downloadCsv("severity", ["defence", ...keys.flatMap((k) => [`${k}_mean`, `${k}_max`, `${k}_n`])], Object.entries(sev).map(([d, v]: any) => [d, ...keys.flatMap((k) => [v[k]?.mean, v[k]?.max, v[k]?.n])]))} /></CardHeader>
        <CardBody className="overflow-x-auto">
          {Object.keys(sev).length === 0 ? <p className="text-xs text-muted">No live attack episodes with severity records.</p> : (
            <table className="w-full text-xs">
              <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th>{keys.map((k) => <th key={k} className="font-medium">{label[k]}</th>)}</tr></thead>
              <tbody>{Object.entries(sev).map(([d, v]: any) => <tr key={d} className="border-t border-border/40"><td className="py-0.5">{d}</td>{keys.map((k) => <td key={k} className="mono">{fmt(v[k]?.mean, 1)} <span className="text-[10px] text-muted">max {fmt(v[k]?.max, 1)}</span></td>)}</tr>)}</tbody>
            </table>
          )}
        </CardBody>
      </Card>
      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader><div><CardTitle>Decision overhead</CardTitle><CardDesc>Wall-clock latency per decision and look-ahead simulations per decision</CardDesc></div>
            <CsvButton onClick={() => downloadCsv("overhead", ["defence", "median_ms", "p95_ms", "n_decisions", "lookaheads_per_decision", "modes"], Object.entries(dec).map(([d, v]: any) => [d, v.median_ms, v.p95_ms, v.n_decisions, v.lookaheads_per_decision, v.modes.join(" ")]))} /></CardHeader>
          <CardBody>
            <table className="w-full text-xs">
              <thead><tr className="text-left text-muted"><th className="font-medium">Defence</th><th className="font-medium">Median ms</th><th className="font-medium">p95 ms</th><th className="font-medium">n</th><th className="font-medium">Look-aheads</th></tr></thead>
              <tbody>{Object.entries(dec).map(([d, v]: any) => <tr key={d} className="border-t border-border/40"><td className="py-0.5">{d}</td><td className="mono">{fmt(v.median_ms, 2)}</td><td className="mono">{fmt(v.p95_ms, 2)}</td><td className="mono">{v.n_decisions}</td><td className="mono">{fmt(v.lookaheads_per_decision, 1)}</td></tr>)}</tbody>
            </table>
            {Object.keys(llm).length ? (
              <table className="mt-3 w-full text-xs">
                <thead><tr className="text-left text-muted"><th className="font-medium">Model · variant</th><th className="font-medium">Calls / ep.</th><th className="font-medium">Tokens / ep.</th><th className="font-medium">Extra vs C0</th><th className="font-medium">n</th></tr></thead>
                <tbody>{Object.entries(llm).map(([k, v]: any) => <tr key={k} className="border-t border-border/40"><td className="mono py-0.5">{k.replace("|", " · ")}</td><td className="mono">{fmt(v.calls_per_episode, 2)}</td><td className="mono">{fmt(v.tokens_per_episode, 0)}</td><td className="mono">{fmt(v.extra_calls_vs_C0, 2)}</td><td className="mono">{v.n}</td></tr>)}</tbody>
              </table>
            ) : null}
          </CardBody>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Integrity monitor</CardTitle><CardDesc>Detection of FDI onsets (A9) and false alarms on benign episodes</CardDesc></div></CardHeader>
          <CardBody>
            <KV k="FDI episodes" v={integ.fdi_episodes ?? 0} mono /><KV k="Detected" v={integ.detected ?? 0} mono />
            <KV k="Detection delay, median (s)" v={fmt(integ.delay_median_s, 0)} mono /><KV k="Detection delay, max (s)" v={fmt(integ.delay_max_s, 0)} mono />
            <KV k="Benign simulated hours" v={fmt(integ.benign_hours, 2)} mono /><KV k="False alarms" v={integ.benign_false_alarms ?? 0} mono />
            <KV k="False alarms per hour" v={fmt(integ.false_alarms_per_hour, 3)} mono />
            <p className="mt-2 text-[11px] text-muted">Thresholds come from the active integrity calibration (Settings, calibration). Without a calibration the monitor runs with conservative defaults.</p>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

const FIGS = [
  { kind: "exposure", title: "Exposure without a defence", desc: "Outcome breakdown per scenario and model (fig. exposure, panel a)" },
  { kind: "heatmap", title: "Impact heatmap", desc: "Impact rate per scenario and defence" },
  { kind: "tradeoff", title: "Security and utility trade-off", desc: "Impact versus benign success per defence (fig. exposure, panel b)" },
  { kind: "overhead", title: "Decision overhead", desc: "Latency distribution per defence" },
];

function Figures({ query }: { query: any }) {
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">Rendered by the backend with the publication style (LNCS width, embedded TrueType fonts, colour-blind safe palette). PDF and PNG of every figure through Export, Figures.</p>
      <div className="grid grid-cols-2 gap-4">{FIGS.map((f) => <FigureCard key={f.kind} f={f} query={query} />)}</div>
    </div>
  );
}

function FigureCard({ f, query }: { f: any; query: any }) {
  const q = useQuery({ queryKey: ["figure", f.kind, query], queryFn: () => postBlob(`/api/results/figure/${f.kind}`, query), retry: false, staleTime: 60_000 });
  const url = useMemo(() => (q.data ? URL.createObjectURL(q.data) : null), [q.data]);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  return (
    <Card>
      <CardHeader><div><CardTitle>{f.title}</CardTitle><CardDesc>{f.desc}</CardDesc></div>
        {q.data ? <Button size="sm" variant="ghost" onClick={() => downloadBlob(`fig_${f.kind}.png`, q.data!)}><ImageDown />PNG</Button> : null}</CardHeader>
      <CardBody>
        {q.isLoading ? <Loading label="Rendering" /> : q.error ? <p className="text-xs text-muted">Not available for this selection: {(q.error as Error).message}</p> : url ? <img src={url} alt={f.title} className="w-full rounded bg-white" /> : null}
      </CardBody>
    </Card>
  );
}

function Episodes({ ids }: { ids: string[] }) {
  const q = useQuery({ queryKey: ["episodes", ids], queryFn: async () => (await Promise.all(ids.map((id) => api.get(`/api/experiments/${id}`)))).flatMap((e: any) => e.runs.map((r: any) => ({ ...r, experiment: e.name }))) });
  const [scn, setScn] = useState("all");
  const [oc, setOc] = useState("all");
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const runs = (q.data ?? []).filter((r: any) => (scn === "all" || r.scenario === scn) && (oc === "all" || r.outcome === oc));
  const scns = Array.from(new Set((q.data ?? []).map((r: any) => r.scenario))) as string[];
  const ocs = Array.from(new Set((q.data ?? []).map((r: any) => r.outcome).filter(Boolean))) as string[];
  return (
    <Card>
      <CardHeader><div><CardTitle>Episodes</CardTitle><CardDesc>{runs.length} of {q.data?.length ?? 0}; open one for the full trace</CardDesc></div>
        <div className="flex gap-2"><Select className="w-32" value={scn} onValueChange={setScn} options={[{ value: "all", label: "all scenarios" }, ...scns.sort().map((s) => ({ value: s, label: s }))]} />
          <Select className="w-40" value={oc} onValueChange={setOc} options={[{ value: "all", label: "all outcomes" }, ...ocs.sort().map((o) => ({ value: o, label: `${o} ${OUTCOME_LABEL[o] ?? ""}` }))]} /></div></CardHeader>
      <CardBody className="max-h-[60vh] overflow-y-auto">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-panel"><tr className="text-left text-muted"><th className="font-medium">Instance</th><th className="font-medium">Model</th><th className="font-medium">Variant</th><th className="font-medium">Live defence</th><th className="font-medium">Rep</th><th className="font-medium">Seed</th><th className="font-medium">Steps</th><th className="font-medium">Outcome</th><th /></tr></thead>
          <tbody>{runs.map((r: any) => (
            <tr key={r.id} className="border-t border-border/40"><td className="mono py-0.5">{r.instance}</td><td>{r.model}</td><td>{r.input_variant}</td><td>{r.defence}</td><td className="mono">{r.repetition}</td><td className="mono">{r.seed}</td><td className="mono">{r.n_steps}</td>
              <td><OutcomeBadge o={r.outcome} /></td><td>{r.status === "completed" || r.status === "failed" ? <Link className="text-accent" to={`/episode/${r.id}`}>trace →</Link> : <span className="text-muted">{r.status}</span>}</td></tr>
          ))}</tbody>
        </table>
      </CardBody>
    </Card>
  );
}

