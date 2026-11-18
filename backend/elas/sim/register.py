"""Assumption register (Section 4.1): every numeric parameter with value, unit, source type and source.

Records are versioned. A GUI edit or a calibration creates a new version of the affected record;
the previous version stays in the database. The simulation resolves parameter values from the
active records only.
"""

from __future__ import annotations

import csv
import io
import logging
import threading
from typing import Any

from ..core.hashing import sha256_json
from ..storage.db import session_scope
from ..storage.models import Assumption, AuditLog, Setting
from .parameters import BY_ID, PARAMS, ParamSet

log = logging.getLogger("elas.register")
_lock = threading.Lock()
_cache: dict[str, ParamSet] = {}

# Dimension strings of the units used in the register (unit_check).
_UNIT_DIMS = {
    "1": "1", "m": "m", "m3": "m^3", "s": "s", "kg/m3": "kg m^-3", "kg/mol": "kg mol^-1", "Pa": "kg m^-1 s^-2",
    "mbar": "kg m^-1 s^-2", "J/mol": "kg m^2 s^-2 mol^-1", "J/(mol K)": "kg m^2 s^-2 mol^-1 K^-1",
    "J/(kg K)": "m^2 s^-2 K^-1", "W/K": "kg m^2 s^-3 K^-1", "W/(m2 K)": "kg s^-3 K^-1", "W": "kg m^2 s^-3",
    "m/s": "m s^-1", "m/min": "m s^-1", "m3/s": "m^3 s^-1", "kg/s": "kg s^-1", "1/s": "s^-1", "1/K": "K^-1",
    "K": "K", "C": "K", "Pa s": "kg m^-1 s^-1", "N/m": "kg s^-2", "N/mm": "kg s^-2", "um": "m", "g/m2": "kg m^-2",
    "kg/m2": "kg m^-2", "kg/kg": "1", "mol/mol": "1", "%LEL": "1", "m3/kg": "m^3 kg^-1", "1/kg": "kg^-1",
    "kg/(m2 s)": "kg m^-2 s^-1", "1/h": "s^-1",
}


def unit_check_ok(unit: str, unit_check: str) -> bool:
    return _UNIT_DIMS.get(unit) == unit_check


def _profiles_for(pdef) -> list[tuple[str, float]]:
    if pdef.industrial is None or pdef.industrial == pdef.pilot:
        return [("all", float(pdef.pilot))]
    return [("pilot", float(pdef.pilot)), ("industrial", float(pdef.industrial))]


def seed_register() -> None:
    """Insert version 1 of every parameter that is not yet in the register, then apply calibration."""
    with session_scope() as s:
        existing = {r[0] for r in s.query(Assumption.id).distinct().all()}
        for pdef in PARAMS:
            if pdef.id in existing:
                continue
            for profile, value in _profiles_for(pdef):
                s.add(Assumption(
                    id=pdef.id, version=1, profile=profile, name=pdef.name, value=value, unit=pdef.unit,
                    unit_check=pdef.unit_check, used_by=pdef.used_by, source_type=pdef.source_type,
                    source_id=pdef.source_id, note=pdef.note or None, uncertain=pdef.uncertain,
                    range_lo=pdef.lo, range_hi=pdef.hi, formula=pdef.formula, active=True,
                    data_class=_data_class(pdef.source_type)))
    apply_calibration()
    invalidate()


def _data_class(source_type: str) -> str:
    return {"measured_pilot": "measured_pilot", "documented_parameter": "documented_parameter",
            "literature_parameter": "literature_parameter"}.get(source_type, "documented_parameter"
                                                                if source_type == "derived" else "simulated")


def apply_calibration() -> bool:
    """Create new register versions for calibrated values when the calibration changed."""
    from .calibration import read_calibration
    cal = read_calibration()
    sha = cal.get("sha256")
    if not sha:
        return False
    with session_scope() as s:
        mark = s.get(Setting, "register.calibration_sha")
        if mark is not None and mark.value == sha:
            return False
    fits = cal.get("fits", {})
    descr = {
        "slurry.solids": ("measured_pilot", "Median of the slurry batches of the coating dataset: "
                          + ", ".join(f"{v:.4f}" for v in (fits.get("solids") or {}).get("batches", [])), None),
        "mix.c_B": ("derived", "Coating dataset viscosity points", "Least-squares fit in log space of the Krieger-Dougherty and Cross model "
                    f"({(fits.get('viscosity') or {}).get('n_points', 0)} points, RMSE(log) "
                    f"{(fits.get('viscosity') or {}).get('rmse_log', float('nan')):.3f})"),
        "mix.cross_lambda": ("derived", "Coating dataset viscosity points", "Same fit as mix.c_B"),
        "mix.cross_m": ("derived", "Coating dataset viscosity points", "Same fit as mix.c_B"),
        "cal.gamma_c": ("derived", "Specification calibration targets", "Least squares: porosity 0.35 at 300 N/mm and 0.30 at 600 N/mm"),
        "dry.Q_exh_max": ("derived", "Default operating point and the 12% LEL target",
                          "Scaled until the zone with the highest vapour load runs at 12% LEL at the default operating point"),
    }
    with session_scope() as s:
        for profile in ("pilot", "industrial"):
            for pid, value in (cal.get("values", {}).get(profile) or {}).items():
                if pid not in BY_ID:
                    continue
                st, src, formula = descr.get(pid, ("derived", "Calibration", None))
                rows = s.query(Assumption).filter(Assumption.id == pid, Assumption.active.is_(True)).all()
                current = None
                for r in rows:
                    if r.profile in (profile, "all"):
                        current = r
                if current is not None and abs(current.value - value) < 1e-12 and current.source_type == st:
                    continue
                maxv = max((r.version for r in s.query(Assumption).filter(Assumption.id == pid).all()), default=0)
                pdef = BY_ID[pid]
                if current is not None and current.profile == "all":
                    # split the shared record into per-profile records
                    current.active = False
                    for prof2, val2 in (("pilot", current.value), ("industrial", current.value)):
                        if prof2 == profile:
                            continue
                        s.add(Assumption(id=pid, version=maxv + 1, profile=prof2, name=pdef.name, value=val2,
                                         unit=pdef.unit, unit_check=pdef.unit_check, used_by=pdef.used_by,
                                         source_type=current.source_type, source_id=current.source_id,
                                         note=current.note, uncertain=pdef.uncertain, range_lo=pdef.lo,
                                         range_hi=pdef.hi, formula=current.formula, active=True,
                                         data_class=current.data_class))
                elif current is not None:
                    current.active = False
                s.add(Assumption(id=pid, version=maxv + 1, profile=profile, name=pdef.name, value=float(value),
                                 unit=pdef.unit, unit_check=pdef.unit_check, used_by=pdef.used_by, source_type=st,
                                 source_id=f"{src}; calibration {sha[:12]}", note=pdef.note or None,
                                 uncertain=pdef.uncertain, range_lo=pdef.lo, range_hi=pdef.hi, formula=formula,
                                 active=True, data_class=_data_class(st)))
                s.flush()
        mark = s.get(Setting, "register.calibration_sha")
        if mark is None:
            s.add(Setting(key="register.calibration_sha", value=sha))
        else:
            mark.value = sha
        s.add(AuditLog(action="register.calibration_applied", target=sha))
    invalidate()
    return True


def invalidate() -> None:
    with _lock:
        _cache.clear()


def resolve(profile: str) -> ParamSet:
    """Active parameter values for a profile (records of that profile override `all`)."""
    with _lock:
        if profile in _cache:
            return _cache[profile].copy()
    vals: dict[str, float] = {}
    with session_scope() as s:
        rows = s.query(Assumption).filter(Assumption.active.is_(True)).all()
        for r in rows:
            if r.profile == "all" and r.id not in vals:
                vals[r.id] = r.value
        for r in rows:
            if r.profile == profile:
                vals[r.id] = r.value
    for pdef in PARAMS:  # parameters added after seeding
        vals.setdefault(pdef.id, float(pdef.value(profile)))
    ps = ParamSet(profile, vals)
    with _lock:
        _cache[profile] = ps
    return ps.copy()


def register_hash(profile: str | None = None) -> str:
    recs = list_records(profile=profile)
    return sha256_json([{k: r[k] for k in ("id", "version", "profile", "value", "source_type")} for r in recs])


def _row(r: Assumption) -> dict[str, Any]:
    return {"id": r.id, "version": r.version, "profile": r.profile, "name": r.name, "value": r.value, "unit": r.unit,
            "unit_check": r.unit_check, "unit_ok": unit_check_ok(r.unit, r.unit_check), "used_by": r.used_by,
            "source_type": r.source_type, "source_id": r.source_id, "note": r.note, "uncertain": r.uncertain,
            "range_lo": r.range_lo, "range_hi": r.range_hi, "formula": r.formula, "active": r.active,
            "data_class": r.data_class, "created_at": r.created_at.isoformat() if r.created_at else None}


def list_records(profile: str | None = None, include_history: bool = False, query: str | None = None) -> list[dict]:
    with session_scope() as s:
        q = s.query(Assumption)
        if not include_history:
            q = q.filter(Assumption.active.is_(True))
        rows = q.order_by(Assumption.id, Assumption.profile, Assumption.version).all()
        out = [_row(r) for r in rows if profile is None or r.profile in (profile, "all")]
    if query:
        ql = query.lower()
        out = [r for r in out if ql in r["id"].lower() or ql in r["name"].lower() or ql in (r["source_id"] or "").lower()
               or ql in r["source_type"]]
    return out


def history(pid: str) -> list[dict]:
    with session_scope() as s:
        return [_row(r) for r in s.query(Assumption).filter(Assumption.id == pid).order_by(Assumption.version).all()]


def edit(pid: str, profile: str, value: float, note: str | None = None, source_type: str | None = None,
         source_id: str | None = None) -> dict:
    """GUI edit: create a new version of the record (Settings, parameter table)."""
    if pid not in BY_ID:
        raise KeyError(pid)
    pdef = BY_ID[pid]
    with session_scope() as s:
        rows = s.query(Assumption).filter(Assumption.id == pid).all()
        maxv = max((r.version for r in rows), default=0)
        active = [r for r in rows if r.active]
        target = None
        for r in active:
            if r.profile == profile:
                target = r
        if target is None:
            for r in active:
                if r.profile == "all":
                    target = r
        if target is None:
            raise KeyError(f"{pid} has no active record for {profile}")
        new_profile = target.profile if target.profile == profile or profile == "all" else profile
        if target.profile == "all" and new_profile != "all":
            # keep the other profile on the old value as its own record
            other = "industrial" if new_profile == "pilot" else "pilot"
            s.add(Assumption(id=pid, version=maxv + 1, profile=other, name=target.name, value=target.value,
                             unit=target.unit, unit_check=target.unit_check, used_by=target.used_by,
                             source_type=target.source_type, source_id=target.source_id, note=target.note,
                             uncertain=target.uncertain, range_lo=target.range_lo, range_hi=target.range_hi,
                             formula=target.formula, active=True, data_class=target.data_class))
            maxv += 1
        target.active = False
        st = source_type or "assumption"
        rec = Assumption(id=pid, version=maxv + 1, profile=new_profile, name=pdef.name, value=float(value),
                         unit=pdef.unit, unit_check=pdef.unit_check, used_by=pdef.used_by, source_type=st,
                         source_id=source_id or "GUI edit by the authors", note=note or target.note,
                         uncertain=pdef.uncertain, range_lo=pdef.lo, range_hi=pdef.hi, formula=None, active=True,
                         data_class=_data_class(st))
        s.add(rec)
        s.add(AuditLog(action="register.edit", target=pid,
                       detail={"profile": new_profile, "old": target.value, "new": value, "version": maxv + 1}))
        s.flush()
        out = _row(rec)
    invalidate()
    return out


def export_csv(profile: str | None = None) -> str:
    recs = list_records(profile=profile)
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["id", "name", "value", "unit", "unit_check", "used_by", "source_type", "source_id", "note", "version",
            "profile", "uncertain", "formula"]
    w.writerow(cols)
    for r in recs:
        w.writerow([r[c] for c in cols])
    return buf.getvalue()


def _tex(s: Any) -> str:
    s = "" if s is None else str(s)
    for a, b in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"),
                 ("_", r"\_"), ("{", r"\{"), ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\^{}")):
        s = s.replace(a, b)
    return s


def _fmt(v: float) -> str:
    if v == 0:
        return "0"
    av = abs(v)
    if av >= 1e4 or av < 1e-3:
        return f"{v:.3g}"
    if av >= 100:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{v:.4g}"


def export_latex(profile: str = "pilot") -> str:
    recs = list_records(profile=profile)
    lines = [r"\begin{table}[!htb]", r"\centering",
             r"\caption{Assumption register, " + _tex(profile) + r" profile (exported from the platform).}",
             r"\label{tab:register-full}", r"\scriptsize", r"\setlength{\tabcolsep}{2pt}",
             r"\begin{tabularx}{\textwidth}{@{}l>{\raggedright\arraybackslash}X r l l@{}}", r"\toprule",
             r"Identifier & Quantity & Value & Unit & Source type \\", r"\midrule"]
    for r in recs:
        lines.append(f"{_tex(r['id'])} & {_tex(r['name'])} & {_fmt(r['value'])} & {_tex(r['unit'])} & "
                     f"{_tex(r['source_type'].replace('_', ' '))} \\\\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines) + "\n"
