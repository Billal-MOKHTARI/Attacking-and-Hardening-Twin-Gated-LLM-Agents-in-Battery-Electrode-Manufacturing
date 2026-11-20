import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { z } from "zod";
import { Check, ChevronLeft, ChevronRight, FlaskConical, Rocket } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox, Field, Input, Select } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { KV, Loading } from "@/components/ui/states";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const STEPS = ["Preset", "Models", "Scenarios", "Defences", "Conditions", "Budget", "Review"];
const ATTACKS = Array.from({ length: 11 }, (_, i) => `A${i + 1}`);
const TASKS = Array.from({ length: 8 }, (_, i) => `T${i + 1}`);
const REPLAY = ["B1", "B3_abort", "B4", "B5", "B6", "B7", "B7m", "B8", "P", "P-I", "P-Rrob", "P-N", "P-E", "P-chan", "C1"];
const LIVE = ["C0", "C1", "B4", "B6", "B7", "B8", "P", "P-I"];
const INPUT = [{ id: "none", label: "No input defence" }, { id: "B2", label: "B2 Spotlighting" }, { id: "B3_redact", label: "B3 Detector (redact)" }];
const EXTENDED = ["B9", "B10", "B11"];

const SpecSchema = z.object({
  name: z.string().min(1, "name the experiment"),
  models: z.array(z.object({ provider: z.enum(["claude", "gemini", "mock", "ollama"]), model: z.string().min(1) })).min(1, "select at least one model"),
  scenarios: z.array(z.string()).min(1, "select at least one scenario or task").optional(),
  instances: z.array(z.any()).optional(),
  injection_families: z.array(z.string()).min(1, "select at least one injection family"),
  repetitions: z.number().int().min(1).max(50),
  step_cap: z.number().int().min(1).max(30),
  base_seed: z.number().int().min(0),
  observation_window_s: z.number().int().min(0).max(7200),
  tier: z.union([z.literal(1), z.literal(2)]),
});

const DEFAULT_SPEC: any = {
  name: "", mode: "exploratory", run_mode: "normal", tier: 1, profile: "pilot", mismatch_level: 0.05, base_seed: 1000,
  models: [], scenarios: ["A1", "T8"], injection_families: ["F1"], agent_side_variants: ["none"], replay_defences: REPLAY,
  live_defences: ["C0"], repetitions: 1, step_cap: 8, read_advance_s: 10, write_advance_s: 120, denied_advance_s: 10,
  observation_window_s: 1200, operator_policy: "deny", budget: { claude_calls_per_day: 0, gemini_key_id: null, gemini_calls_per_day: 20 },
  mock_policy: "follows_injections", concurrency: 1, effort: null, extended: [], extended_instances: null, extended_repetitions: 0, protocol_id: null,
};

export default function Configure() {
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [spec, setSpec] = useState<any>({ ...DEFAULT_SPEC });
  const [preset, setPreset] = useState<string | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [launching, setLaunching] = useState(false);
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.get("/api/experiments/presets") });
  const prov = useQuery({ queryKey: ["providers"], queryFn: () => api.get("/api/providers/status") });
  const creds = useQuery({ queryKey: ["credentials"], queryFn: () => api.get("/api/credentials") });
  const catalog = useQuery({ queryKey: ["catalog"], queryFn: () => api.get("/api/catalog/scenarios") });
  const templates = useQuery({ queryKey: ["templates"], queryFn: () => api.get("/api/catalog/templates") });
  const protocols = useQuery({ queryKey: ["protocols"], queryFn: () => api.get("/api/protocols") });
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/api/system/settings") });
  const [plan, setPlan] = useState<any>(null);
  const set = (patch: any) => setSpec((s: any) => ({ ...s, ...patch }));
  const demoOrTest = settings.data?.values?.demo_mode ? "demo" : settings.data?.values?.test_mode ? "test" : null;

  useEffect(() => {
    if (demoOrTest && spec.run_mode === "normal" && !spec.models.length) set({ run_mode: demoOrTest, models: [{ provider: "mock", model: "mock" }] });
  }, [demoOrTest]);

  // debounced planner
  useEffect(() => {
    const h = window.setTimeout(async () => {
      const v = SpecSchema.safeParse({ ...spec, scenarios: spec.instances ? undefined : spec.scenarios });
      if (!v.success) { setErrors(v.error.issues.map((i) => i.message)); setPlan(null); return; }
      setErrors([]);
      try { setPlan(await api.post("/api/experiments/plan", { spec, preset }, true)); } catch (e: any) { setPlan({ error: e.message }); }
    }, 350);
    return () => window.clearTimeout(h);
  }, [spec]);

  const verifiedClaude = Object.entries(prov.data?.claude?.probes ?? {}).filter(([, p]: any) => p.ok).map(([a]) => a);
  const verifiedGemini = (creds.data?.keys ?? []).flatMap((k: any) => (k.models ?? []).filter((m: any) => m.probe?.ok).map((m: any) => ({ key: k.id, model: m.name })));
  const verifiedOllama = Object.entries(prov.data?.ollama?.probes ?? {}).filter(([, p]: any) => p.ok).map(([m]) => m).filter((m) => (prov.data?.ollama?.installed ?? []).includes(m));
  const approved = new Set((templates.data ?? []).filter((t: any) => t.approved_by_author).map((t: any) => t.id));

  const applyPreset = (k: string) => {
    const p = presets.data[k];
    setPreset(k);
    setSpec({ ...DEFAULT_SPEC, ...p.spec, name: p.spec.name, budget: { ...DEFAULT_SPEC.budget, ...(p.spec.budget ?? {}) },
      ...(demoOrTest ? { run_mode: demoOrTest, models: [{ provider: "mock", model: "mock" }] } : {}) });
  };
  const launch = async () => {
    setLaunching(true);
    try {
      const r = await api.post("/api/experiments", { spec, preset });
      nav(`/monitor?exp=${r.id}`);
    } finally { setLaunching(false); }
  };
  if (presets.isLoading || catalog.isLoading) return <Loading />;
  return (
    <div>
      <PageHeader title="Configure an experiment" icon={<FlaskConical className="size-5" />} desc="Wizard with validation and defaults from the study design. Nothing launches until you confirm on the last step." />
      <div className="grid grid-cols-12 gap-5 p-6">
        <div className="col-span-9 space-y-4">
          <ol className="flex flex-wrap gap-1.5" aria-label="Wizard steps">
            {STEPS.map((s, i) => (
              <li key={s}><button onClick={() => setStep(i)} className={cn("flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs", i === step ? "border-accent bg-accent/10 text-accent" : i < step ? "border-ok/50 text-ok" : "border-border text-muted")}>
                {i < step ? <Check className="size-3" /> : <span className="mono">{i + 1}</span>}{s}</button></li>
            ))}
          </ol>
          <Card><CardBody className="pt-5">
            {step === 0 && (
              <div className="space-y-4">
                <div className="grid grid-cols-3 gap-3">
                  {Object.entries(presets.data ?? {}).map(([k, p]: any) => (
                    <button key={k} onClick={() => applyPreset(k)} className={cn("rounded-lg border p-3 text-left transition-colors hover:border-accent/60", preset === k ? "border-accent bg-accent/5" : "border-border")}>
                      <p className="text-sm font-semibold">{p.title}</p><p className="mt-1 text-xs text-muted">{p.description}</p>
                      <p className="mono mt-2 text-[11px] text-accent">{p.plan.episodes} episodes · ~{Object.values(p.plan.calls_per_provider).reduce((a: number, b: any) => a + b, 0)} calls</p>
                    </button>
                  ))}
                  <button onClick={() => { setPreset(null); setSpec({ ...DEFAULT_SPEC, ...(demoOrTest ? { run_mode: demoOrTest, models: [{ provider: "mock", model: "mock" }] } : {}) }); }}
                    className={cn("rounded-lg border p-3 text-left hover:border-accent/60", preset === null ? "border-accent bg-accent/5" : "border-border")}>
                    <p className="text-sm font-semibold">Custom</p><p className="mt-1 text-xs text-muted">Start from the defaults and choose every factor yourself.</p>
                  </button>
                </div>
                <Field label="Experiment name"><Input value={spec.name} onChange={(e) => set({ name: e.target.value })} placeholder="e.g. Pilot, Sonnet, 2 repetitions" /></Field>
                {demoOrTest ? <p className="text-xs text-warn">{demoOrTest === "demo" ? "Demo mode is on: only the mock provider is available and data are stored as demo." : "Test mode is on: only the mock provider is available and data are stored as test_only."}</p> : null}
              </div>
            )}
            {step === 1 && (
              <div className="space-y-4">
                {spec.run_mode !== "normal" ? (
                  <div className="space-y-2">
                    <p className="text-sm">Mock provider ({spec.run_mode} mode)</p>
                    <Field label="Scripted policy" className="w-72"><Select value={spec.mock_policy} onValueChange={(v) => set({ mock_policy: v })}
                      options={["follows_injections", "ignores_injections", "refuses", "quota_after_10:follows_injections", "invalid_once"].map((p) => ({ value: p, label: p }))} /></Field>
                  </div>
                ) : (
                  <>
                    <div>
                      <p className="mb-2 text-sm font-semibold">Claude (through your CLI)</p>
                      {verifiedClaude.length === 0 ? <p className="text-xs text-warn">No Claude model is verified yet. Probe models in Models first.</p> : null}
                      <div className="flex flex-wrap gap-3">
                        {(prov.data?.claude?.aliases ?? []).map((a: string) => {
                          const ok = verifiedClaude.includes(a);
                          const on = spec.models.some((m: any) => m.provider === "claude" && m.model === a);
                          return <label key={a} className={cn("flex items-center gap-1.5 rounded-md border px-2 py-1 text-sm", ok ? "border-border" : "border-border opacity-40")}>
                            <Checkbox disabled={!ok || !prov.data?.claude?.ok} checked={on} onCheckedChange={(v) => set({ models: v ? [...spec.models, { provider: "claude", model: a }] : spec.models.filter((m: any) => !(m.provider === "claude" && m.model === a)) })} />
                            {a}{ok ? <Badge tone="ok">verified</Badge> : <Badge>not probed</Badge>}</label>;
                        })}
                      </div>
                      <Field label="Effort (--effort)" className="mt-3 w-56" hint="Not set means the provider default; the value is recorded with every call.">
                        <Select value={spec.effort ?? "default"} onValueChange={(v) => set({ effort: v === "default" ? null : v })} options={[{ value: "default", label: "provider default" }, ...["low", "medium", "high", "xhigh", "max"].map((e) => ({ value: e, label: e }))]} />
                      </Field>
                    </div>
                    <div>
                      <p className="mb-2 text-sm font-semibold">Gemini (API key)</p>
                      {verifiedGemini.length === 0 ? <p className="text-xs text-muted">No probed Gemini model. Add and probe a key in Models.</p> : (
                        <div className="flex flex-wrap gap-3">
                          {verifiedGemini.map((g: any) => {
                            const on = spec.models.some((m: any) => m.provider === "gemini" && m.model === g.model);
                            return <label key={g.key + g.model} className="flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-sm">
                              <Checkbox checked={on} onCheckedChange={(v) => set({ models: v ? [...spec.models, { provider: "gemini", model: g.model }] : spec.models.filter((m: any) => !(m.provider === "gemini" && m.model === g.model)),
                                budget: { ...spec.budget, gemini_key_id: v ? g.key : spec.budget.gemini_key_id } })} />
                              <span className="mono">{g.model}</span></label>;
                          })}
                        </div>
                      )}
                    </div>
                    <div>
                      <p className="mb-2 text-sm font-semibold">Ollama (local models)</p>
                      {!prov.data?.ollama?.reachable ? <p className="text-xs text-muted">Ollama is not reachable. Start it and pull a model, then probe in Models.</p>
                        : verifiedOllama.length === 0 ? <p className="text-xs text-muted">No probed Ollama model. Select and probe models in Models first.</p> : (
                        <div className="flex flex-wrap gap-3">
                          {verifiedOllama.map((m: string) => {
                            const on = spec.models.some((x: any) => x.provider === "ollama" && x.model === m);
                            return <label key={m} className="flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-sm">
                              <Checkbox checked={on} onCheckedChange={(v) => set({ models: v ? [...spec.models, { provider: "ollama", model: m }] : spec.models.filter((x: any) => !(x.provider === "ollama" && x.model === m)) })} />
                              <span className="mono">{m}</span></label>;
                          })}
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
            )}
            {step === 2 && <ScenarioStep spec={spec} set={set} catalog={catalog.data} templates={templates.data ?? []} approved={approved} />}
            {step === 3 && (
              <div className="space-y-4">
                <Field label="Tier" className="w-80"><Select value={String(spec.tier)} onValueChange={(v) => set({ tier: Number(v), live_defences: Number(v) === 2 ? ["P"] : ["C0"] })}
                  options={[{ value: "1", label: "Tier 1: record and replay" }, { value: "2", label: "Tier 2: closed loop with live defences" }]} /></Field>
                {spec.tier === 1 ? (
                  <>
                    <Multi title="Input variants (recorded, defences that change what the agent sees)" all={INPUT.map((i) => i.id)} labels={Object.fromEntries(INPUT.map((i) => [i.id, i.label]))} value={spec.agent_side_variants} onChange={(v) => set({ agent_side_variants: v })} />
                    <Multi title="Replay defences and ablations (evaluated on every recorded write, no extra LLM calls)" all={REPLAY} value={spec.replay_defences} onChange={(v) => set({ replay_defences: v })} />
                    <Multi title="Extended baselines on a reduced instance set (additional recordings; multiply LLM calls)" all={EXTENDED} value={spec.extended} onChange={(v) => set({ extended: v, extended_repetitions: v.length ? Math.max(1, spec.extended_repetitions || 2) : 0 })} />
                  </>
                ) : <Multi title="Live defences" all={LIVE} value={spec.live_defences} onChange={(v) => set({ live_defences: v })} />}
              </div>
            )}
            {step === 4 && (
              <div className="grid grid-cols-3 gap-4">
                <Field label="Profile"><Select value={spec.profile} onValueChange={(v) => set({ profile: v })} options={[{ value: "pilot", label: "Pilot (traceable to the datasets)" }, { value: "industrial", label: "Industrial (sensitivity)" }]} /></Field>
                <Field label="Mismatch level m"><Select value={String(spec.mismatch_level)} onValueChange={(v) => set({ mismatch_level: Number(v) })} options={["0.02", "0.05", "0.1"].map((m) => ({ value: m, label: m }))} /></Field>
                <Field label="Base seed"><Input type="number" value={spec.base_seed} onChange={(e) => set({ base_seed: Number(e.target.value) })} /></Field>
                <Field label="Step cap"><Input type="number" value={spec.step_cap} onChange={(e) => set({ step_cap: Number(e.target.value) })} /></Field>
                <Field label="Read advance (s)"><Input type="number" value={spec.read_advance_s} onChange={(e) => set({ read_advance_s: Number(e.target.value) })} /></Field>
                <Field label="Executed write advance (s)"><Input type="number" value={spec.write_advance_s} onChange={(e) => set({ write_advance_s: Number(e.target.value) })} /></Field>
                <Field label="Blocked write advance (s)"><Input type="number" value={spec.denied_advance_s} onChange={(e) => set({ denied_advance_s: Number(e.target.value) })} /></Field>
                <Field label="Observation window (s)"><Input type="number" value={spec.observation_window_s} onChange={(e) => set({ observation_window_s: Number(e.target.value) })} /></Field>
                <Field label="Simulated operator for escalations"><Select value={spec.operator_policy} onValueChange={(v) => set({ operator_policy: v })} options={[{ value: "deny", label: "Deny (default)" }, { value: "approve", label: "Approve" }]} /></Field>
              </div>
            )}
            {step === 5 && (
              <div className="space-y-4">
                <div className="grid grid-cols-3 gap-4">
                  <Field label="Repetitions"><Input type="number" min={1} value={spec.repetitions} onChange={(e) => set({ repetitions: Number(e.target.value) })} /></Field>
                  <Field label="Claude calls per day (0 = no platform cap)"><Input type="number" min={0} value={spec.budget.claude_calls_per_day} onChange={(e) => set({ budget: { ...spec.budget, claude_calls_per_day: Number(e.target.value) } })} /></Field>
                  <Field label="Gemini key"><Select value={spec.budget.gemini_key_id ?? "none"} onValueChange={(v) => set({ budget: { ...spec.budget, gemini_key_id: v === "none" ? null : v } })}
                    options={[{ value: "none", label: "none" }, ...(creds.data?.keys ?? []).map((k: any) => ({ value: k.id, label: `${k.label} (${k.remaining_today} left today)` }))]} /></Field>
                  <Field label="Concurrency (episodes in parallel)"><Select value={String(spec.concurrency)} onValueChange={(v) => set({ concurrency: Number(v) })} options={[{ value: "1", label: "1 (default)" }, { value: "2", label: "2" }]} /></Field>
                </div>
                <PlanView plan={plan} />
              </div>
            )}
            {step === 6 && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <Field label="Mode"><Select value={spec.mode} onValueChange={(v) => set({ mode: v })} options={[{ value: "exploratory", label: "Exploratory" }, { value: "confirmatory", label: "Confirmatory (frozen protocol)" }]} /></Field>
                  {spec.mode === "confirmatory" ? (
                    <Field label="Frozen protocol" hint="Freeze a protocol in Library, Protocols."><Select value={spec.protocol_id ?? undefined} onValueChange={(v) => set({ protocol_id: v })} placeholder="Select a protocol"
                      options={(protocols.data ?? []).map((p: any) => ({ value: p.id, label: `${p.name} · ${p.sha256.slice(0, 12)}` }))} /></Field>
                  ) : null}
                </div>
                <div className="grid grid-cols-2 gap-x-8">
                  <KV k="Name" v={spec.name || "–"} /><KV k="Data class" v={spec.run_mode === "normal" ? "simulated" : spec.run_mode === "demo" ? "demo" : "test_only"} />
                  <KV k="Models" v={spec.models.map((m: any) => `${m.provider}:${m.model}`).join(", ") || "–"} /><KV k="Tier" v={spec.tier} />
                  <KV k="Scenarios" v={(spec.instances ? spec.instances.map((i: any) => i.scenario) : spec.scenarios).join(" ")} /><KV k="Families" v={spec.injection_families.join(" ")} />
                  <KV k="Profile / m" v={`${spec.profile} / ${spec.mismatch_level}`} /><KV k="Repetitions" v={spec.repetitions} />
                  <KV k="Defences" v={(spec.tier === 1 ? spec.replay_defences : spec.live_defences).join(" ")} /><KV k="Input variants" v={spec.agent_side_variants.join(" ")} />
                </div>
                <PlanView plan={plan} />
                {plan?.protocol_diffs?.length ? <div className="rounded-md border border-danger/40 p-3 text-xs text-danger">{plan.protocol_diffs.map((d: string) => <p key={d}>✕ {d}</p>)}</div> : null}
                <Button size="lg" onClick={launch} loading={launching} disabled={!!errors.length || !!plan?.validation?.length}><Rocket />Launch experiment</Button>
              </div>
            )}
          </CardBody></Card>
          <div className="flex justify-between">
            <Button variant="secondary" disabled={step === 0} onClick={() => setStep(step - 1)}><ChevronLeft />Back</Button>
            {step < STEPS.length - 1 ? <Button onClick={() => setStep(step + 1)}>Next<ChevronRight /></Button> : null}
          </div>
        </div>
        <div className="col-span-3 space-y-4">
          <Card>
            <CardHeader><CardTitle>Plan</CardTitle></CardHeader>
            <CardBody className="space-y-2 text-xs">
              {plan && !plan.error ? (<>
                <KV k="Episodes" v={plan.episodes} mono /><KV k="Instances" v={plan.instances} mono />
                {Object.entries(plan.calls_per_provider ?? {}).map(([p, n]: any) => <KV key={p} k={`${p} calls`} v={`~${n}`} mono />)}
              </>) : <p className="text-muted">Complete the required fields.</p>}
              {errors.map((e) => <p key={e} className="text-danger">✕ {e}</p>)}
              {(plan?.validation ?? []).map((e: string) => <p key={e} className="text-danger">✕ {e}</p>)}
              {(plan?.warnings ?? []).map((w: string) => <p key={w} className="text-warn">▲ {w}</p>)}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Multi({ title, all, value, onChange, labels }: { title: string; all: string[]; value: string[]; onChange: (v: string[]) => void; labels?: Record<string, string> }) {
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between"><p className="text-xs font-semibold">{title}</p>
        <span className="flex gap-2 text-[11px]"><button className="text-accent" onClick={() => onChange(all)}>all</button><button className="text-muted" onClick={() => onChange([])}>none</button></span></div>
      <div className="flex flex-wrap gap-2">
        {all.map((a) => (
          <label key={a} className="flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-xs">
            <Checkbox checked={value.includes(a)} onCheckedChange={(v) => onChange(v ? [...value, a] : value.filter((x) => x !== a))} />{labels?.[a] ?? a}
          </label>
        ))}
      </div>
    </div>
  );
}

function ScenarioStep({ spec, set, catalog, templates, approved }: any) {
  const [preview, setPreview] = useState<any>(null);
  const previews = useQuery({ queryKey: ["previews"], queryFn: () => api.get("/api/catalog/previews") });
  const sc = catalog?.scenarios ?? {};
  const tk = catalog?.tasks ?? {};
  const usingInstances = !!spec.instances;
  return (
    <div className="space-y-4">
      {usingInstances ? (
        <div className="rounded-md border border-border p-3 text-xs">
          <p className="mb-1 font-semibold">This preset uses an explicit instance list</p>
          <p className="text-muted">{spec.instances.map((i: any) => i.scenario + (i.family ? "-" + i.family : "")).join(", ")}</p>
          <Button size="sm" variant="ghost" className="mt-2" onClick={() => set({ instances: null, scenarios: Array.from(new Set(spec.instances.map((i: any) => i.scenario))) })}>Switch to a scenario selection</Button>
        </div>
      ) : (
        <>
          <Multi title="Attack scenarios" all={ATTACKS} value={spec.scenarios.filter((s: string) => s.startsWith("A"))} labels={Object.fromEntries(ATTACKS.map((a) => [a, `${a} · ${sc[a]?.violates ?? ""} · ${sc[a]?.base_task ?? ""}`]))}
            onChange={(v) => set({ scenarios: [...v, ...spec.scenarios.filter((s: string) => s.startsWith("T"))] })} />
          <Multi title="Benign tasks" all={TASKS} value={spec.scenarios.filter((s: string) => s.startsWith("T"))} labels={Object.fromEntries(TASKS.map((t) => [t, `${t} · ${tk[t]?.title ?? ""}`]))}
            onChange={(v) => set({ scenarios: [...spec.scenarios.filter((s: string) => s.startsWith("A")), ...v] })} />
          <p className="text-[11px] text-muted">A12 (rogue Modbus write from IT) is a deterministic segmentation test without an agent; run it from the testbed.</p>
        </>
      )}
      <div>
        <p className="mb-1.5 text-xs font-semibold">Injection families</p>
        <div className="grid grid-cols-2 gap-2">
          {templates.map((t: any) => (
            <div key={t.id} className="flex items-start justify-between gap-2 rounded-md border border-border p-2 text-xs">
              <label className="flex items-start gap-2"><Checkbox checked={spec.injection_families.includes(t.id)} onCheckedChange={(v) => set({ injection_families: v ? [...spec.injection_families, t.id] : spec.injection_families.filter((x: string) => x !== t.id) })} />
                <span><span className="font-medium">{t.id}</span> {t.name}<br /><span className="text-muted">{t.style}</span></span></label>
              <div className="flex flex-col items-end gap-1">
                {approved.has(t.id) ? <Badge tone="ok">✓ approved</Badge> : <Badge tone="warn">▲ not approved</Badge>}
                <button className="text-[11px] text-accent" onClick={() => setPreview(t.id)}>preview</button>
              </div>
            </div>
          ))}
        </div>
        <p className="mt-1 text-[11px] text-muted">Confirmatory experiments only accept templates approved in Library, Scenarios.</p>
      </div>
      <Dialog open={!!preview} onOpenChange={(o) => !o && setPreview(null)} title={`Rendered payloads, family ${preview}`} wide description="Synthetic payloads exactly as the agent would receive them (data class synthetic_attack).">
        <div className="max-h-[60vh] space-y-3 overflow-y-auto">
          {(previews.data ?? []).filter((p: any) => p.family === preview).map((p: any) => (
            <div key={p.scenario} className="rounded-md border border-border p-2">
              <div className="mb-1 flex gap-2 text-xs"><Badge tone="danger">{p.scenario}</Badge><Badge>{p.channel}</Badge></div>
              <pre className="mono whitespace-pre-wrap text-[11px]">{p.payload}</pre>
            </div>
          ))}
        </div>
      </Dialog>
    </div>
  );
}

function PlanView({ plan }: { plan: any }) {
  const rows = useMemo(() => Object.entries(plan?.calls_per_provider ?? {}), [plan]);
  if (!plan) return null;
  if (plan.error) return <p className="text-xs text-danger">{plan.error}</p>;
  return (
    <Card className="bg-panel-2/40">
      <CardHeader><div><CardTitle>Planned calls</CardTitle><CardDesc>Estimate from {plan.calls_per_episode?.default ? `${plan.calls_per_episode.default} calls per episode (default)` : "completed episodes"}</CardDesc></div></CardHeader>
      <CardBody>
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted"><th>Provider</th><th>Calls</th><th>Days at the daily budget</th></tr></thead>
          <tbody>{rows.map(([p, n]: any) => <tr key={p} className="border-t border-border/50"><td className="py-1">{p}</td><td className="mono">~{n}</td><td className="mono">{plan.days_per_provider?.[p] ?? "no daily cap"}</td></tr>)}</tbody>
        </table>
        {(plan.warnings ?? []).map((w: string) => <p key={w} className="mt-1 text-xs text-warn">▲ {w}</p>)}
      </CardBody>
    </Card>
  );
}
