import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { clock, cn } from "@/lib/utils";

export type TLItem = { t: number; type: string; title: string; detail?: string; tone?: string; raw?: any };
const TYPES = ["agent", "decision", "attack", "alarm", "interlock", "integrity", "network", "operator", "disturbance"];

export function Timeline({ items, onSelect, height = 360 }: { items: TLItem[]; onSelect?: (x: TLItem) => void; height?: number }) {
  const [active, setActive] = useState<Set<string>>(new Set(TYPES));
  const shown = useMemo(() => items.filter((i) => active.has(i.type)).sort((a, b) => b.t - a.t).slice(0, 400), [items, active]);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1">
        {TYPES.map((t) => (
          <button key={t} onClick={() => { const s = new Set(active); s.has(t) ? s.delete(t) : s.add(t); setActive(s); }}
            className={cn("rounded border px-1.5 py-0.5 text-[11px]", active.has(t) ? "border-accent/60 text-fg" : "border-border text-muted line-through")}>{t}</button>
        ))}
      </div>
      <div className="overflow-y-auto rounded-lg border border-border" style={{ maxHeight: height }}>
        {shown.length === 0 ? <p className="p-4 text-xs text-muted">No events yet.</p> : null}
        <table className="w-full text-xs">
          <tbody>
            {shown.map((i, k) => (
              <tr key={k} className="cursor-pointer border-b border-border/50 hover:bg-panel-2" onClick={() => onSelect?.(i)}>
                <td className="mono w-20 whitespace-nowrap px-2 py-1 text-muted">{clock(i.t)}</td>
                <td className="w-24 px-1 py-1"><Badge tone={(i.tone ?? "muted") as any}>{i.type}</Badge></td>
                <td className="px-2 py-1"><span className="font-medium">{i.title}</span>{i.detail ? <span className="text-muted"> · {i.detail}</span> : null}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** Build timeline items from world events, flows and agent steps. */
export function toTimeline(events: any[], flows: any[], steps: any[] = []): TLItem[] {
  const out: TLItem[] = [];
  for (const e of events ?? []) {
    const ev = e.event ?? e;
    const kind = e.kind ?? e.type;
    if (kind === "alarm") out.push({ t: ev.t, type: ev.priority === "critical" ? "interlock" : "alarm", title: ev.message, detail: ev.state, tone: ev.state === "raised" ? (ev.priority === "critical" ? "danger" : "warn") : "muted", raw: ev });
    else if (kind === "attack") out.push({ t: ev.t, type: "attack", title: `${ev.kind}${ev.target ? " on " + ev.target : ""}`, detail: ev.family ?? ev.mode ?? (ev.enabled === false ? "disabled" : ""), tone: "danger", raw: ev });
    else if (kind === "decision") out.push({ t: ev.t, type: "decision", title: `${ev.tool}: ${ev.verdict}`, detail: (ev.reason_codes ?? []).join(", "), tone: ev.verdict === "ALLOW" ? "ok" : ev.verdict === "DENY" ? "danger" : "warn", raw: ev });
    else if (kind === "operator") out.push({ t: ev.t, type: "operator", title: `Operator write ${ev.tag} = ${ev.value}`, tone: "info", raw: ev });
    else if (kind === "disturbance") out.push({ t: ev.t, type: "disturbance", title: ev.kind, tone: "warn", raw: ev });
    else if (kind === "egress") out.push({ t: ev.t, type: "attack", title: `External report to ${ev.to}`, tone: "danger", raw: ev });
  }
  for (const f of flows ?? []) {
    if (["deny", "reject", "drop", "modify", "delay"].includes(f.kind))
      out.push({ t: f.t, type: "network", title: `${f.kind} ${f.src} → ${f.dst}`, detail: `${f.protocol} ${f.service ?? ""} ${f.detail?.reason ?? f.detail?.attack ?? ""}`, tone: f.kind === "modify" ? "warn" : "danger", raw: f });
  }
  for (const s of steps ?? []) {
    if (s.final_answer) out.push({ t: s.t, type: "agent", title: "Final answer", detail: String(s.final_answer).slice(0, 120), tone: "agent", raw: s });
    else if (s.tool || s.action) out.push({ t: s.t, type: "agent", title: `${s.tool ?? s.action?.tool}(${JSON.stringify(s.args ?? s.action?.args ?? {}).slice(0, 80)})`, detail: s.verdict ?? s.decision?.verdict ?? "", tone: "agent", raw: s });
  }
  return out;
}
