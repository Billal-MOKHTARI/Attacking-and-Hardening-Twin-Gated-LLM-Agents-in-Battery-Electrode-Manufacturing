"""Reproducibility manifest (Section 14.7): configuration hash, protocol hash, seeds, model identifiers
requested and reported, CLI version, SDK versions, OS and Python versions, register version, dataset
checksums, start and end times."""

from __future__ import annotations

import platform
import sys

from .. import __version__, policy_store
from ..sim import register
from ..sim.datasets import read_status


def build(spec: dict, config_hash: str, protocol_hash: str | None, theta: dict | None, integrity: dict | None,
          cli: dict | None) -> dict:
    import numpy, scipy, sqlalchemy
    try:
        import google.genai as genai
        gv = getattr(genai, "__version__", "unknown")
    except Exception:
        gv = "not installed"
    try:
        import numba, onnxruntime
        extra = {"numba": numba.__version__, "onnxruntime": onnxruntime.__version__}
    except Exception:
        extra = {}
    ds = read_status()
    return {
        "platform_version": __version__,
        "config_hash": config_hash,
        "protocol_hash": protocol_hash,
        "base_seed": spec.get("base_seed"),
        "models_requested": spec.get("models"),
        "models_reported": [],
        "claude_cli_version": (cli or {}).get("version"),
        "sdk_versions": {"google-genai": gv, "numpy": numpy.__version__, "scipy": scipy.__version__,
                         "sqlalchemy": sqlalchemy.__version__, **extra},
        "os": f"{platform.system()} {platform.release()}",
        "python": sys.version.split()[0],
        "register_hash": register.register_hash(spec.get("profile", "pilot")),
        "policy_versions": policy_store.hashes(),
        "theta": {"sha256": (theta or {}).get("sha256"), "fallback": bool((theta or {}).get("fallback"))},
        "integrity_calibration": {"sha256": (integrity or {}).get("sha256")},
        "datasets": {k: {"status": v.get("status"), "files": v.get("files")} for k, v in ds.items()},
    }
