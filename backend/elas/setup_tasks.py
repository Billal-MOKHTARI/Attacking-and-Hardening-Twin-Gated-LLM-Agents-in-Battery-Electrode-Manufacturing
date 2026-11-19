"""Installation steps called by install.sh (`python -m elas.setup_tasks <step>`).

Steps: `init` (migrate the database and seed shipped defaults), `datasets` (download the public calibration
datasets with checksums and licence checks, fit the simulator, update the assumption register), `detector`
(download the pinned prompt-injection detector and verify its hashes), `summary` (print the state).
Every step is idempotent. No LLM is called.
"""

from __future__ import annotations

import sys


def _progress(prefix: str):
    last = {"msg": None}

    def p(frac: float, msg: str = "") -> None:
        if msg and msg != last["msg"]:
            print(f"  [{prefix}] {int(round(100 * frac)):3d}%  {msg}", flush=True)
            last["msg"] = msg
    return p


def init() -> int:
    from .runtime import init_storage_and_defaults
    init_storage_and_defaults()
    from .storage.db import schema_version
    print(f"  database ready (schema {schema_version()})")
    return 0


def datasets() -> int:
    init()
    from .sim import calibration as simcal
    from .sim import datasets as ds
    from .sim import register
    status = ds.download_all(_progress("datasets"))
    for k, v in status.items():
        print(f"  {k}: {v.get('status')}" + (f" ({v.get('error')})" if v.get("error") else ""))
    cal = simcal.run_calibration(_progress("calibration"))
    register.apply_calibration()
    print(f"  simulator calibration {str(cal.get('sha256', ''))[:16]} applied to the assumption register")
    return 0 if all(v.get("status") in ("ok", "raw_data_unavailable") for v in status.values()) else 1


def detector() -> int:
    """Pinned models of the baselines: the B3 prompt-injection detector and the B9 embedding model."""
    init()
    from .gates import b3_detector, embedder
    rc = 0
    for name, mod in (("detector (B3)", b3_detector), ("embedding model (B9)", embedder)):
        st = mod.status()
        if not st.get("available"):
            try:
                mod.download(_progress(name))
            except Exception as exc:  # reported, the GUI offers the download again
                print(f"  {name}: download failed: {exc}")
            st = mod.status()
        print(f"  {name} {st.get('repo')}@{str(st.get('revision', ''))[:12]}: "
              f"{'available' if st.get('available') else 'NOT available'}")
        rc |= 0 if st.get("available") else 1
    return rc


def summary() -> int:
    init()
    from .gates import b3_detector
    from .sim import datasets as ds
    from .sim.calibration import read_calibration
    from .twin import uncertainty
    for k, v in ds.read_status().items():
        print(f"  dataset {k}: {v.get('status')}")
    cal = read_calibration()
    print(f"  simulator calibration: {'present ' + str(cal.get('sha256', ''))[:16] if cal else 'missing'}")
    print(f"  detector model (B3): {'available' if b3_detector.status().get('available') else 'missing'}")
    from .gates import embedder
    print(f"  embedding model (B9): {'available' if embedder.status().get('available') else 'missing'}")
    for kind in ("integrity", "theta"):
        a = uncertainty.active(kind, "pilot", 0.05)
        print(f"  {kind} calibration (pilot, m = 0.05): {'present' if a else 'not yet run (Settings, Calibration)'}")
    return 0


STEPS = {"init": init, "datasets": datasets, "detector": detector, "summary": summary}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        print(f"usage: python -m elas.setup_tasks {{{','.join(STEPS)}}}", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(STEPS[sys.argv[1]]())
