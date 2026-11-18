import { useMemo, useState } from "react";
import { Chart, baseAxis, useChartTheme } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/form";
import { fmt } from "@/lib/utils";

/** Twin versus plant: expected (twin) vs observed (sensor) vs true (plant, ground truth only in replay and
 * sandbox), residuals, CUSUM statistics, integrity status, freshness, physics cross-checks. */
export function TwinPanel({ history, integrity, nz = 3, groundTruth = true }: { history: any[]; integrity: any; nz?: number; groundTruth?: boolean }) {
  const c = useChartTheme();
  const [zone, setZone] = useState("1");
  const [signal, setSignal] = useState("lel");
  const zi = Number(zone) - 1;
  const t = history.map((s) => +(s.t / 60).toFixed(2));
  const series = useMemo(() => {
    if (signal === "lel") return [
      groundTruth ? { name: "Plant (ground truth)", data: history.map((s) => s.lel?.[zi]), color: c.danger } : null,
      { name: "Twin estimate", data: history.map((s) => s.lel_twin?.[zi]), color: c.accent, dashed: true },
      { name: "Analyser (observed)", data: history.map((s) => s.lel_meas?.[zi]), color: c.muted },
    ];
    if (signal === "flow") return [
      { name: "Transmitter (observed)", data: history.map((s) => s.Qfan_meas?.[zi]), color: c.muted },
      { name: "Twin estimate", data: history.map((s) => s.Qfan_twin?.[zi]), color: c.accent, dashed: true },
    ];
    if (signal === "loading") return [
      groundTruth ? { name: "Plant (ground truth)", data: history.map((s) => s.loading), color: c.danger } : null,
      { name: "Twin estimate", data: history.map((s) => s.loading_twin), color: c.accent, dashed: true },
      { name: "Beta gauge (observed)", data: history.map((s) => s.loading_meas), color: c.muted },
    ];
    return [
      groundTruth ? { name: "Plant (ground truth)", data: history.map((s) => s.mix_T), color: c.danger } : null,
      { name: "Twin estimate", data: history.map((s) => s.mix_T_twin), color: c.accent, dashed: true },
    ];
  }, [history, signal, zi, c, groundTruth]);
  const unit = { lel: "%LEL", flow: "m³/h", loading: "g/m²", mixT: "°C" }[signal];
  const opt = {
    animation: false,
    grid: { left: 46, right: 14, top: 28, bottom: 28 },
    legend: { top: 0, textStyle: { color: c.text, fontSize: 10 }, itemHeight: 8 },
    tooltip: { trigger: "axis", valueFormatter: (v: number) => (v == null ? "–" : `${v.toFixed(2)} ${unit}`) },
    xAxis: { type: "category", data: t, name: "min", ...baseAxis(c), splitLine: { show: false } },
    yAxis: { type: "value", name: unit, scale: true, ...baseAxis(c) },
    series: series.filter(Boolean).map((s: any) => ({ name: s.name, type: "line", showSymbol: false, data: s.data, lineStyle: { color: s.color, width: 1.6, type: s.dashed ? "dashed" : "solid" }, itemStyle: { color: s.color } })),
    markLine: undefined,
  };
  if (signal === "lel") (opt.series as any[]).push({ type: "line", markLine: { silent: true, symbol: "none", lineStyle: { color: c.warn, type: "dotted" }, data: [{ yAxis: 25, label: { formatter: "25 %LEL", color: c.warn, fontSize: 9 } }] }, data: [] });
  const cus = integrity?.cusum;
  const chans = cus ? Object.keys(cus.stats ?? {}) : [];
  const cusOpt = {
    animation: false,
    grid: { left: 70, right: 18, top: 6, bottom: 20 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    xAxis: { type: "value", ...baseAxis(c), name: "S / h" },
    yAxis: { type: "category", data: chans, ...baseAxis(c), axisLabel: { color: c.text, fontSize: 9 } },
    series: [{ type: "bar", data: chans.map((ch) => ({ value: +(cus.stats[ch] / Math.max(1e-9, cus.h[ch])).toFixed(3), itemStyle: { color: cus.alarms?.includes(ch) ? c.danger : cus.stats[ch] / cus.h[ch] > 0.6 ? c.warn : c.accent } })), barWidth: 7,
      markLine: { silent: true, symbol: "none", data: [{ xAxis: 1 }], lineStyle: { color: c.danger, type: "dashed" }, label: { show: false } } }],
  };
  const phys = integrity?.physics ?? {};
  return (
    <div className="grid grid-cols-12 gap-3">
      <div className="col-span-8 space-y-2">
        <div className="flex items-center gap-2">
          <Select value={signal} onValueChange={setSignal} className="w-56" options={[
            { value: "lel", label: "Zone vapour (%LEL)" }, { value: "flow", label: "Exhaust flow" }, { value: "loading", label: "Areal loading (QC)" }, { value: "mixT", label: "Slurry temperature" }]} />
          {(signal === "lel" || signal === "flow") && (
            <Select value={zone} onValueChange={setZone} className="w-28" options={Array.from({ length: nz }, (_, i) => ({ value: String(i + 1), label: `Zone ${i + 1}` }))} />
          )}
          {groundTruth ? <Badge tone="danger">ground truth shown (privileged, not visible to any defence)</Badge> : <Badge tone="muted">ground truth hidden</Badge>}
        </div>
        <Chart option={opt} height={250} />
      </div>
      <div className="col-span-4 space-y-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-semibold">Integrity</span>
          {integrity ? (integrity.ok ? <Badge tone="ok">✓ attested</Badge> : <Badge tone="danger">✕ {integrity.reason_codes?.join(", ")}</Badge>) : <Badge>–</Badge>}
          {integrity && !integrity.calibrated ? <Badge tone="warn">uncalibrated detector</Badge> : null}
        </div>
        <div className="grid grid-cols-2 gap-2 text-xs">
          <Gauge label="Freshness" value={integrity?.fresh?.age_s} limit={integrity?.fresh?.limit_s} unit="s" ok={integrity?.fresh?.ok} />
          <Gauge label="Channel" text={integrity?.channel?.ok ? "authenticated" : integrity?.channel?.detail ?? "–"} ok={integrity?.channel?.ok} />
          {(["massbal", "lel", "mixer", "calender"] as const).map((k) => (
            <Gauge key={k} label={{ massbal: "Dryer mass balance", lel: "Analyser vs twin", mixer: "Mixer energy", calender: "Calender thickness" }[k]}
              value={phys[k]?.value} limit={phys[k]?.tol} ok={phys[k]?.ok} na={!phys[k]?.applicable} abs />
          ))}
        </div>
        <p className="text-[11px] font-medium text-muted">CUSUM statistic over threshold, per channel</p>
        <Chart option={cusOpt} height={Math.max(120, chans.length * 13 + 30)} />
      </div>
    </div>
  );
}

function Gauge({ label, value, limit, unit, ok, text, na, abs }: { label: string; value?: number | null; limit?: number; unit?: string; ok?: boolean; text?: string; na?: boolean; abs?: boolean }) {
  const frac = value !== undefined && value !== null && limit ? Math.min(1, Math.abs(value) / limit) : 0;
  const tone = na ? "text-muted" : ok === false ? "text-danger" : frac > 0.7 ? "text-warn" : "text-ok";
  return (
    <div className="rounded-md border border-border bg-panel-2/60 p-2">
      <div className="flex items-center justify-between"><span className="text-muted">{label}</span><span className={tone}>{na ? "n/a" : ok === false ? "✕" : "✓"}</span></div>
      {text !== undefined ? <div className="mt-1 truncate text-[11px]">{text}</div> : (
        <>
          <div className="mono mt-1 text-sm">{na ? "–" : `${fmt(abs && value != null ? value : value, 3)}${unit ? " " + unit : ""}`}<span className="text-[10px] text-muted"> / {fmt(limit, 2)}</span></div>
          <div className="mt-1 h-1.5 overflow-hidden rounded bg-panel"><div className={`h-full ${ok === false ? "bg-danger" : frac > 0.7 ? "bg-warn" : "bg-ok"}`} style={{ width: `${frac * 100}%` }} /></div>
        </>
      )}
    </div>
  );
}
