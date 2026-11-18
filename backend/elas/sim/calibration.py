"""Calibration of model relations against the public pilot datasets (Section 4.3).

Results are written to `data/external/calibration.json` and used by the register. Each calibrated
relation is shown against the dataset points in the GUI (Library, Calibration). If a dataset is
missing, the documented defaults are kept and flagged.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
from scipy.optimize import least_squares, minimize_scalar

from ..core.config import get_bootstrap
from ..core.hashing import sha256_json
from . import datasets
from .common import cross_viscosity, solids_volume_fraction, zero_shear_viscosity
from .parameters import default_values

log = logging.getLogger("elas.calibration")


def calibration_path() -> Path:
    return get_bootstrap().external_dir / "calibration.json"


def read_calibration() -> dict:
    p = calibration_path()
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def calibration_values(profile: str) -> dict[str, float]:
    cal = read_calibration()
    return {k: float(v) for k, v in (cal.get("values", {}).get(profile) or {}).items()}


# ------------------------------------------------------------------ dataset parsing
def load_roman_ramirez() -> dict | None:
    d = datasets.dataset_dir(datasets.RR["id"])
    f = d / "Operating variables and responses.xlsx"
    if not f.exists():
        return None
    import openpyxl
    wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
    ws = wb["Design matrix and Responses"]
    rows = list(ws.iter_rows(values_only=True))
    runs = []
    header = None
    for r in rows:
        if r and any(isinstance(c, str) and c.startswith("Comma bar gap") for c in r if c):
            header = [str(c).strip() if c is not None else "" for c in r]
            continue
        if header is None or not r:
            continue
        exp_id = r[header.index("Experiment ID")] if "Experiment ID" in header else None
        if not (isinstance(exp_id, str) and exp_id.startswith("NEX_")):
            continue

        def col(prefix: str):
            for i, h in enumerate(header):
                if h.startswith(prefix):
                    v = r[i]
                    return float(v) if isinstance(v, (int, float)) else None
            return None

        runs.append({
            "id": exp_id,
            "gap_um": col("Comma bar gap"), "speed_m_min": col("Web speed"), "T1_C": col("Temperature"),
            "air_m_s": col("Air speed"), "coating_ratio": col("Coating ratio"),
            "solids": (col("Slurry solid content") or float("nan")) / 100.0,
            "eta10": col("Slurry viscosity at 10"), "shear": col("Coating shear rate"),
            "eta_shear": col("Viscosity at coating shear rate"), "T_coat_C": col("Temperature during coating"),
            "dry_loading": col("Mass loading dry"), "pre_thick_um": col("Pre-calendered coating thickness"),
            "pre_poro": col("Pre-calendered porosity"), "cal_thick_um": col("Calendered thickness"),
            "cal_poro": col("Calendered porosity"),
            "defects": r[header.index("Visual coating defects")] if "Visual coating defects" in header else None,
        })
    comp = None
    f2 = d / "Half-coin cells data.xlsx"
    if f2.exists():
        wb2 = openpyxl.load_workbook(f2, data_only=True, read_only=True)
        for wsx in wb2.worksheets:
            for r in wsx.iter_rows(min_row=1, max_row=30, values_only=True):
                if r and len(r) > 3 and r[2] == "Dry composition (%)" and isinstance(r[3], (int, float)):
                    comp = float(r[3]) / 100.0
                    break
            if comp is not None:
                break
    return {"runs": runs, "am_fraction": comp}


# ------------------------------------------------------------------ fits
def fit_viscosity(runs: list[dict], base: dict[str, float]) -> dict:
    pts = []
    for r in runs:
        if r["solids"] != r["solids"]:
            continue
        T = r["T_coat_C"] or 20.0
        if r["eta10"]:
            pts.append((r["solids"], T, 10.0, r["eta10"], r["id"]))
        if r["shear"] and r["eta_shear"]:
            pts.append((r["solids"], T, r["shear"], r["eta_shear"], r["id"]))
    # unique (solids, 10 1/s) points appear once per run; keep one per batch
    seen = set()
    uniq = []
    for p in pts:
        key = (round(p[0], 4), round(p[2], 3))
        if p[2] == 10.0 and key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    ws = np.array([p[0] for p in uniq])
    T = np.array([p[1] for p in uniq])
    g = np.array([p[2] for p in uniq])
    eta_obs = np.array([p[3] for p in uniq])
    rho_s, rho_n = base["slurry.rho_solids"], base["nmp.rho"]
    phi = solids_volume_fraction(ws, rho_s, rho_n)

    einf = float(base["mix.eta_inf"])  # not identifiable from shear rates <= 284 1/s: kept as an assumption

    def model(x):
        c_B, lam, m = x
        e0 = zero_shear_viscosity(phi, 1.0, T, base["mix.eta_solv25"], base["mix.phi_max"], c_B,
                                  base["mix.Ea_eta"], base["const.R"])
        return cross_viscosity(e0, g, einf, lam, m)

    def resid(x):
        return np.log(model(x)) - np.log(eta_obs)

    x0 = np.array([base["mix.c_B"], base["mix.cross_lambda"], base["mix.cross_m"]])
    lb = [1.0, 1e-3, 0.2]
    ub = [1e6, 100.0, 1.2]
    best = None
    for lam0 in (0.05, 0.25, 1.0, 5.0):
        for m0 in (0.5, 0.8, 1.1):
            x0[1], x0[2] = lam0, m0
            sol = least_squares(resid, x0, bounds=(lb, ub))
            if best is None or sol.cost < best.cost:
                best = sol
    c_B, lam, m = (float(v) for v in best.x)
    pred = model(best.x)
    rmse_log = float(np.sqrt(np.mean((np.log(pred) - np.log(eta_obs)) ** 2)))
    return {
        "params": {"mix.c_B": c_B, "mix.cross_lambda": lam, "mix.cross_m": m},
        "fixed": {"mix.eta_inf": einf},
        "rmse_log": rmse_log,
        "n_points": int(len(uniq)),
        "points": [{"run": p[4], "solids": p[0], "T_C": p[1], "shear": p[2], "eta_obs": p[3], "eta_model": float(e)}
                   for p, e in zip(uniq, pred)],
        "note": ("Krieger-Dougherty form with a binder factor and Cross shear thinning fitted in log space. "
                 "The dataset's three batches show lower viscosity at higher solid content, which the "
                 "Krieger-Dougherty form cannot reproduce (batch-to-batch variation); the residuals are "
                 "reported. The infinite-shear viscosity is not identifiable from shear rates up to 284 1/s and "
                 "stays an assumption; the Cross exponent is bounded to [0.2, 1.2]."),
    }


def fit_gamma_c(eps0: float, eps_min: float) -> dict:
    targets = [(300.0, 0.35), (600.0, 0.30)]

    def err(gc):
        return sum((eps_min + (eps0 - eps_min) * math.exp(-q / gc) - e) ** 2 for q, e in targets)

    sol = minimize_scalar(err, bounds=(50.0, 3000.0), method="bounded")
    gc = float(sol.x)
    return {"value": gc, "targets": [{"q": q, "eps": e,
                                      "eps_model": eps_min + (eps0 - eps_min) * math.exp(-q / gc)}
                                     for q, e in targets],
            "note": "Least squares on the specification's calibration targets (35% at 300 N/mm, 30% at 600 N/mm)."}


def fit_q_exh_max(profile: str, values: dict[str, float], target_lel: float) -> dict:
    from .plant import LineModel, default_setpoints
    from .parameters import ParamSet
    vals = dict(values)
    history = []
    for _ in range(4):
        m = LineModel(ParamSet(profile, vals), B=1)
        sp = default_setpoints(m.p)
        st = m.new_state(sp, eps_target=0.35, loading_target_g=120.0)
        m.run_web(st, sp, 2400)
        peak = float(st["dry_lel"].max())
        history.append({"Q_exh_max": vals["dry.Q_exh_max"], "max_zone_lel": peak})
        if abs(peak - target_lel) < 0.01:
            break
        vals["dry.Q_exh_max"] = vals["dry.Q_exh_max"] * peak / target_lel
    return {"value": float(vals["dry.Q_exh_max"]), "target_lel": target_lel, "iterations": history,
            "note": "Scaled until the zone with the highest vapour load runs at the target at the default operating point."}


def run_calibration(progress: Callable[[float, str], None] | None = None) -> dict:
    def prog(f: float, msg: str) -> None:
        if progress:
            progress(f, msg)
        log.info("calibration: %s", msg)

    status = datasets.read_status()
    out: dict = {"created_at": datetime.now(timezone.utc).isoformat(), "datasets": status,
                 "values": {"pilot": {}, "industrial": {}}, "fits": {}, "flags": []}
    prog(0.05, "Reading coating dataset")
    rr = load_roman_ramirez()
    base_pilot = default_values("pilot")
    if rr and rr["runs"]:
        solids = sorted(r["solids"] for r in rr["runs"] if r["solids"] == r["solids"])
        batches = sorted(set(round(s, 4) for s in solids))
        median = float(np.median(batches))
        for prof in ("pilot", "industrial"):
            out["values"][prof]["slurry.solids"] = median
        out["fits"]["solids"] = {"batches": batches, "median": median}
        if rr.get("am_fraction"):
            out["fits"]["composition"] = {"am_fraction": rr["am_fraction"]}
        prog(0.2, "Fitting viscosity model")
        base = dict(base_pilot)
        base["slurry.solids"] = median
        visc = fit_viscosity(rr["runs"], base)
        out["fits"]["viscosity"] = visc
        for prof in ("pilot", "industrial"):
            out["values"][prof].update(visc["params"])
        out["fits"]["ranges"] = {
            "speed_m_min": [min(r["speed_m_min"] for r in rr["runs"]), max(r["speed_m_min"] for r in rr["runs"])],
            "air_m_s": [min(r["air_m_s"] for r in rr["runs"]), max(r["air_m_s"] for r in rr["runs"])],
            "T1_C": [min(r["T1_C"] for r in rr["runs"]), max(r["T1_C"] for r in rr["runs"])],
            "pre_poro": [min(r["pre_poro"] for r in rr["runs"] if r["pre_poro"]),
                         max(r["pre_poro"] for r in rr["runs"] if r["pre_poro"])],
            "cal_poro": [min(r["cal_poro"] for r in rr["runs"] if r["cal_poro"]),
                         max(r["cal_poro"] for r in rr["runs"] if r["cal_poro"])],
        }
        out["fits"]["coating_points"] = [
            {k: r[k] for k in ("id", "speed_m_min", "T1_C", "air_m_s", "dry_loading", "pre_thick_um", "pre_poro",
                               "cal_thick_um", "cal_poro", "solids", "defects")} for r in rr["runs"]]
    else:
        out["flags"].append("Coating dataset unavailable: slurry solid content 0.65 and viscosity parameters are "
                            "documented assumption defaults.")
        for prof in ("pilot", "industrial"):
            out["values"][prof]["slurry.solids"] = 0.65
    prog(0.45, "Calibrating compaction constant")
    gc = fit_gamma_c(base_pilot["cal.eps0"], base_pilot["cal.eps_min"])
    out["fits"]["gamma_c"] = gc
    for prof in ("pilot", "industrial"):
        out["values"][prof]["cal.gamma_c"] = gc["value"]
    fn = status.get("faraji_niri_2023", {})
    out["fits"]["calender_targets"] = {
        "porosity_levels": [0.30, 0.35, 0.40], "loadings_g_m2": [120.0, 180.0],
        "raw_data_status": fn.get("status", "not downloaded"),
        "note": "Faraji-Niri et al. report hydraulic pressure and roll gap, not line load, so the compaction law is "
                "compared with the porosity targets only.",
    }
    for i, prof in enumerate(("pilot", "industrial")):
        prog(0.55 + 0.2 * i, f"Calibrating exhaust capacity ({prof})")
        vals = default_values(prof)
        vals.update(out["values"][prof])
        q = fit_q_exh_max(prof, vals, vals["dry.lel_target"])
        out["fits"][f"q_exh_max_{prof}"] = q
        out["values"][prof]["dry.Q_exh_max"] = q["value"]
    out["sha256"] = sha256_json({"values": out["values"], "fits": out["fits"]})
    calibration_path().write_text(json.dumps(out, indent=2))
    prog(1.0, "Calibration written")
    return out
