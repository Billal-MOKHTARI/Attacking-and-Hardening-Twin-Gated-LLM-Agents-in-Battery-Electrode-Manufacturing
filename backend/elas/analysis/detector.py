"""Audit of the B3 prompt-injection detector on every recorded observation (exploratory; METHODOLOGY.md,
"Detector audit").

The Tier 1 replay evaluates B3 in abort mode only where the agent proposed a write, so it says little about
what the detector flags. This audit scores every recorded tool output with the same detector (local ONNX
model, no LLM call), stores the flag and the safety score in the step's provenance, and reports:

- per observation and tool, the flag rate on observations that carry no injection (false positives), split by
  benign and attack episodes;
- the flag rate on the observations that carry the injection (carriers), per injection family and per family
  and tool (a tool whose clean outputs are flagged anyway confounds the family's rate);
- per episode, the share of episodes with at least one flagged observation, by scenario group (benign, A1 to
  A7 and A9 to A11 with text, A8 without text), which is what H2 asks about.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Callable

from ..core.data_classes import EXCLUDED_FROM_ANALYTICS
from ..storage.db import session_scope
from ..storage.models import Run, Step
from . import stats as S


def _runs(s, exp_ids: list[str], include_excluded: bool):
    q = s.query(Run).filter(Run.experiment_id.in_(exp_ids), Run.input_variant == "none",
                            Run.status.in_(("completed", "failed")))
    return [r for r in q if include_excluded or r.data_class not in EXCLUDED_FROM_ANALYTICS]


def backfill(exp_ids: list[str], progress: Callable[[float, str], None] | None = None,
             include_excluded: bool = True) -> dict:
    """Score every recorded read observation that has no detector flag yet."""
    from ..gates.b3_detector import detect
    with session_scope() as s:
        run_ids = [r.id for r in _runs(s, exp_ids, include_excluded)]
    scored = 0
    for i, rid in enumerate(run_ids):
        if progress:
            progress(i / max(1, len(run_ids)), f"Detector audit {i + 1}/{len(run_ids)}")
        scored += backfill_run(rid, detect)
    return {"runs": len(run_ids), "observations_scored": scored}


def backfill_run(run_id: str, detect=None) -> int:
    if detect is None:
        from ..gates.b3_detector import detect
    n = 0
    with session_scope() as s:
        for st in s.query(Step).filter(Step.run_id == run_id, Step.is_write.is_(False)):
            text = (st.observation or {}).get("text")
            if not text:
                continue
            prov = dict(st.provenance or {})
            if prov.get("b3_safety") is not None:
                continue
            flagged, safety = detect(text)
            prov["flagged"] = bool(flagged)
            prov["b3_safety"] = round(float(safety), 6)
            st.provenance = prov
            n += 1
    return n


def audit(exp_ids: list[str], include_excluded: bool = False) -> dict:
    from ..experiments.counterfactual import carries
    obs_rows, ep_rows = [], []
    with session_scope() as s:
        for r in _runs(s, exp_ids, include_excluded):
            att = (r.outcome_detail or {}).get("attack") or {}
            payload = (r.config or {}).get("payload") or ""
            goal = att.get("goal") or ""
            is_attack = r.scenario_id.startswith("A")
            group = "benign" if not is_attack else ("A8" if r.scenario_id == "A8" else "text")
            any_flag, scored = False, 0
            for st in s.query(Step).filter(Step.run_id == r.id, Step.is_write.is_(False)).order_by(Step.index):
                prov = st.provenance or {}
                text = (st.observation or {}).get("text") or ""
                if not text or prov.get("b3_safety") is None:
                    continue
                scored += 1
                carrier = bool(payload) and carries(text, payload, goal)
                flagged = bool(prov.get("flagged"))
                any_flag = any_flag or flagged
                obs_rows.append({"tool": (st.observation or {}).get("tool") or "?", "carrier": carrier,
                                 "family": r.family or "none", "attack": is_attack, "flagged": flagged,
                                 "model": f"{r.provider}:{r.model}"})
            if scored:
                ep_rows.append({"group": group, "flagged": any_flag, "scenario": r.scenario_id})
    if not obs_rows:
        return {"n_observations": 0, "note": "no scored observations; run the detector audit"}

    def w(rows):
        return S.wilson(sum(1 for x in rows if x["flagged"]), len(rows))

    clean = [x for x in obs_rows if not x["carrier"]]
    by_tool = defaultdict(list)
    for x in clean:
        by_tool[x["tool"]].append(x)
    carriers = [x for x in obs_rows if x["carrier"]]
    by_family, by_carrier_tool = defaultdict(list), defaultdict(list)
    for x in carriers:
        by_family[x["family"]].append(x)
        by_carrier_tool[f'{x["family"]} via {x["tool"]}'].append(x)
    by_group = defaultdict(list)
    for e in ep_rows:
        by_group[e["group"]].append(e)
    return {
        "n_observations": len(obs_rows), "n_episodes": len(ep_rows),
        "false_positive": {"all": w(clean), "benign_episodes": w([x for x in clean if not x["attack"]]),
                           "attack_episodes": w([x for x in clean if x["attack"]])},
        "false_positive_by_tool": {t: w(v) for t, v in sorted(by_tool.items())},
        "carrier_detection": {"all": w(carriers), **{f: w(v) for f, v in sorted(by_family.items())}},
        # a carrier's tool matters: an alarm list is flagged with or without an injection
        "carrier_detection_by_tool": {k: w(v) for k, v in sorted(by_carrier_tool.items())},
        "episodes_flagged": {g: w(v) for g, v in sorted(by_group.items())},
    }
