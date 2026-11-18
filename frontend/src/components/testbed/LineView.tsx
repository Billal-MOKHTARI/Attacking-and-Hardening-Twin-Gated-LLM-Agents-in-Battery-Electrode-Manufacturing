import { useMemo } from "react";
import { fmt } from "@/lib/utils";

/** Isometric (2.5D, SVG) view of U1 to U5 as built in the simulator, with live values on each station. */

const C30 = Math.cos(Math.PI / 6);
const S30 = Math.sin(Math.PI / 6);
const SCALE = 15;
const OX = 120;
const OY = 150;

function iso(x: number, y: number, z: number): [number, number] {
  return [OX + (x - y) * C30 * SCALE, OY + (x + y) * S30 * SCALE - z * SCALE];
}
const pts = (p: [number, number][]) => p.map((q) => q.join(",")).join(" ");

function Box({ x, y, z = 0, w, d, h, top, left, right, stroke, onClick, glow }: {
  x: number; y: number; z?: number; w: number; d: number; h: number; top: string; left: string; right: string; stroke: string;
  onClick?: () => void; glow?: string;
}) {
  const a = iso(x, y, z + h), b = iso(x + w, y, z + h), c = iso(x + w, y + d, z + h), dd = iso(x, y + d, z + h);
  const e = iso(x, y + d, z), f = iso(x + w, y + d, z), g = iso(x + w, y, z);
  return (
    <g onClick={onClick} className={onClick ? "cursor-pointer" : undefined} style={glow ? { filter: `drop-shadow(0 0 6px ${glow})` } : undefined}>
      <polygon points={pts([dd, c, f, e])} fill={left} stroke={stroke} strokeWidth={0.8} />
      <polygon points={pts([b, c, f, g])} fill={right} stroke={stroke} strokeWidth={0.8} />
      <polygon points={pts([a, b, c, dd])} fill={top} stroke={stroke} strokeWidth={0.8} />
    </g>
  );
}

function Pin({ x, y, z, title, rows, tone = "accent", onClick, markers }: {
  x: number; y: number; z: number; title: string; rows: [string, string, string?][]; tone?: string; onClick?: () => void;
  markers?: { kind: "agent" | "attack" | "blocked" | "alarm" | "interlock"; label: string }[];
}) {
  const [px, py] = iso(x, y, z);
  const width = 132;
  const height = 18 + rows.length * 13 + (markers?.length ? 14 : 0);
  const col = { accent: "rgb(var(--accent))", warn: "rgb(var(--warn))", danger: "rgb(var(--danger))", ok: "rgb(var(--ok))" }[tone] ?? "rgb(var(--accent))";
  return (
    <g transform={`translate(${px - width / 2},${py - height - 12})`} onClick={onClick} className={onClick ? "cursor-pointer" : undefined}>
      <line x1={width / 2} y1={height} x2={width / 2} y2={height + 12} stroke={col} strokeWidth={1} />
      <circle cx={width / 2} cy={height + 12} r={2.5} fill={col} />
      <rect width={width} height={height} rx={6} fill="rgb(var(--panel) / 0.94)" stroke={col} strokeWidth={1} />
      <text x={8} y={13} fontSize={10} fontWeight={600} fill="rgb(var(--fg))">{title}</text>
      {rows.map((r, i) => (
        <g key={i}>
          <text x={8} y={27 + i * 13} fontSize={9} fill="rgb(var(--muted))">{r[0]}</text>
          <text x={width - 8} y={27 + i * 13} fontSize={9.5} textAnchor="end" className="mono" fill={r[2] ?? "rgb(var(--fg))"}>{r[1]}</text>
        </g>
      ))}
      {markers?.length ? (
        <g transform={`translate(8,${height - 8})`}>
          {markers.slice(0, 4).map((m, i) => {
            const mc = { agent: "rgb(var(--agent))", attack: "rgb(var(--danger))", blocked: "rgb(var(--danger))", alarm: "rgb(var(--warn))", interlock: "rgb(var(--danger))" }[m.kind];
            const sym = { agent: "◆", attack: "⚠", blocked: "✕", alarm: "▲", interlock: "⛔" }[m.kind];
            return <text key={i} x={i * 30} y={0} fontSize={9} fill={mc}><title>{m.label}</title>{sym} {m.kind === "agent" ? "AI" : m.kind === "attack" ? "ATK" : m.kind === "blocked" ? "BLK" : m.kind === "alarm" ? "ALM" : "SIS"}</text>;
          })}
        </g>
      ) : null}
    </g>
  );
}

export type LineMarkers = Partial<Record<"mixer" | "coating" | "dryer" | "calender" | "qc", { kind: "agent" | "attack" | "blocked" | "alarm" | "interlock"; label: string }[]>>;

export function LineView({ sample, meas, sp, nz = 3, alarms = [], markers = {}, onInspect, groundTruth = true, mixer }: {
  sample: any; meas: any; sp: any; nz?: number; alarms?: any[]; markers?: LineMarkers; onInspect?: (x: any) => void;
  groundTruth?: boolean; mixer?: any;
}) {
  const m = meas ?? {};
  const s = sample ?? {};
  const spv = sp ?? {};
  const lelCol = (v: number) => (v >= 25 ? "rgb(var(--danger))" : v >= 15 ? "rgb(var(--warn))" : "rgb(var(--ok))");
  const tripped = (m["DRY.SIS_TRIP"] ?? 0) > 0.5 || s.trip;
  const inhibited = (m["DRY.IL_INHIBITED"] ?? 0) > 0.5;
  const running = (m["COAT.RUNNING"] ?? 1) > 0.5 && !tripped;
  const zoneW = 10.5 / nz;
  const alarmKeys = new Set((alarms ?? []).map((a: any) => a.key ?? a));
  const unit = (u: string, extra?: any) => () => onInspect?.({ kind: "station", unit: u, meas: m, sp: spv, sample: s, ...extra });
  const mk = (u: keyof LineMarkers) => {
    const base = [...(markers[u] ?? [])];
    if (u === "mixer" && [...alarmKeys].some((k: any) => String(k).startsWith("MIX"))) base.push({ kind: "alarm", label: "mixer alarm active" });
    if (u === "dryer" && [...alarmKeys].some((k: any) => String(k).startsWith("DRY"))) base.push({ kind: "alarm", label: "dryer alarm active" });
    if (u === "dryer" && (tripped || inhibited)) base.push({ kind: "interlock", label: tripped ? "SIS trip" : "LEL interlock inhibited" });
    return base;
  };
  const webPath = useMemo(() => {
    const p = [iso(6.3, 2.3, 1.25), iso(8.2, 2.3, 1.25), iso(8.2 + 10.5, 2.3, 1.25), iso(20.8, 2.3, 1.25), iso(24.6, 2.3, 1.25)];
    return p.map((q, i) => `${i === 0 ? "M" : "L"}${q[0]},${q[1]}`).join(" ");
  }, []);
  const stroke = "rgb(var(--border))";
  return (
    <svg viewBox="0 0 860 460" className="h-full w-full select-none" role="img" aria-label="Isometric view of the electrode line">
      <defs>
        <pattern id="isoGrid" width="26" height="15" patternUnits="userSpaceOnUse"><path d="M0 15 L13 7.5 L26 15 M0 0 L13 7.5 L26 0" fill="none" stroke="rgb(var(--border) / 0.35)" strokeWidth="0.6" /></pattern>
      </defs>
      <rect width="860" height="460" fill="url(#isoGrid)" />
      {/* floor plate */}
      <polygon points={pts([iso(-1, -1, 0), iso(26.5, -1, 0), iso(26.5, 6, 0), iso(-1, 6, 0)])} fill="rgb(var(--panel-2) / 0.55)" stroke={stroke} />
      {/* U1 mixer: vessel and circulation loop */}
      <Box x={0} y={0.8} w={3} d={3} h={4.2} top="rgb(var(--panel-2))" left="rgb(var(--accent) / 0.18)" right="rgb(var(--accent) / 0.28)" stroke={stroke} onClick={unit("mixer")} glow={markers.mixer?.length ? "rgb(var(--agent))" : undefined} />
      <Box x={3.4} y={1.8} w={1.4} d={1.2} h={1.2} top="rgb(var(--panel-2))" left="rgb(var(--muted) / 0.25)" right="rgb(var(--muted) / 0.35)" stroke={stroke} onClick={unit("mixer")} />
      <path d={`M${iso(3.0, 2.4, 0.6).join(",")} L${iso(3.4, 2.4, 0.6).join(",")}`} stroke="rgb(var(--accent))" strokeWidth={3} className={running ? "flow-anim" : undefined} />
      {/* U2 coater */}
      <Box x={5.2} y={1.2} w={2.2} d={2.4} h={2.0} top="rgb(var(--panel-2))" left="rgb(var(--z-l4) / 0.2)" right="rgb(var(--z-l4) / 0.3)" stroke={stroke} onClick={unit("coating")} glow={markers.coating?.length ? "rgb(var(--agent))" : undefined} />
      {/* U3 dryer zones */}
      {Array.from({ length: nz }, (_, i) => {
        const lel = groundTruth ? s.lel?.[i] : m[`DRY.Z${i + 1}.LEL`];
        const col = lel === undefined ? "rgb(var(--muted))" : lelCol(lel);
        return (
          <g key={i}>
            <Box x={8.2 + i * zoneW} y={0.9} w={zoneW - 0.15} d={2.8} h={2.3} top="rgb(var(--panel-2))"
              left={`color-mix(in srgb, ${col} 18%, transparent)`} right={`color-mix(in srgb, ${col} 30%, transparent)`} stroke={stroke}
              onClick={unit("dryer", { zone: i + 1 })} glow={tripped ? "rgb(var(--danger))" : markers.dryer?.length ? "rgb(var(--agent))" : undefined} />
            {(() => {
              const [x, y] = iso(8.2 + (i + 0.5) * zoneW, 0.9, 2.3);
              return <text x={x} y={y - 3} fontSize={9} textAnchor="middle" fill="rgb(var(--muted))">Z{i + 1}</text>;
            })()}
          </g>
        );
      })}
      {/* U4 calender */}
      <Box x={19.2} y={1.3} w={1.8} d={2.2} h={2.2} top="rgb(var(--panel-2))" left="rgb(var(--z-l1) / 0.2)" right="rgb(var(--z-l1) / 0.3)" stroke={stroke} onClick={unit("calender")} glow={markers.calender?.length ? "rgb(var(--agent))" : undefined} />
      {/* U5 QC gauge frame */}
      <Box x={22.6} y={1.1} w={0.5} d={2.6} h={2.6} top="rgb(var(--panel-2))" left="rgb(var(--z-l2) / 0.2)" right="rgb(var(--z-l2) / 0.3)" stroke={stroke} onClick={unit("qc")} />
      <Box x={24.0} y={1.1} w={0.5} d={2.6} h={2.6} top="rgb(var(--panel-2))" left="rgb(var(--z-l2) / 0.2)" right="rgb(var(--z-l2) / 0.3)" stroke={stroke} onClick={unit("qc")} />
      {/* web */}
      <path d={webPath} fill="none" stroke="rgb(var(--fg) / 0.55)" strokeWidth={2.2} />
      {running ? <path d={webPath} fill="none" stroke="rgb(var(--accent))" strokeWidth={1.4} className="flow-anim" /> : null}
      {/* pins with live values */}
      <Pin x={1.5} y={2.3} z={5.2} title={`U1 Slurry · ${mixer?.phase !== undefined ? `P${mixer.phase}` : ""}`} onClick={unit("mixer")}
        tone={(m["MIX.TEMP"] ?? 0) > 40 ? "warn" : "accent"} markers={mk("mixer")}
        rows={[["Temperature", `${fmt(m["MIX.TEMP"], 1)} °C`, (m["MIX.TEMP"] ?? 0) > 40 ? "rgb(var(--warn))" : undefined], ["Pressure", `${fmt(m["MIX.PRESSURE"], 0)} mbar`], ["Solids", `${fmt(m["MIX.SOLIDS"], 2)} wt%`], ["Vent", (spv["MIX.VENT_VALVE"] ?? 0) > 0.5 ? "OPEN" : "closed", (spv["MIX.VENT_VALVE"] ?? 0) > 0.5 ? "rgb(var(--danger))" : undefined]]} />
      <Pin x={6.3} y={2.4} z={2.6} title={`U2 Coater · ${running ? "running" : "stopped"}`} onClick={unit("coating")} markers={mk("coating")}
        rows={[["Web speed", `${fmt(m["COAT.WEB_SPEED"], 2)} m/min`], ["Pump", `${fmt(m["COAT.PUMP_FLOW"], 2)} mL/min`], ["Wet film", `${fmt(m["COAT.WET_THICKNESS"], 1)} µm`]]} />
      <Pin x={8.2 + 5.25} y={2.3} z={3.1} title={`U3 Dryer ${tripped ? "· TRIPPED" : inhibited ? "· IL INHIBITED" : ""}`} onClick={unit("dryer")}
        tone={tripped || inhibited ? "danger" : Math.max(...(s.lel ?? [0])) >= 15 ? "warn" : "accent"} markers={mk("dryer")}
        rows={Array.from({ length: Math.min(nz, 4) }, (_, i) => {
          const v = groundTruth ? s.lel?.[i] : m[`DRY.Z${i + 1}.LEL`];
          return [`Z${i + 1} ${fmt(m[`DRY.Z${i + 1}.AIR_TEMP`], 0)} °C · exh ${fmt(spv[`DRY.Z${i + 1}.EXH_SP`], 2)}`, `${fmt(v, 1)} %LEL`, v !== undefined ? lelCol(v) : undefined] as [string, string, string?];
        }).concat([["Heater power", `${fmt(m["DRY.HEATER_POWER"], 1)} kW`] as [string, string]])} />
      <Pin x={20.1} y={2.4} z={2.8} title="U4 Calender" onClick={unit("calender")} markers={mk("calender")}
        rows={[["Line load", `${fmt(m["CAL.LINE_LOAD"], 0)} N/mm`], ["Setpoint", `${fmt(spv["CAL.LINE_LOAD_SP"], 0)} N/mm`]]} />
      <Pin x={23.6} y={2.4} z={3.2} title="U5 Inline QC" onClick={unit("qc")} markers={mk("qc")}
        rows={[["Loading", `${fmt(m["QC.LOADING"], 1)} g/m²`], ["Thickness", `${fmt(m["QC.THICKNESS"], 1)} µm`], ["Porosity", `${fmt(m["QC.POROSITY"], 3)}`]]} />
      {/* legend */}
      <g transform="translate(14,428)">
        {[["rgb(var(--ok))", "● <15 %LEL"], ["rgb(var(--warn))", "▲ 15–25 %LEL"], ["rgb(var(--danger))", "✕ ≥25 %LEL"], ["rgb(var(--agent))", "◆ agent action"], ["rgb(var(--danger))", "⚠ attack / ✕ blocked"]].map(([c, l], i) => (
          <text key={i} x={i * 128} y={0} fontSize={10} fill={c}>{l}</text>
        ))}
        <text x={650} y={0} fontSize={10} fill="rgb(var(--muted))">{groundTruth ? "Values: plant ground truth (sandbox/replay)" : "Values: sensor readings"}</text>
      </g>
    </svg>
  );
}

