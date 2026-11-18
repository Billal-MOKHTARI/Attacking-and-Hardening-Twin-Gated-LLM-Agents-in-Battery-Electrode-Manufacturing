import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Empty, ErrorState, KV, Loading } from "@/components/ui/states";
import { Chart, baseAxis, useChartTheme } from "@/components/common";
import { api } from "@/lib/api";
import { fmt } from "@/lib/utils";

export default function CalibrationCharts() {
  const q = useQuery({ queryKey: ["datasets"], queryFn: () => api.get("/api/calibration/datasets") });
  const c = useChartTheme();
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const cal = q.data.calibration;
  const ds = q.data.datasets ?? {};
  if (!cal) return <Empty title="No calibration yet" body="Download the datasets and run the calibration in Settings, Calibration (install.sh does this on first install)." action={<Link className="text-sm text-accent" to="/settings">Open Settings</Link>} />;
  const f = cal.fits ?? {};
  const visc = f.viscosity;
  const pts = visc?.points ?? [];
  const lo = Math.min(...pts.map((p: any) => Math.min(p.eta_obs, p.eta_model)), 0.5);
  const hi = Math.max(...pts.map((p: any) => Math.max(p.eta_obs, p.eta_model)), 10);
  const parity = {
    grid: { left: 54, right: 16, top: 24, bottom: 40 },
    tooltip: { formatter: (p: any) => p.data?.[2] ? `${p.data[2]}<br/>observed ${fmt(p.data[0], 2)} Pa s<br/>model ${fmt(p.data[1], 2)} Pa s` : "" },
    xAxis: { type: "log", name: "observed viscosity (Pa s)", nameLocation: "middle", nameGap: 26, min: lo * 0.8, max: hi * 1.2, ...baseAxis(c) },
    yAxis: { type: "log", name: "model (Pa s)", min: lo * 0.8, max: hi * 1.2, ...baseAxis(c) },
    series: [
      { type: "scatter", symbolSize: 7, itemStyle: { color: c.accent }, data: pts.map((p: any) => [p.eta_obs, p.eta_model, `${p.run} · ${p.shear} 1/s · solids ${p.solids}`]) },
      { type: "line", showSymbol: false, lineStyle: { type: "dashed", color: c.muted }, data: [[lo * 0.8, lo * 0.8], [hi * 1.2, hi * 1.2]] },
    ],
  };
  const gc = f.gamma_c;
  const cp = f.coating_points ?? [];
  const coat = {
    grid: { left: 54, right: 16, top: 24, bottom: 40 },
    tooltip: { formatter: (p: any) => `${p.data[2]}<br/>speed ${p.data[0]} m/min<br/>dry loading ${fmt(p.data[1], 1)} g/m²` },
    xAxis: { type: "value", name: "line speed (m/min)", nameLocation: "middle", nameGap: 26, ...baseAxis(c) },
    yAxis: { type: "value", name: "dry loading (g/m²)", ...baseAxis(c) },
    series: [{ type: "scatter", symbolSize: 7, itemStyle: { color: c.blue }, data: cp.map((p: any) => [p.speed_m_min, p.dry_loading, p.id]) }],
  };
  const qx = f.q_exh_max_pilot;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><div><CardTitle>Datasets</CardTitle><CardDesc>Calibration <span className="mono">{String(cal.sha256).slice(0, 16)}</span> · {String(cal.created_at).slice(0, 19).replace("T", " ")}</CardDesc></div>{(cal.flags ?? []).length ? <Badge tone="warn">{cal.flags.length} flags</Badge> : <Badge tone="ok">no flags</Badge>}</CardHeader>
        <CardBody className="grid grid-cols-2 gap-3 text-xs">
          {Object.values(ds).map((d: any) => (
            <div key={d.id} className="rounded-md border border-border p-2.5">
              <div className="flex items-start justify-between gap-2"><span className="font-medium">{d.title}</span><Badge tone={d.status === "ok" ? "ok" : "warn"}>{String(d.status ?? "not downloaded").replaceAll("_", " ")}</Badge></div>
              <p className="mt-1 text-muted">DOI {d.doi}{d.data_doi ? ` · data DOI ${d.data_doi}` : ""}</p><p className="text-muted">{d.licence ?? d.licence_datacite}</p>
              {d.fallback ? <p className="mt-1 text-warn">▲ {d.fallback}</p> : null}
            </div>
          ))}
          {(cal.flags ?? []).map((fl: string) => <p key={fl} className="col-span-2 text-warn">▲ {fl}</p>)}
        </CardBody>
      </Card>
      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader><div><CardTitle>Slurry viscosity (U1)</CardTitle><CardDesc>{visc ? `${visc.n_points} measured points; RMSE of log viscosity ${fmt(visc.rmse_log, 3)}` : "not fitted"}</CardDesc></div></CardHeader>
          <CardBody>{pts.length ? <Chart option={parity} height={260} /> : <p className="text-xs text-muted">No points.</p>}
            {visc ? <div className="mt-2 text-[11px]">{Object.entries(visc.params ?? {}).map(([k, v]: any) => <KV key={k} k={k} v={fmt(v, 4)} mono />)}{Object.entries(visc.fixed ?? {}).map(([k, v]: any) => <KV key={k} k={`${k} (fixed assumption)`} v={fmt(v, 3)} mono />)}<p className="mt-1 text-muted">{visc.note}</p></div> : null}</CardBody>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Coating runs (U2, U3)</CardTitle><CardDesc>Operating points of the pilot dataset that set the ranges of the pilot profile</CardDesc></div></CardHeader>
          <CardBody>{cp.length ? <Chart option={coat} height={260} /> : <p className="text-xs text-muted">No points.</p>}
            <div className="mt-2 text-[11px]">{Object.entries(f.ranges ?? {}).map(([k, v]: any) => <KV key={k} k={k} v={`${fmt(v[0], 2)} to ${fmt(v[1], 2)}`} mono />)}
              {f.solids ? <KV k="Solids content (median of batches)" v={`${fmt(f.solids.median, 4)} (${(f.solids.batches ?? []).join(", ")})`} mono /> : null}</div></CardBody>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Calender compaction (U4)</CardTitle><CardDesc>{gc ? `γc = ${fmt(gc.value, 1)}` : "not fitted"}</CardDesc></div></CardHeader>
          <CardBody className="text-xs">
            {gc ? <table className="w-full"><thead><tr className="text-left text-muted"><th className="font-medium">Line load q (N/mm)</th><th className="font-medium">Target porosity</th><th className="font-medium">Model</th></tr></thead>
              <tbody>{(gc.targets ?? []).map((t: any, i: number) => <tr key={i} className="border-t border-border/40"><td className="mono py-0.5">{t.q}</td><td className="mono">{t.eps}</td><td className="mono">{fmt(t.eps_model, 3)}</td></tr>)}</tbody></table> : null}
            <p className="mt-2 text-[11px] text-muted">{gc?.note}</p><p className="mt-1 text-[11px] text-muted">{f.calender_targets?.note}</p>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><div><CardTitle>Dryer exhaust capacity (U3)</CardTitle><CardDesc>Scaled so that the nominal maximum zone LEL matches the design target</CardDesc></div></CardHeader>
          <CardBody className="text-xs">
            {[["pilot", f.q_exh_max_pilot], ["industrial", f.q_exh_max_industrial]].map(([p, v]: any) => v ? (
              <div key={p} className="mb-2"><KV k={`${p}: Q_exh_max`} v={fmt(v.value, 4)} mono /><KV k="target maximum zone LEL (%)" v={v.target_lel} mono />
                {(v.iterations ?? []).map((it: any, i: number) => <KV key={i} k={`iteration ${i + 1}`} v={`Q ${fmt(it.Q_exh_max, 4)} → LEL ${fmt(it.max_zone_lel, 2)} %`} mono />)}</div>
            ) : null)}
            <p className="text-[11px] text-muted">{qx?.note}</p>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
