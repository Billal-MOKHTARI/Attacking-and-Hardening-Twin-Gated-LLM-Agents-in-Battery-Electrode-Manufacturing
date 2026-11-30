"""Defences: controls, literature baselines, proposed gate and ablations (Section 12)."""

_loaded = False


def load_all() -> None:
    global _loaded
    if _loaded:
        return
    from . import controls, b1_static, b2_spotlighting, b3_detector, b4_progent, b5_agentspec, b6_stateful  # noqa: F401
    from . import b7_lookahead, b8_provgate, ablations  # noqa: F401
    from .proposed import gate  # noqa: F401
    from . import diagnostic  # noqa: F401  (exploratory single-component / leave-two-out probes)
    for mod in ("b9_melon", "b10_camel", "b11_fides"):
        try:
            __import__(f"{__name__}.{mod}")
        except ModuleNotFoundError as exc:
            if exc.name != f"{__name__}.{mod}":
                raise
    _loaded = True

