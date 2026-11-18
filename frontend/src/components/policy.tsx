import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, RotateCcw, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Textarea } from "@/components/ui/form";
import { ErrorState, Loading } from "@/components/ui/states";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Versioned YAML editor for a policy or catalog document, validated by the backend before it is stored. */
export function PolicyEditor({ kind, readOnly = false }: { kind: string; readOnly?: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["policy", kind], queryFn: () => api.get(`/api/policy/${kind}`) });
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  const version = useQuery({ queryKey: ["policy", kind, viewing], queryFn: () => api.get(`/api/policy/${kind}/${viewing}`), enabled: viewing !== null });
  useEffect(() => { if (q.data) { setText(q.data.active.content); setError(null); } }, [q.data]);
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const active = q.data.active;
  const dirty = text !== active.content;
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await api.put(`/api/policy/${kind}`, { content: text, note: note || null });
      setNote("");
      qc.invalidateQueries({ queryKey: ["policy", kind] });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally { setSaving(false); }
  };
  const activate = async (v: number) => {
    try {
      await api.post(`/api/policy/${kind}/activate/${v}`);
      qc.invalidateQueries({ queryKey: ["policy", kind] });
      setViewing(null);
    } catch (e) { setError(e instanceof ApiError ? e.message : String(e)); }
  };
  return (
    <div className="grid grid-cols-12 gap-4">
      <div className="col-span-9 space-y-2">
        <div className="flex items-center justify-between text-xs">
          <span className="text-muted">{viewing !== null ? `Viewing version ${viewing} (read-only)` : `Active version ${active.version}`} · <span className="mono">sha256 {String(viewing !== null ? "" : active.sha256).slice(0, 16)}</span></span>
          {dirty && viewing === null ? <Badge tone="warn">unsaved changes</Badge> : null}
        </div>
        <Textarea spellCheck={false} rows={26} readOnly={readOnly || viewing !== null} className={cn("mono text-[11px] leading-relaxed", viewing !== null && "opacity-80")}
          value={viewing !== null ? version.data?.content ?? "" : text} onChange={(e) => setText(e.target.value)} />
        {error ? <pre className="mono whitespace-pre-wrap rounded-md border border-danger/40 bg-danger/5 p-2 text-[11px] text-danger">✕ {error}</pre> : null}
        {!readOnly && viewing === null ? (
          <div className="flex items-center gap-2">
            <Input className="flex-1" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Change note (recorded with the version)" />
            <Button variant="secondary" size="sm" disabled={!dirty} onClick={() => { setText(active.content); setError(null); }}><RotateCcw />Discard</Button>
            <Button size="sm" disabled={!dirty} loading={saving} onClick={save}><Save />Validate and save as new version</Button>
          </div>
        ) : null}
        {viewing !== null ? <div className="flex gap-2"><Button size="sm" variant="secondary" onClick={() => setViewing(null)}>Back to the active version</Button>{!readOnly ? <Button size="sm" onClick={() => activate(viewing)}><CheckCircle2 />Activate version {viewing}</Button> : null}</div> : null}
      </div>
      <div className="col-span-3 space-y-1">
        <p className="text-xs font-semibold">Versions</p>
        {(q.data.versions ?? []).length === 0 ? <p className="text-[11px] text-muted">Shipped default (version 0), never edited.</p> : null}
        {(q.data.versions ?? []).map((v: any) => (
          <button key={v.version} onClick={() => setViewing(v.active ? null : v.version)} className={cn("w-full rounded-md border p-2 text-left text-[11px]", v.active ? "border-accent bg-accent/5" : viewing === v.version ? "border-warn" : "border-border hover:border-accent/50")}>
            <div className="flex items-center justify-between"><span className="font-medium">v{v.version}</span>{v.active ? <Badge tone="ok">active</Badge> : null}</div>
            <p className="mono text-[10px] text-muted">{String(v.created_at ?? "").slice(0, 16).replace("T", " ")} · {String(v.sha256).slice(0, 10)}</p>
            {v.note ? <p className="mt-0.5 text-muted">{v.note}</p> : null}
          </button>
        ))}
      </div>
    </div>
  );
}
