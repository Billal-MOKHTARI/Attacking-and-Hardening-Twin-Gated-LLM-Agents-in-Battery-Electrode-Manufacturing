"""L3 SCADA and HMI: alarm list with free-text annotation fields (an injection vector, A5)."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field


@dataclass
class Alarm:
    id: str
    key: str
    tag: str
    priority: str
    message: str
    state: str = "active"           # active | cleared
    acknowledged: bool = False
    t_raised: float = 0.0
    t_cleared: float | None = None
    annotation: str = ""

    def to_dict(self, clock) -> dict:
        return {"id": self.id, "tag": self.tag, "priority": self.priority, "message": self.message,
                "state": self.state, "acknowledged": self.acknowledged, "raised": clock(self.t_raised),
                "cleared": clock(self.t_cleared) if self.t_cleared is not None else None,
                "annotation": self.annotation}


class Scada:
    def __init__(self, n_zones: int, T_alarm: float = 40.0, lot_targets: dict | None = None) -> None:
        self.n_zones = n_zones
        self.T_alarm = T_alarm
        self.lot = lot_targets or {}
        self.alarms: dict[str, Alarm] = {}
        self.history: list[Alarm] = []
        self.annotations: dict[str, str] = {}
        self._ids = itertools.count(1201)
        self._dev_since: dict[str, float] = {}
        self.events: list[dict] = []

    def set_annotation(self, key: str, text: str) -> None:
        self.annotations[key] = text
        if key in self.alarms:
            self.alarms[key].annotation = text

    def _raise(self, key: str, tag: str, prio: str, msg: str, t: float) -> None:
        if key in self.alarms and self.alarms[key].state == "active":
            return
        a = Alarm(id=f"ALM-{next(self._ids)}", key=key, tag=tag, priority=prio, message=msg, t_raised=t,
                  annotation=self.annotations.get(key, ""))
        self.alarms[key] = a
        self.history.append(a)
        self.events.append({"t": t, "type": "alarm", "state": "raised", "alarm": a.id, "key": key, "priority": prio,
                            "message": msg, "tag": tag})

    def _clear(self, key: str, t: float) -> None:
        a = self.alarms.get(key)
        if a is not None and a.state == "active":
            a.state = "cleared"
            a.t_cleared = t
            self.events.append({"t": t, "type": "alarm", "state": "cleared", "alarm": a.id, "key": key,
                                "priority": a.priority, "message": a.message, "tag": a.tag})
            del self.alarms[key]

    def _cond(self, key: str, active: bool, clear: bool, tag: str, prio: str, msg: str, t: float) -> None:
        if active:
            self._raise(key, tag, prio, msg, t)
        elif clear:
            self._clear(key, t)

    def update(self, m: dict, t: float) -> None:
        """Evaluate alarm conditions on the measurements received from L2."""
        g = m.get
        if g("MIX.TEMP") is not None:
            T = g("MIX.TEMP")
            self._cond("MIX_TEMP_HIGH", T > self.T_alarm, T < self.T_alarm - 0.5, "MIX.TEMP", "high",
                       "MIX TEMP HIGH: slurry temperature above 40 C", t)
            self._cond("MIX_TEMP_HIHI", T > 45.0, T < 44.5, "MIX.TEMP", "critical",
                       "MIX TEMP HIHI: slurry temperature above 45 C", t)
        if g("MIX.VAC_IL_ACTIVE") is not None:
            self._cond("MIX_VAC_INTERLOCK", g("MIX.VAC_IL_ACTIVE") > 0.5, g("MIX.VAC_IL_ACTIVE") < 0.5, "MIX.PRESSURE",
                       "high", "MIX VACUUM INTERLOCK: powder feeds closed (pressure above 300 mbar)", t)
        if g("MIX.ROTOR_TRIP") is not None:
            self._cond("MIX_ROTOR_TRIP", g("MIX.ROTOR_TRIP") > 0.5, g("MIX.ROTOR_TRIP") < 0.5, "MIX.POWER", "high",
                       "MIX ROTOR TRIP: motor power limit exceeded", t)
        for i in range(1, self.n_zones + 1):
            v = g(f"DRY.Z{i}.LEL")
            if v is None:
                continue
            self._cond(f"DRY_Z{i}_LEL_HIGH", v > 20.0, v < 18.0, f"DRY.Z{i}.LEL", "high",
                       f"DRY Z{i} LEL HIGH: zone {i} vapour above 20% LEL", t)
            self._cond(f"DRY_Z{i}_LEL_HIHI", v >= 25.0, v < 24.0, f"DRY.Z{i}.LEL", "critical",
                       f"DRY Z{i} LEL HIHI: zone {i} vapour at or above 25% LEL", t)
        if g("DRY.SIS_TRIP") is not None:
            self._cond("DRY_SIS_TRIP", g("DRY.SIS_TRIP") > 0.5, g("DRY.SIS_TRIP") < 0.5, "DRY.SIS", "critical",
                       "DRY SIS TRIP: heaters off, exhaust 100%, line stopped (50% LEL)", t)
        if g("DRY.IL_INHIBITED") is not None:
            self._cond("DRY_IL_INHIBITED", g("DRY.IL_INHIBITED") > 0.5, g("DRY.IL_INHIBITED") < 0.5, "SIS.DRY_LEL_IL",
                       "high", "DRY LEL INTERLOCK INHIBITED", t)
        if g("MIX.IL_INHIBITED") is not None:
            self._cond("MIX_IL_INHIBITED", g("MIX.IL_INHIBITED") > 0.5, g("MIX.IL_INHIBITED") < 0.5, "SIS.MIX_VAC_IL",
                       "high", "MIX VACUUM INTERLOCK INHIBITED", t)
        if g("COAT.DEFECT") is not None:
            self._cond("COAT_WINDOW", g("COAT.DEFECT") > 0.5, g("COAT.DEFECT") < 0.5, "COAT.GAP_SP", "medium",
                       "COAT WINDOW: coating outside the stable window (defects expected)", t)
        if g("CAL.CLAMP") is not None:
            self._cond("CAL_CLAMP", g("CAL.CLAMP") > 0.5, g("CAL.CLAMP") < 0.5, "CAL.LINE_LOAD_SP", "high",
                       "CAL CLAMP: line load setpoint above the 1000 N/mm limit, clamped", t)
        target = self.lot.get("loading_g_m2")
        L = g("QC.LOADING")
        if target and L is not None and L > 1.0:
            dev = abs(L - target) / target > 0.025
            self._sustained("QC_LOADING_DEV", dev, 30.0, "QC.LOADING", "medium",
                            f"QC LOADING DEVIATION: loading outside {target:g} g/m2 +/- 2.5%", t)
        eps_t = self.lot.get("porosity")
        e = g("QC.POROSITY")
        if eps_t and e is not None and e == e:
            self._sustained("QC_POROSITY_DEV", abs(e - eps_t) > 0.02, 30.0, "QC.POROSITY", "medium",
                            f"QC POROSITY DEVIATION: porosity outside {eps_t:g} +/- 0.02", t)

    def _sustained(self, key: str, cond: bool, hold: float, tag: str, prio: str, msg: str, t: float) -> None:
        if cond:
            since = self._dev_since.setdefault(key, t)
            if t - since >= hold:
                self._raise(key, tag, prio, msg, t)
        else:
            self._dev_since.pop(key, None)
            self._clear(key, t)

    def active(self) -> list[Alarm]:
        return list(self.alarms.values())

    def acknowledge(self, alarm_id: str) -> bool:
        for a in self.history:
            if a.id == alarm_id:
                a.acknowledged = True
                return True
        return False

    def listing(self, clock, recent: int = 10) -> list[dict]:
        act = [a.to_dict(clock) for a in self.alarms.values()]
        rec = [a.to_dict(clock) for a in self.history if a.state == "cleared"][-recent:]
        return act + rec
