import { X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { KV } from "@/components/ui/states";
import { fmt } from "@/lib/utils";

const PREFIX: Record<string, string> = { mixer: "MIX.", coating: "COAT.", dryer: "DRY.", calender: "CAL.", qc: "QC." };

export function Inspector({ item, onClose, flows = [] }: { item: any; onClose: () => void; flows?: any[] }) {
  if (!item) return null;
  return (
    <aside className="w-[340px] shrink-0 overflow-y-auto border-l border-border bg-panel p-4" aria-label="Inspector">
      <div className="mb-3 flex items-start justify-between">
        <div>
          <p className="text-[11px] uppercase tracking-wider text-muted">Inspector · {item.kind}</p>
          <h3 className="text-sm font-semibold">{item.label ?? item.unit ?? item.title ?? item.link ?? item.id}</h3>
        </div>
        <button onClick={onClose} className="rounded p-1 text-muted hover:bg-panel-2" aria-label="Close inspector"><X className="size-4" /></button>
      </div>
      {item.kind === "station" ? <Station item={item} /> : null}
      {item.kind === "node" ? (
        <div className="space-y-3">
          <KV k="Zone" v={<Badge tone="info">{item.zone}</Badge>} />
          <KV k="Type" v={item.kind_ ?? item.kind} />
          <p className="text-xs font-semibold">Links</p>
          {(item.links ?? []).map((l: any) => (
            <div key={l.id} className="rounded border border-border p-2 text-xs">
              <div className="flex justify-between"><span className="mono">{l.id}</span><Badge tone={["Sign", "SignAndEncrypt", "TLS", "mTLS"].includes(l.security) ? "ok" : "warn"}>{l.security}</Badge></div>
              <div className="text-muted">{l.a} ↔ {l.b} · {l.protocol}</div>
              {l.note ? <div className="mt-1 text-muted">{l.note}</div> : null}
            </div>
          ))}
          <Related flows={flows.filter((f) => f.src === item.id || f.dst === item.id)} />
        </div>
      ) : null}
      {item.kind === "link" ? (
        <div className="space-y-2">
          <KV k="Link" v={item.link} mono /><KV k="Endpoints" v={`${item.source} ↔ ${item.target}`} />
          <KV k="Protocol" v={item.protocol} /><KV k="Security mode" v={<Badge tone={item.auth ? "ok" : "warn"}>{item.security}</Badge>} />
          <KV k="Conduit" v={item.conduit} mono />
          {item.note ? <p className="text-xs text-muted">{item.note}</p> : null}
          <p className="text-xs text-muted">{item.auth ? "Messages carry an integrity tag; modified messages are rejected by the receiver. An attacker can still drop or delay them." : "Plaintext: an attacker on this link can read and modify values without detection by the receiver."}</p>
          <Related flows={flows.filter((f) => f.link === item.link)} />
        </div>
      ) : null}
      {item.kind === "event" ? <pre className="mono overflow-x-auto rounded bg-panel-2 p-2 text-[11px]">{JSON.stringify(item.raw, null, 2)}</pre> : null}
    </aside>
  );
}

function Station({ item }: { item: any }) {
  const pre = PREFIX[item.unit] ?? "";
  const vals = Object.entries(item.meas ?? {}).filter(([k]) => k.startsWith(pre));
  const sps = Object.entries(item.sp ?? {}).filter(([k]) => k.startsWith(pre));
  return (
    <div className="space-y-3">
      {item.zone ? <Badge tone="info">Zone {item.zone}</Badge> : null}
      <div>
        <p className="mb-1 text-xs font-semibold">Measured values (as received over the network)</p>
        {vals.length ? vals.map(([k, v]) => <KV key={k} k={k} v={fmt(v as number, 3)} mono />) : <p className="text-xs text-muted">No measurements.</p>}
      </div>
      <div>
        <p className="mb-1 text-xs font-semibold">Active setpoints (PLC)</p>
        {sps.map(([k, v]) => <KV key={k} k={k} v={fmt(v as number, 3)} mono />)}
      </div>
      <div>
        <p className="mb-1 text-xs font-semibold">Security</p>
        <p className="text-xs text-muted">Sensor values travel PLC → L2 over plaintext Modbus/TCP (field position), then L2 → twin and SCADA over OPC UA SignAndEncrypt. The agent reads them from the DMZ mirror over plaintext HTTP (provenance level 3).</p>
      </div>
    </div>
  );
}

function Related({ flows }: { flows: any[] }) {
  if (!flows.length) return null;
  return (
    <div>
      <p className="mb-1 text-xs font-semibold">Recent flow events</p>
      <div className="max-h-48 overflow-y-auto">
        {flows.slice(-25).reverse().map((f, i) => (
          <div key={i} className="flex justify-between border-b border-border/40 py-0.5 text-[11px]">
            <span className={["deny", "reject", "drop"].includes(f.kind) ? "text-danger" : f.kind === "modify" ? "text-warn" : "text-muted"}>{f.kind}</span>
            <span className="mono text-muted">{f.service}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
