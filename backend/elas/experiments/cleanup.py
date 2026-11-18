"""Deletion of test and demo data (Settings, storage cleanup)."""

from __future__ import annotations

import shutil

from ..core.config import get_bootstrap
from ..storage.db import session_scope
from ..storage.models import (Alarm, AttackEvent, Experiment, GateDecision, LLMCall, NetworkEvent, Outcome,
                              ProcessSample, Run, Step, ToolCall)


def delete_experiment(exp_id: str) -> None:
    with session_scope() as s:
        run_ids = [r.id for r in s.query(Run.id).filter(Run.experiment_id == exp_id)]
        for model in (Step, ToolCall, GateDecision, ProcessSample, AttackEvent, Alarm, NetworkEvent, LLMCall):
            s.query(model).filter(model.run_id.in_(run_ids)).delete(synchronize_session=False)
        s.query(Outcome).filter(Outcome.experiment_id == exp_id).delete(synchronize_session=False)
        s.query(Run).filter(Run.experiment_id == exp_id).delete(synchronize_session=False)
        s.query(Experiment).filter(Experiment.id == exp_id).delete(synchronize_session=False)
    for rid in run_ids:
        shutil.rmtree(get_bootstrap().runs_dir / rid, ignore_errors=True)


def delete_data_class(data_class: str) -> int:
    with session_scope() as s:
        ids = [e.id for e in s.query(Experiment.id).filter(Experiment.data_class == data_class)]
    for i in ids:
        delete_experiment(i)
    return len(ids)
