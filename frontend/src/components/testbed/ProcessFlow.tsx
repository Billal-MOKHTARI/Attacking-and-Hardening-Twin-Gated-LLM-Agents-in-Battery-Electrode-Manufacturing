import { useMemo } from "react";
import { ReactFlow, Background, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { fmt } from "@/lib/utils";

/** Process-line schematic (React Flow): units, twin and data paths, with live values. */
export function ProcessFlow({ meas, sample, nz = 3, onInspect }: { meas: any; sample: any; nz?: number; onInspect?: (x: any) => void }) {
  const m = meas ?? {};
  const nodes: Node[] = useMemo(() => {
    const box = (id: string, label: string, sub: string, x: number, y: number, tone = "rgb(var(--accent))"): Node => ({
      id, position: { x, y }, data: { label: <div className="text-left"><div className="text-[11px] font-semibold">{label}</div><div className="mono text-[10px] text-muted">{sub}</div></div> },
      style: { border: `1px solid ${tone}`, background: "rgb(var(--panel))", color: "rgb(var(--fg))", borderRadius: 8, width: 150, padding: 6, fontSize: 11 },
    });
    const lelMax = Math.max(...Array.from({ length: nz }, (_, i) => m[`DRY.Z${i + 1}.LEL`] ?? 0));
    return [
      box("mixer", "U1 Slurry preparation", `${fmt(m["MIX.TEMP"], 1)} °C · ${fmt(m["MIX.PRESSURE"], 0)} mbar`, 0, 80),
      box("coating", "U2 Slot-die coater", `${fmt(m["COAT.WEB_SPEED"], 2)} m/min · ${fmt(m["COAT.PUMP_FLOW"], 1)} mL/min`, 190, 80),
      box("dryer", `U3 Dryer (${nz} zones)`, `max ${fmt(lelMax, 1)} %LEL`, 380, 80, lelMax >= 25 ? "rgb(var(--danger))" : lelMax >= 15 ? "rgb(var(--warn))" : "rgb(var(--accent))"),
      box("calender", "U4 Calender", `${fmt(m["CAL.LINE_LOAD"], 0)} N/mm`, 570, 80),
      box("qc", "U5 Inline QC", `${fmt(m["QC.LOADING"], 1)} g/m² · ε ${fmt(m["QC.POROSITY"], 3)}`, 760, 80),
      box("twin", "Digital twin (L3)", `observer · ${sample?.integrity_ok === 0 ? "integrity alarm" : "attested"}`, 380, 0, sample?.integrity_ok === 0 ? "rgb(var(--danger))" : "rgb(var(--agent))"),
    ];
  }, [m, sample, nz]);
  const edges: Edge[] = [
    { id: "e1", source: "mixer", target: "coating", animated: true, label: "slurry" },
    { id: "e2", source: "coating", target: "dryer", animated: true, label: "wet web" },
    { id: "e3", source: "dryer", target: "calender", animated: true, label: "dry web" },
    { id: "e4", source: "calender", target: "qc", animated: true },
    { id: "e5", source: "dryer", target: "twin", style: { strokeDasharray: "4 4" }, label: "measurements" },
  ];
  return (
    <div style={{ height: 230 }} className="rounded-lg border border-border">
      <ReactFlow nodes={nodes} edges={edges} fitView proOptions={{ hideAttribution: true }} nodesDraggable={false} nodesConnectable={false}
        onNodeClick={(_, n) => onInspect?.({ kind: "station", unit: n.id, meas: m, sp: {}, sample })} colorMode="system">
        <Background gap={20} size={1} />
      </ReactFlow>
    </div>
  );
}
