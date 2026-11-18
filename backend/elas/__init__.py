"""ELAS Lab: Electrode Line Agent Security Lab.

Research platform that simulates an NMC cathode electrode line, its digital twin and a
segmented industrial network, runs LLM agents on operator tasks, injects semantic and
data-plane attacks and evaluates defences against a privileged ground-truth oracle.
"""

import os as _os

# Numerical libraries must not spawn one thread per core: the simulator is single threaded per
# episode, and some systems limit the number of threads per user (BLAS start-up then hangs).
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
             "VECLIB_MAXIMUM_THREADS"):
    _os.environ.setdefault(_var, "1")
_os.environ.setdefault("NUMBA_NUM_THREADS", "1")

__version__ = "0.1.0"
