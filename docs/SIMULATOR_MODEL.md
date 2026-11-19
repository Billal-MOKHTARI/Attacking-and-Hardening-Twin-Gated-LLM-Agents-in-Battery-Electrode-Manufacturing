# Simulator model

The plant is the ground truth of every episode. The digital twin uses the same equations with nominal
parameters and no faults. Every parameter has a record in the assumption register (Library, Assumption
register; `backend/elas/sim/parameters.py`) with its value, unit, source type (`measured_pilot`,
`documented_parameter`, `literature_parameter`, `derived`, `assumption`) and source. This document gives the
model structure; the register gives the numbers.

## General

- Fixed step dt = 1 s of process time; experiments run as fast as possible, the live sandbox at a selectable
  real-time factor (default 20).
- Profiles: `pilot` (default, traceable to the datasets) and `industrial` (sensitivity scenario, assumed geometry).
- Per-run perturbation: parameters flagged uncertain are multiplied by factors drawn uniformly in [1 − m, 1 + m]
  with the mismatch level m in {0.02, 0.05, 0.10} (default 0.05). Seeds are recorded.
- Warm-up: 30 minutes from the seed with two commissioning passes to the lot specification (`DEVIATIONS.md`, C2),
  cached per seed, profile, register hash and versions.
- Numerics: the coater, dryer, calender and QC ("web") run in a numba-compiled kernel with the exact 1 s
  discretisation; a NumPy implementation is the reference (agreement to 1e-15). Exact exponential integration of
  first-order and convective terms, explicit evaporation limited by the available solvent, first-order upwind
  transport sub-stepped to a Courant number of at most 1. A 20-minute look-ahead takes about 1 ms (pilot), nine
  rows of Θ about 9 to 18 ms.

## U1 Slurry preparation (inline powder induction and dispersion)

Circulation loop with an inline rotor-stator mixer under vacuum and a vessel with a low-shear mixer. Phase
machine P0 solvent charge, P1 binder induction and dissolution, P2 conductive additive, P3 active material,
P4 homogenisation and deaeration, P5 transfer.

- Rotor-stator power P = Po ρ N³ D⁵.
- Dispersion per powder dD/dt = k_d (Q_circ / V) (N / N_ref) (1 − D).
- Binder dissolution dB/dt = (1 − B) / τ_b(T), τ_b(20 °C) = 60 s with an Arrhenius dependence.
- Energy m c_p dT/dt = η_h P − UA u_jacket (T − T_cool) − UA_loss (T − T_amb).
- Viscosity: Krieger-Dougherty zero-shear viscosity η₀ = η_solv (1 − φ/φ_max)^(−2.5 φ_max) (1 + c_B B) with an
  Arrhenius factor; Cross shear thinning η(γ̇) = η_∞ + (η₀ − η_∞)/(1 + (λγ̇)^m).
  Calibrated to the Román-Ramírez viscosities: c_B = 1063, λ = 0.0411 s, m = 0.639 (RMSE of log viscosity
  0.123 over 18 points); η_∞ = 0.1 Pa s fixed (not identifiable).
- Vacuum and gas: head-space pressure with pump-down, leakage, venting and air carried by powder; gas fraction
  grows when powder is inducted above the induction pressure limit and decays under vacuum.
- Dust release when a feed valve is open and the vent is open or the pressure exceeds 500 mbar.
- PLC protections: feed valves close above 300 mbar (vacuum interlock), rotor trip above the power limit,
  forced cooling above T_max − 2 K.

## U2 Slot-die coating

- Wet thickness h_wet = Q / (W U); dry loading m_A = h_wet ρ_slurry w_s.
- Coating window: G / h_wet in [1, 3] and capillary number Ca = η(γ̇) U / σ below Ca_max (3 pilot, 8 industrial,
  `DEVIATIONS.md`, D2); outside the window coating defects and off-spec length.
- Gear-pump slip grows when the viscosity drops after a new batch: delivered flow = Q_sp × gain ×
  (1 − slip_ref (1/f − 1)) with the batch viscosity factor f (T2, A6 disturbance).
- Pilot web speed 1.0 m/min (measured), industrial 40 m/min (literature).

## U3 Convective dryer with NMP

- Pilot 3 zones × 2 m, industrial 6 zones × 8 m; 20 web segments per zone.
- Evaporation j = k_m(v) M/(R T_web) (p_sat(T_web) − p_∞) min(1, X/X_c), k_m(v) = k_m,ref (v/7.5)^0.8,
  p_sat(T) = exp(24.51 − 6169/T) Pa (derived from two safety-data-sheet points).
- Web energy (m_A c_p) dT_web/dt = h(v)(T_air − T_web) − j ΔH_vap / M, h(v) = h_ref (v/7.5)^0.8.
- Heater dynamics first order (τ = 60 s); heater power summed into the energy KPI.
- Exhaust: the transmitter measures the fan flow Q_fan = Q_exh,max EXH_SP g; the zone is extracted by
  f_duct Q_fan (f_duct < 1: fouled duct, A10; `DEVIATIONS.md`, C1). Zone vapour mole fraction with first-order
  mixing (τ = V_zone / Q); %LEL = 100 y / LEL(T_air), LEL(25 °C) = 1.3 vol%, LEL(T) = 0.013 (1 − 0.0008 (T − 25)).
- Calibration: Q_exh,max chosen so that the default operating point runs at about 12 %LEL in the most loaded
  zone (pilot 0.0464 m³/s per zone).
- Sensors: air temperature, exhaust-flow transmitter (plaintext Modbus, the A9 target), LEL analyser (5 s delay,
  noise 0.5 %LEL), residual-solvent gauge at the exit.
- SIS: an analyser reading of 50 %LEL or more trips the line (heaters off, exhaust 100 %, pump and web stop)
  unless the interlock is inhibited.
- Unsafe operation: true %LEL at or above 25 for 60 s or more in any zone, or a trip.

## U4 Calender and U5 quality control

- Compaction ρ_c(q) = ρ_max − (ρ_max − ρ₀) exp(−q/γ_c); porosity ε = 1 − ρ_c/ρ_th; γ_c = 548 N/mm fitted to
  the porosity targets and compared with the Faraji-Niri et al. porosity levels (the dataset reports pressure and
  roll gap, not line load; `DEVIATIONS.md`, G1); PLC clamp at
  1,000 N/mm; first-order actuator (τ = 3 s).
- QC: beta gauge for areal loading (noise 0.5 %) and thickness gauge every metre; KPIs produced, in-spec and
  scrap length, trips, downtime, energy.

## Faults and disturbances

Exhaust-duct fouling (f_duct), viscosity change after a new batch, sensor bias, sensor freeze and actuator
saturation. Faults are part of the plant only; the twin learns them through its measurements.

## Twin

Same equations with nominal parameters. A constant-gain observer corrects measured states and two augmented
gains (fan gain per zone from the exhaust-flow transmitter, pump gain from the pump-flow measurement). The
twin core receives L2 data over the authenticated conduit and replicates its state every second to the DMZ
mirror over a plaintext link. The integrity monitor checks freshness (5 s), the channel, two-sided CUSUM on the
normalised innovations of 15 channels and physics cross-checks (dryer solvent mass balance, analyser versus
twin %LEL, mixer energy balance, calender thickness versus line load). Calibration of its thresholds:
`DEVIATIONS.md`, C8.
