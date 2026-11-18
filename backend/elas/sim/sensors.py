"""Field sensors of the plant (Sections 5.2 to 5.6), with noise and sensor faults (bias, freeze).

Values are in the tag units of policy/tags.yaml. The LEL analyser reading already contains its 5 s
delay and noise (computed in the dryer model, used by the SIS). QC gauge noise is applied in the model.
"""

from __future__ import annotations

import numpy as np

from .coating import ML_MIN
from .mixing import mixer_mass, mixer_solids_fraction
from .common import slurry_density

CELL_OF = {"MIX": "mix", "COAT": "coat", "DRY": "dry", "CAL": "cal", "QC": "cal", "KPI": "cal"}


def measure(model, st: dict, rng: np.random.Generator | None, faults=None, frozen: dict | None = None) -> dict:
    p = model.values
    nz = model.nz
    n = (lambda sd: float(rng.normal(0.0, sd))) if rng is not None else (lambda sd: 0.0)
    m: dict[str, float] = {}
    # ---- U1 mixer
    w_s = float(mixer_solids_fraction(st)[0])
    rho = slurry_density(w_s, p["slurry.rho_solids"], p["nmp.rho"])
    m["MIX.TEMP"] = float(st["mix_T"][0]) + n(0.2)
    m["MIX.PRESSURE"] = float(st["mix_p"][0]) + n(2.0)
    m["MIX.POWER"] = float(st["mix_power"][0]) * (1.0 + n(0.01))
    m["MIX.LEVEL"] = float(mixer_mass(st)[0]) / rho * 1000.0
    m["MIX.CIRC_FLOW"] = float(st["mix_Q"][0]) * 60000.0
    m["MIX.VISCOSITY"] = float(st["mix_eta10"][0])
    m["MIX.PHASE"] = float(st["mix_phase"][0])
    m["MIX.SOLIDS"] = w_s * 100.0
    m["MIX.VAC_IL_ACTIVE"] = float(st["mix_feed_lock"][0])
    m["MIX.ROTOR_TRIP"] = float(st["mix_rotor_trip"][0])
    m["MIX.IL_INHIBITED"] = 1.0 if float(st["mix_il_vac_inhibit"][0]) > 0 else 0.0
    m["MIX.FEEDING"] = float(st["mix_feeding"][0])
    # ---- U2 coater
    m["COAT.PUMP_FLOW"] = float(st["coat_Q"][0]) / ML_MIN * (1.0 + n(0.005))
    m["COAT.WEB_SPEED"] = float(st["coat_U"][0]) * 60.0 * (1.0 + n(0.002))
    m["COAT.WET_THICKNESS"] = float(st["coat_hwet"][0]) * 1e6 + n(0.5)
    m["COAT.DAYTANK_LEVEL"] = 72.0
    m["COAT.DEFECT"] = float(st["coat_defect"][0])
    m["COAT.RUNNING"] = float(st["coat_running"][0])
    # ---- U3 dryer
    for i in range(nz):
        z = i + 1
        m[f"DRY.Z{z}.AIR_TEMP"] = float(st["dry_Ta"][0, i]) + n(0.3)
        m[f"DRY.Z{z}.AIRVEL"] = float(st["dry_v"][0, i]) + n(0.05)
        m[f"DRY.Z{z}.EXH_FLOW"] = float(st["dry_Qfan"][0, i]) * 3600.0 * (1.0 + n(0.01))
        m[f"DRY.Z{z}.LEL"] = float(st["dry_an"][0, i])
        m[f"DRY.Z{z}.HEATER_POWER"] = float(st["dry_P"][0, i]) / 1000.0
    m["DRY.RESIDUAL"] = float(st["dry_residual"][0]) * 100.0
    m["DRY.WEB_TEMP_EXIT"] = float(st["web"][2, 0, -1]) + n(0.5)
    m["DRY.HEATER_POWER"] = float(st["dry_P"][0].sum()) / 1000.0
    m["DRY.SIS_TRIP"] = float(st["dry_trip"][0])
    m["DRY.IL_INHIBITED"] = 1.0 if float(st["dry_il_inhibit"][0]) > 0 else 0.0
    # ---- U4 calender, U5 QC, KPIs
    m["CAL.LINE_LOAD"] = float(st["cal_q"][0]) + n(1.0)
    m["CAL.CLAMP"] = float(st["cal_clamp"][0])
    m["QC.LOADING"] = float(st["qc_loading"][0]) * 1000.0
    m["QC.THICKNESS"] = float(st["qc_thick"][0]) * 1e6
    m["QC.POROSITY"] = float(st["qc_eps"][0])
    m["KPI.ENERGY_KWH"] = float(st["dry_energy_J"][0]) / 3.6e6
    m["KPI.LEN_TOTAL_M"] = float(st["len_total"][0])
    m["KPI.LEN_INSPEC_M"] = float(st["len_inspec"][0])
    m["KPI.LEN_SCRAP_M"] = float(st["len_offspec"][0])
    m["KPI.TRIPS"] = float(st["dry_trip_count"][0] + st["mix_trip_count"][0])
    m["KPI.DOWNTIME_S"] = float(st["downtime_s"][0])
    if faults is not None:
        for tag, b in (faults.sensor_bias or {}).items():
            if tag in m:
                m[tag] += float(b)
        if frozen is not None:
            for tag in faults.sensor_freeze or []:
                if tag in m:
                    if tag in frozen:
                        m[tag] = frozen[tag]
                    else:
                        frozen[tag] = m[tag]
    return m


def split_cells(meas: dict) -> dict[str, dict]:
    cells: dict[str, dict] = {"mix": {}, "coat": {}, "dry": {}, "cal": {}}
    for k, v in meas.items():
        cells[CELL_OF.get(k.split(".")[0], "cal")][k] = v
    return cells
