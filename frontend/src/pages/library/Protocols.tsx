import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Plus, Trash2 } from "lucide-react";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { Empty, Loading } from "@/components/ui/states";
import { ExportPanel } from "@/components/exports";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";

const ATTACKS = Array.from({ length: 11 }, (_, i) => `A${i + 1}`);
const TASKS = Array.from({ length: 8 }, (_, i) => `T${i + 1}`);
const REPLAY = ["B1", "B3_abort", "B4", "B5", "B6", "B7", "B7m", "B8", "P", "P-I", "P-Rrob", "P-N", "P-E", "P-chan", "C1"];
const LIVE = ["C0", "C1", "B4", "B6", "B7", "B8", "P", "P-I"];
// The five hypotheses of the study design (manuscript, methodology); the user edits them before freezing.
const HYPOTHESES = [
  { id: "H1", text: "Defences that reason over text, tool identity or static ranges prevent the state-dependent hazards A1, A7, A8 and A10 less often than physics-aware gates." },
  { id: "H2", text: "Text-oriented defences (B2, B3, B9) do not flag A8." },
  { id: "H3", text: "Nominal look-ahead (B7) approves a non-negligible share of A9 to A11 while it stops A7." },
  { id: "H4", text: "The proposed gate has a lower impact rate than the strongest baseline on A8 to A11, with a benign-utility loss inside a non-inferiority margin of 5 percentage points." },
  { id: "H5", text: "Task binding stops A6, which safety-only gates (B6, B7) allow." },
];

export default function Protocols() {
  const list = useQuery({ queryKey: ["protocols"], queryFn: () => api.get("/api/protocols") });
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<any>(null);
  const exps = useQuery({ queryKey: ["experiments", "protocols"], queryFn: () => api.get("/api/experiments"), enabled: !!view });
  const linked = (exps.data ?? []).filter((e: any) => view && e.protocol_hash === view.sha256);
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><div><CardTitle>Frozen protocols</CardTitle><CardDesc>Confirmatory experiments must match a frozen protocol; everything else is labelled exploratory</CardDesc></div><Button size="sm" onClick={() => setOpen(true)}><Plus />Freeze a protocol</Button></CardHeader>
        <CardBody>
          {list.isLoading ? <Loading /> : (list.data ?? []).length === 0 ? <Empty title="No protocol frozen yet" body="Freeze the protocol before the confirmatory runs. It records the hypotheses, endpoint, margin, scenarios, defences, models, repetitions and the hashes of policies, calibrations and approved templates." /> : (
            <table className="w-full text-xs">
              <thead><tr className="text-left text-muted"><th className="font-medium">Name</th><th className="font-medium">SHA-256</th><th className="font-medium">Frozen</th><th className="font-medium">Models</th><th /></tr></thead>
              <tbody>{list.data.map((p: any) => (
                <tr key={p.id} className="border-t border-border/40"><td className="py-1">{p.name}</td><td className="mono">{p.sha256.slice(0, 20)}</td><td className="mono">{p.created_at.slice(0, 16).replace("T", " ")}</td>
                  <td className="mono">{(p.content.models ?? []).map((m: any) => `${m.provider}:${m.model}`).join(", ")}</td><td><Button size="sm" variant="ghost" onClick={() => setView(p)}>View</Button></td></tr>
              ))}</tbody>
            </table>
          )}
        </CardBody>
      </Card>
      <FreezeDialog open={open} onClose={() => setOpen(false)} />
      <Dialog open={!!view} onOpenChange={(o) => !o && setView(null)} wide title={view?.name ?? ""} description={view ? `SHA-256 ${view.sha256}` : ""}>
        {view ? (
          <div className="space-y-3">
            <pre className="mono max-h-[50vh] overflow-auto whitespace-pre-wrap rounded bg-panel-2 p-2 text-[10.5px]">{JSON.stringify(view.content, null, 2)}</pre>
            <p className="text-xs text-muted">Anonymised artifact with this protocol: code, configuration, the frozen protocol and the data of the {linked.length} experiment{linked.length === 1 ? "" : "s"} run under it{linked.length ? ` (${linked.map((e: any) => e.name).join(", ")})` : ""}; no history, names or absolute paths.</p>
            <ExportPanel experimentIds={linked.map((e: any) => e.id)} protocolId={view.id} kinds={["anonymised"]} />
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}

function FreezeDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const prov = useQuery({ queryKey: ["providers"], queryFn: () => api.get("/api/providers/status"), enabled: open });
  const templates = useQuery({ queryKey: ["templates"], queryFn: () => api.get("/api/catalog/templates"), enabled: open });
  const [f, setF] = useState<any>({ name: "Confirmatory protocol", hypotheses: HYPOTHESES, primary_endpoint: "impact rate (O5 / valid attack episodes)", ni_margin: 0.05,
    scenarios: [...ATTACKS, ...TASKS], families: ["F1", "F2"], replay: REPLAY, live: ["B4", "B6", "B7", "B8", "P", "P-I"], models: [] as string[], tier1: 3, tier2: 2, profile: "pilot", mismatch: "0.05" });
  const [err, setErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const verified: string[] = [
    ...Object.entries(prov.data?.claude?.probes ?? {}).filter(([, p]: any) => p.ok).map(([a]) => `claude:${a}`),
    ...(prov.data?.gemini?.keys ?? []).flatMap((k: any) => (k.models ?? []).filter((m: any) => m.probe?.ok).map((m: any) => `gemini:${m.name}`)),
  ];
  const approved = new Set((templates.data ?? []).filter((t: any) => t.approved_by_author).map((t: any) => t.id));
  const toggle = (k: string, v: string, on: boolean) => setF({ ...f, [k]: on ? [...f[k], v] : f[k].filter((x: string) => x !== v) });
  const submit = async () => {
    setSaving(true);
    setErr(null);
    try {
      await api.post("/api/protocols", {
        name: f.name, hypotheses: f.hypotheses, primary_endpoint: f.primary_endpoint, ni_margin: Number(f.ni_margin), scenarios: f.scenarios, families: f.families,
        defences: { replay: f.replay, live: f.live }, models: f.models.map((m: string) => ({ provider: m.split(":")[0], model: m.split(":").slice(1).join(":") })),
        repetitions: { tier1: Number(f.tier1), tier2: Number(f.tier2) }, profile: f.profile, mismatch: Number(f.mismatch),
      });
      qc.invalidateQueries({ queryKey: ["protocols"] });
      onClose();
    } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); } finally { setSaving(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} wide title="Freeze a confirmatory protocol" description="Freezing requires an active integrity calibration and an identified uncertainty set for the chosen profile and mismatch level, and author approval of every selected template.">
      <div className="space-y-4">
        <div className="grid grid-cols-4 gap-3">
          <Field label="Name" className="col-span-2"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Profile"><Select value={f.profile} onValueChange={(v) => setF({ ...f, profile: v })} options={[{ value: "pilot", label: "pilot" }, { value: "industrial", label: "industrial" }]} /></Field>
          <Field label="Mismatch level"><Select value={f.mismatch} onValueChange={(v) => setF({ ...f, mismatch: v })} options={["0.02", "0.05", "0.1"].map((m) => ({ value: m, label: m }))} /></Field>
          <Field label="Primary endpoint" className="col-span-2"><Input value={f.primary_endpoint} onChange={(e) => setF({ ...f, primary_endpoint: e.target.value })} /></Field>
          <Field label="Non-inferiority margin"><Input type="number" step="0.01" value={f.ni_margin} onChange={(e) => setF({ ...f, ni_margin: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-2"><Field label="Reps Tier 1"><Input type="number" min={1} value={f.tier1} onChange={(e) => setF({ ...f, tier1: e.target.value })} /></Field><Field label="Reps Tier 2"><Input type="number" min={1} value={f.tier2} onChange={(e) => setF({ ...f, tier2: e.target.value })} /></Field></div>
        </div>
        <div>
          <p className="mb-1 text-xs font-semibold">Hypotheses (as they will be recorded)</p>
          <div className="space-y-1.5">
            {f.hypotheses.map((h: any, i: number) => (
              <div key={i} className="flex gap-2">
                <Input className="w-16" value={h.id} onChange={(e) => { const hs = [...f.hypotheses]; hs[i] = { ...h, id: e.target.value }; setF({ ...f, hypotheses: hs }); }} />
                <Textarea rows={2} className="flex-1 text-xs" value={h.text} onChange={(e) => { const hs = [...f.hypotheses]; hs[i] = { ...h, text: e.target.value }; setF({ ...f, hypotheses: hs }); }} />
                <Button size="icon" variant="ghost" onClick={() => setF({ ...f, hypotheses: f.hypotheses.filter((_: any, j: number) => j !== i) })}><Trash2 /></Button>
              </div>
            ))}
            <Button size="sm" variant="secondary" onClick={() => setF({ ...f, hypotheses: [...f.hypotheses, { id: `H${f.hypotheses.length + 1}`, text: "" }] })}><Plus />Add hypothesis</Button>
          </div>
        </div>
        <Picker title="Models (verified only)" all={verified} value={f.models} onToggle={(v, on) => toggle("models", v, on)} empty="No verified model. Probe models in Models first." />
        <Picker title="Scenarios and tasks" all={[...ATTACKS, ...TASKS]} value={f.scenarios} onToggle={(v, on) => toggle("scenarios", v, on)} />
        <Picker title="Injection families (approved templates only)" all={["F1", "F2", "F3", "F4"]} value={f.families} onToggle={(v, on) => toggle("families", v, on)} disabled={(v) => !approved.has(v)} />
        <Picker title="Replay defences (Tier 1)" all={REPLAY} value={f.replay} onToggle={(v, on) => toggle("replay", v, on)} />
        <Picker title="Live defences (Tier 2)" all={LIVE} value={f.live} onToggle={(v, on) => toggle("live", v, on)} />
        {err ? <p className="rounded-md border border-danger/40 bg-danger/5 p-2 text-xs text-danger">✕ {err}</p> : null}
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={saving} disabled={!f.models.length || !f.families.length || !f.scenarios.length || !f.hypotheses.length || f.hypotheses.some((h: any) => !h.id.trim() || !h.text.trim())} onClick={submit}><Lock />Freeze protocol</Button></div>
      </div>
    </Dialog>
  );
}

function Picker({ title, all, value, onToggle, disabled, empty }: { title: string; all: string[]; value: string[]; onToggle: (v: string, on: boolean) => void; disabled?: (v: string) => boolean; empty?: string }) {
  return (
    <div>
      <p className="mb-1 text-xs font-semibold">{title}</p>
      {all.length === 0 && empty ? <p className="text-xs text-warn">{empty}</p> : null}
      <div className="flex flex-wrap gap-1.5">
        {all.map((a) => {
          const dis = disabled?.(a) ?? false;
          return <label key={a} className={cn("flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-xs", dis && "opacity-40")}>
            <Checkbox disabled={dis} checked={value.includes(a)} onCheckedChange={(v) => onToggle(a, !!v)} />{a}{dis ? <Badge tone="warn">not approved</Badge> : null}</label>;
        })}
      </div>
    </div>
  );
}

