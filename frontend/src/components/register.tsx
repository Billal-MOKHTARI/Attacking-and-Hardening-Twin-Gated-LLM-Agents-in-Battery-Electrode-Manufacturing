import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, History, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { ErrorState, Loading } from "@/components/ui/states";
import { api, download } from "@/lib/api";
import { cn, fmt } from "@/lib/utils";

export const SOURCE_TONE: Record<string, any> = { measured_pilot: "ok", documented_parameter: "info", literature_parameter: "agent", derived: "muted", assumption: "warn" };
export const SOURCE_LABEL: Record<string, string> = { measured_pilot: "measured (pilot data)", documented_parameter: "documented", literature_parameter: "literature", derived: "derived", assumption: "assumption" };

export function SourceBadge({ s }: { s: string }) {
  return <Badge tone={SOURCE_TONE[s] ?? "muted"}>{SOURCE_LABEL[s] ?? s}</Badge>;
}

/** Assumption register (Section 4.1): every model parameter with value, unit, source and status. */
export function RegisterTable({ editable = false }: { editable?: boolean }) {
  const qc = useQueryClient();
  const [profile, setProfile] = useState("pilot");
  const [q, setQ] = useState("");
  const [src, setSrc] = useState("any");
  const [unit, setUnit] = useState("any");
  const [edit, setEdit] = useState<any>(null);
  const [hist, setHist] = useState<string | null>(null);
  const data = useQuery({ queryKey: ["register", profile], queryFn: () => api.get(`/api/register?profile=${profile}`) });
  const recs: any[] = data.data?.records ?? [];
  const units = useMemo(() => Array.from(new Set(recs.map((r) => r.used_by))).sort(), [recs]);
  const rows = recs.filter((r) => (src === "any" || r.source_type === src) && (unit === "any" || r.used_by === unit)
    && (!q || r.id.toLowerCase().includes(q.toLowerCase()) || r.name.toLowerCase().includes(q.toLowerCase())));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Profile" className="w-40"><Select value={profile} onValueChange={setProfile} options={[{ value: "pilot", label: "pilot" }, { value: "industrial", label: "industrial" }]} /></Field>
        <Field label="Search" className="w-60"><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="id or name" /></Field>
        <Field label="Source" className="w-48"><Select value={src} onValueChange={setSrc} options={[{ value: "any", label: "any source" }, ...Object.keys(SOURCE_LABEL).map((s) => ({ value: s, label: SOURCE_LABEL[s] }))]} /></Field>
        <Field label="Used by" className="w-40"><Select value={unit} onValueChange={setUnit} options={[{ value: "any", label: "any" }, ...units.map((u) => ({ value: u, label: u }))]} /></Field>
        <div className="ml-auto flex gap-2">
          <Button size="sm" variant="secondary" onClick={() => download(`/api/register/export.csv?profile=${profile}`)}><Download />CSV</Button>
          <Button size="sm" variant="secondary" onClick={() => download(`/api/register/export.tex?profile=${profile}`)}><Download />LaTeX</Button>
        </div>
      </div>
      <p className="mono text-[11px] text-muted">{data.data ? `${rows.length} of ${data.data.count} parameters · register hash ${String(data.data.hash).slice(0, 16)}` : ""}</p>
      {data.isLoading ? <Loading /> : data.error ? <ErrorState error={data.error} /> : (
        <div className="max-h-[62vh] overflow-auto rounded-md border border-border">
          <table className="w-full text-xs">
            <thead className="sticky top-0 z-10 bg-panel"><tr className="text-left text-muted">{["Parameter", "Value", "Unit", "Source", "Used by", "Range", "Note", ""].map((h) => <th key={h} className="px-2 py-1.5 font-medium">{h}</th>)}</tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id + r.profile} className="border-t border-border/40 align-top">
                <td className="px-2 py-1"><p className="mono">{r.id}</p><p className="text-[10px] text-muted">{r.name}</p></td>
                <td className="mono px-2 py-1">{fmt(r.value, 4)}{r.version > 1 ? <span className="ml-1 text-[10px] text-warn">v{r.version}</span> : null}</td>
                <td className={cn("mono px-2 py-1", !r.unit_ok && "text-danger")} title={r.unit_ok ? "unit check passed" : `unit check: ${r.unit_check}`}>{r.unit}{r.unit_ok ? "" : " ✕"}</td>
                <td className="px-2 py-1"><SourceBadge s={r.source_type} />{r.uncertain ? <Badge tone="warn" className="ml-1">in Θ candidates</Badge> : null}<p className="mt-0.5 max-w-56 text-[10px] text-muted">{r.source_id}</p></td>
                <td className="px-2 py-1">{r.used_by}</td>
                <td className="mono px-2 py-1 text-[10px]">{r.range_lo != null ? `[${fmt(r.range_lo, 3)}, ${fmt(r.range_hi, 3)}]` : "–"}</td>
                <td className="max-w-72 px-2 py-1 text-[10px] text-muted">{r.formula ? <span className="mono block">{r.formula}</span> : null}{r.note}</td>
                <td className="px-2 py-1"><div className="flex gap-1">
                  <Button size="icon" variant="ghost" title="History" onClick={() => setHist(r.id)}><History /></Button>
                  {editable ? <Button size="icon" variant="ghost" title="Edit (new version)" onClick={() => setEdit({ ...r, newValue: String(r.value), newNote: "", newSourceType: r.source_type, newSourceId: r.source_id ?? "", newProfile: r.profile })}><Pencil /></Button> : null}
                </div></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title={`Edit ${edit?.id ?? ""}`} description="Edits create a new version; the previous value stays in the history and the register hash changes, which is recorded in every later experiment manifest.">
        {edit ? (
          <div className="space-y-3">
            <Field label={`Value (${edit.unit})`}><Input type="number" step="any" value={edit.newValue} onChange={(e) => setEdit({ ...edit, newValue: e.target.value })} /></Field>
            {edit.profile === "all" ? <Field label="Applies to"><Select value={edit.newProfile} onValueChange={(v) => setEdit({ ...edit, newProfile: v })} options={[{ value: "all", label: "both profiles" }, { value: profile, label: `${profile} profile only` }]} /></Field> : null}
            <Field label="Source type"><Select value={edit.newSourceType} onValueChange={(v) => setEdit({ ...edit, newSourceType: v })} options={Object.keys(SOURCE_LABEL).map((s) => ({ value: s, label: SOURCE_LABEL[s] }))} /></Field>
            <Field label="Source reference"><Input value={edit.newSourceId} onChange={(e) => setEdit({ ...edit, newSourceId: e.target.value })} /></Field>
            <Field label="Reason for the change (required)"><Textarea rows={3} value={edit.newNote} onChange={(e) => setEdit({ ...edit, newNote: e.target.value })} /></Field>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setEdit(null)}>Cancel</Button>
              <Button disabled={!edit.newNote.trim() || edit.newValue === "" || !Number.isFinite(Number(edit.newValue))} onClick={async () => {
                await api.put(`/api/register/${edit.id}`, { profile: edit.newProfile, value: Number(edit.newValue), note: edit.newNote, source_type: edit.newSourceType, source_id: edit.newSourceId || null });
                setEdit(null);
                qc.invalidateQueries({ queryKey: ["register"] });
              }}>Save new version</Button>
            </div>
          </div>
        ) : null}
      </Dialog>
      <RegisterHistory pid={hist} onClose={() => setHist(null)} />
    </div>
  );
}

function RegisterHistory({ pid, onClose }: { pid: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["register-history", pid], queryFn: () => api.get(`/api/register/history/${pid}`), enabled: !!pid });
  return (
    <Dialog open={!!pid} onOpenChange={(o) => !o && onClose()} title={`History of ${pid ?? ""}`} wide>
      {q.isLoading ? <Loading /> : (
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted"><th className="font-medium">Version</th><th className="font-medium">Profile</th><th className="font-medium">Value</th><th className="font-medium">Source</th><th className="font-medium">Note</th><th className="font-medium">Created</th><th className="font-medium">Active</th></tr></thead>
          <tbody>{(q.data ?? []).map((h: any) => <tr key={`${h.version}-${h.profile}`} className="border-t border-border/40"><td className="mono py-1">v{h.version}</td><td>{h.profile}</td><td className="mono">{fmt(h.value, 4)} {h.unit}</td><td><SourceBadge s={h.source_type} /></td><td className="max-w-80 text-muted">{h.note}</td><td className="mono text-[10px]">{String(h.created_at).slice(0, 19).replace("T", " ")}</td><td>{h.active ? "✓" : ""}</td></tr>)}</tbody>
        </table>
      )}
    </Dialog>
  );
}
