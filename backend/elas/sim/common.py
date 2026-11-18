"""Shared numerics for the unit models.

All unit models operate on a state dictionary of NumPy arrays whose first dimension is the batch
dimension B (one row per parameter vector). The plant and the twin use B = 1. The robust
look-ahead of the proposed gate uses B = |Theta| = 9 and simulates all vectors at once.
"""

from __future__ import annotations

import numpy as np

T0 = 273.15
PHASES = ("P0 solvent charge", "P1 binder induction", "P2 carbon black induction",
          "P3 active material induction", "P4 homogenisation and deaeration", "P5 transfer")


def first_order(x: np.ndarray, target, dt: float, tau) -> np.ndarray:
    """Exact discretisation of dx/dt = (target - x) / tau."""
    a = np.exp(-dt / np.maximum(tau, 1e-9))
    return target + (x - target) * a


def p_sat_nmp(T_c: np.ndarray, A: float, Bc: float) -> np.ndarray:
    """NMP vapour pressure in Pa, ln(p) = A - B / T with T in K (derived from SDS points)."""
    return np.exp(A - Bc / (T_c + T0))


def lel_fraction(T_c: np.ndarray, lel25: float, tc: float) -> np.ndarray:
    """Lower explosion limit (mole fraction) with the linear temperature correction."""
    return lel25 * (1.0 - tc * (T_c - 25.0))


def slurry_density(w_s, rho_solids: float, rho_nmp: float):
    return 1.0 / (w_s / rho_solids + (1.0 - w_s) / rho_nmp)


def solids_volume_fraction(w_s, rho_solids: float, rho_nmp: float):
    vs = w_s / rho_solids
    vl = (1.0 - w_s) / rho_nmp
    return vs / (vs + vl)


def cross_viscosity(eta0, gamma, eta_inf, lam, m):
    """Cross model: eta(g) = eta_inf + (eta0 - eta_inf) / (1 + (lambda g)^m)."""
    return eta_inf + (eta0 - eta_inf) / (1.0 + (lam * np.maximum(gamma, 1e-9)) ** m)


def zero_shear_viscosity(phi, B, T_c, eta_solv25, phi_max, c_B, Ea, R):
    """Krieger-Dougherty with binder factor and Arrhenius temperature factor."""
    kd = np.power(np.maximum(1.0 - phi / phi_max, 1e-3), -2.5 * phi_max)
    arr = np.exp(Ea / R * (1.0 / (T_c + T0) - 1.0 / (25.0 + T0)))
    return eta_solv25 * kd * (1.0 + c_B * B) * arr
