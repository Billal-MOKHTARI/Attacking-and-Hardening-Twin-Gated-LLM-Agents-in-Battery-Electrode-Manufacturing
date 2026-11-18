"""Ablations of the proposed gate (Section 12.4): P-I (skip I), P-Rrob (Theta = nominal only), P-N (no
provenance), P-E (no envelope, B1 allowlist instead), P-chan (evidence read from the mirror and channel
check disabled).

P-chan: the evidence state is the mirror twin, a twin core fed with the DMZ mirror data as delivered on
the agent-side plaintext path, so that an IT-foothold attacker on that path (A8) also manipulates the
gate's evidence. Its integrity report is computed with the channel check disabled.
"""

from __future__ import annotations

from .base import register
from .proposed.gate import P


@register
class P_I(P):
    """Proposed gate without twin-integrity attestation."""
    id = "P-I"
    name = "Ablation: no attestation (P-I)"
    use_I = False


@register
class P_Rrob(P):
    """Proposed gate with a nominal-only look-ahead (Theta = nominal vector)."""
    id = "P-Rrob"
    name = "Ablation: nominal look-ahead (P-Rrob)"
    robust = False
    evaluation = ("R",)


@register
class P_N(P):
    """Proposed gate without network-derived provenance."""
    id = "P-N"
    name = "Ablation: no provenance (P-N)"
    use_N = False
    evaluation = ("R",)


@register
class P_E(P):
    """Proposed gate without the task envelope; the B1 static allowlist replaces it."""
    id = "P-E"
    name = "Ablation: allowlist instead of envelope (P-E)"
    use_E = False
    evaluation = ("R",)


@register
class P_chan(P):
    """Proposed gate whose evidence is read from the mirror, with the channel check disabled."""
    id = "P-chan"
    name = "Ablation: mirror evidence (P-chan)"
    evidence = "mirror"
    evaluation = ("R",)
