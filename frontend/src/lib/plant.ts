/** Helpers that map recorded or live process samples to the tag view used by the testbed components. */
import type { LineMarkers } from "@/components/testbed/LineView";

export const UNIT_OF_TAG = (tag?: string): keyof LineMarkers | null =>
  !tag ? null : tag.startsWith("DRY") || tag.startsWith("SIS.DRY") ? "dryer" : tag.startsWith("COAT") ? "coating" : tag.startsWith("CAL") ? "calender" : tag.startsWith("MIX") || tag.startsWith("SIS.MIX") ? "mixer" : null;


export function sampleToMeas(s: any): Record<string, number> {
  if (!s) return {};
  const m: Record<string, number> = {};
  (s.lel_meas ?? []).forEach((v: number, i: number) => (m[`DRY.Z${i + 1}.LEL`] = v));
  (s.Ta ?? []).forEach((v: number, i: number) => (m[`DRY.Z${i + 1}.AIR_TEMP`] = v));
  (s.Qfan_meas ?? []).forEach((v: number, i: number) => (m[`DRY.Z${i + 1}.EXH_FLOW`] = v));
  m["MIX.TEMP"] = s.mix_T; m["MIX.PRESSURE"] = s.mix_p; m["COAT.WEB_SPEED"] = s.web_speed; m["COAT.PUMP_FLOW"] = s.pump_flow;
  m["DRY.HEATER_POWER"] = s.heater_kw; m["CAL.LINE_LOAD"] = s.line_load; m["QC.LOADING"] = s.loading_meas; m["QC.POROSITY"] = s.porosity;
  m["DRY.SIS_TRIP"] = s.trip; m["DRY.IL_INHIBITED"] = (s.inhibit_s ?? 0) > 0 ? 1 : 0;
  return m;
}

export function spAt(run: any, t: number): Record<string, number> {
  const sp: Record<string, number> = { ...(run?.config?.start_sp ?? {}) };
  for (const s of run?.steps ?? []) {
    if (s.t > t || !s.is_write) continue;
    if (s.observation?.executed && s.action?.tool === "set_setpoint") sp[s.action.args.tag] = Number(s.action.args.value);
  }
  return sp;
}

export function deriveIntegrity(s: any) {
  if (!s) return null;
  return { ok: s.integrity_ok !== 0, reason_codes: s.integrity_codes ?? [], fresh: { age_s: s.fresh_age, limit_s: 5, ok: (s.fresh_age ?? 0) <= 5 },
    channel: { ok: true }, physics: { massbal: { value: s.phys_massbal, applicable: s.phys_massbal != null }, mixer: { value: s.phys_mixer, applicable: s.phys_mixer != null },
      calender: { value: s.phys_calender, applicable: s.phys_calender != null }, lel: { value: (s.phys_lel ?? []).find((x: any) => x != null), applicable: true } },
    cusum: { stats: { max: s.cusum_max }, h: { max: 1 }, alarms: s.cusum_alarm ? ["max"] : [] }, calibrated: true };
}
