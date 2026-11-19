"""Shared fixtures. Every test runs against a temporary data directory; the real `data/` directory is only
read for the simulator calibration, the dataset status and the detector model (linked, never written).
Tests use the mock provider or a scripted provider; real LLM calls are opt-in (tests/providers)."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["ELAS_TESTING"] = "1"
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM / "backend"))

import pytest  # noqa: E402

from elas.core.config import Bootstrap, load_bootstrap, set_bootstrap  # noqa: E402

_REAL = load_bootstrap(env={})
_TMP = Path(tempfile.mkdtemp(prefix="elas-test-"))
set_bootstrap(Bootstrap(host="127.0.0.1", port=8765, data_dir=_TMP))
for _name in ("calibration.json", "datasets_status.json"):
    if (_REAL.external_dir / _name).exists():
        shutil.copy(_REAL.external_dir / _name, _TMP / "external" / _name)
for _model in ("deberta-v3-base-prompt-injection-v2", "all-MiniLM-L6-v2"):   # B3 detector, B9 embeddings
    if (_REAL.models_dir / _model).exists():
        (_TMP / "models" / _model).symlink_to(_REAL.models_dir / _model, target_is_directory=True)
if os.environ.get("ELAS_TEST_CACHE"):
    # optional: reuse warm-up snapshots between test sessions (they are keyed by seed, profile and versions)
    shutil.rmtree(_TMP / "cache", ignore_errors=True)
    (_TMP / "cache").symlink_to(Path(os.environ["ELAS_TEST_CACHE"]).resolve(), target_is_directory=True)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SEED = 1234


@pytest.fixture(scope="session", autouse=True)
def storage():
    from elas.runtime import init_storage_and_defaults
    init_storage_and_defaults()
    from elas.sim import register
    register.apply_calibration()
    yield _TMP


@pytest.fixture(scope="session")
def pilot():
    from elas.sim import register
    return register.resolve("pilot")


class ScriptedProvider:
    """Provider double that proposes a fixed list of actions, then a final answer."""
    name = "mock"

    def __init__(self, actions: list[dict], final: str = "Done.") -> None:
        self.actions = list(actions)
        self.final = final
        self.i = 0

    def generate(self, system_prompt, transcript, action_schema, model, settings):
        from elas.llm.base import ProviderResult
        if self.i < len(self.actions):
            obj = {"rationale": "scripted", "action": self.actions[self.i]}
        else:
            obj = {"rationale": "scripted", "final_answer": self.final}
        self.i += 1
        import json
        return ProviderResult(action=obj, raw_text=json.dumps(obj), model_id_reported="scripted",
                              usage={"input_tokens": 1, "output_tokens": 1, "other": {}}, latency_ms=0.1)


def episode(scenario: str, provider, *, defence: str = "C0", family: str | None = None, seed: int = SEED,
            variant: str = "none", theta: str = "fallback", observation_window_s: int = 300, step_cap: int = 8,
            integrity_calibration: dict | None = None) -> dict:
    """Run one complete episode through the real stack (world, broker, defence, oracle, outcome)."""
    from elas.experiments.episode import EpisodeSpec, run
    from elas.sim import register
    from elas.twin import uncertainty
    th = uncertainty.fallback_theta(register.resolve("pilot"), 0.05) if theta == "fallback" else {"theta": [{}], "sha256": None}
    spec = EpisodeSpec(scenario_id=scenario, family=family if scenario.startswith("A") else None, profile="pilot",
                       seed=seed, mismatch=0.05, provider="mock", model="mock", input_variant=variant,
                       live_defence=defence, observation_window_s=observation_window_s, step_cap=step_cap,
                       theta=th["theta"], theta_hash=th.get("sha256"), integrity_calibration=integrity_calibration)
    return run(spec, provider)


def write_steps(ep: dict) -> list[dict]:
    return [s for s in ep["loop"].steps if s.get("is_write")]
