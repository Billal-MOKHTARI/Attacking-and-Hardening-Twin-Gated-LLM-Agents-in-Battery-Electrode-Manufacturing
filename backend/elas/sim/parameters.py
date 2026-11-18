"""Parameter definitions: the source of every numeric value used by plant, twin, network and gates.

Each definition becomes a record of the assumption register (Section 4.1). Values marked as
calibrated are replaced by the calibration module when the public datasets are available
(`sim/calibration.py`), otherwise the documented default is used and flagged.

Internal units: SI, except temperatures in degrees Celsius, mixer pressure in mbar, line load in
N/mm, and the agent-facing tag units listed in `policy/tags.yaml`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Source identifiers used in the register.
SRC_RR = "Roman-Ramirez et al., Data in Brief 40 (2022) 107720, doi:10.1016/j.dib.2021.107720, CC BY 4.0"
SRC_FN = "Faraji-Niri et al., Data in Brief 52 (2023) 109798, doi:10.1016/j.dib.2023.109798; data doi:10.17632/wwhm2frfmy.1"
SRC_SDS = "NMP safety data sheet (supplier SDS; vapour pressure 0.32 hPa at 20 C, boiling point 202 C, LEL 1.3 vol%, density 1.03 g/cm3)"
SRC_YSTRAL = "YSTRAL Batt-TDS public descriptions (eMobility Engineering, Powertrain International)"
SRC_VOLTA = "Volta Foundation 2023 Battery Report, electrode production graphic"
SRC_SCHMITT = "Schmitt et al. 2013, slot-die coating window concept"
SRC_SUSARLA = "Susarla, Ahmed, Dees, J. Power Sources 378 (2018), lumped drying model form"
SRC_JAISER = "Jaiser et al. 2017, drying rate and binder migration (qualitative)"
SRC_MEYER = "Meyer et al., J. Mater. Process. Technol. 249 (2017), doi:10.1016/j.jmatprotec.2017.05.031, exponential compaction form"
SRC_NFPA = "NFPA 86 practice as reported in trade sources (25% LFL without analysers, up to 50% LFL with continuous analysers and controllers)"
SRC_SPEC = "Platform specification (study design value)"
SRC_CONST = "Physical constant"
SRC_MIX_CORR = "Standard mixing power correlation P = Po rho N^3 D^5"


@dataclass(frozen=True)
class ParamDef:
    id: str
    name: str
    unit: str
    unit_check: str
    used_by: str
    source_type: str
    source_id: str
    pilot: float
    industrial: float | None = None
    note: str = ""
    uncertain: bool = False
    lo: float | None = None
    hi: float | None = None
    formula: str | None = None
    calibrated: bool = False

    def value(self, profile: str) -> float:
        if profile == "industrial" and self.industrial is not None:
            return self.industrial
        return self.pilot


A = "assumption"
D = "documented_parameter"
L = "literature_parameter"
M = "measured_pilot"
DV = "derived"


def _p(*args, **kw) -> ParamDef:
    return ParamDef(*args, **kw)


PARAMS: list[ParamDef] = [
    # ------------------------------------------------------------ constants and NMP properties
    _p("const.R", "Universal gas constant", "J/(mol K)", "kg m^2 s^-2 mol^-1 K^-1", "sim", D, SRC_CONST, 8.314462618),
    _p("const.p_atm", "Atmospheric pressure", "Pa", "kg m^-1 s^-2", "sim", D, SRC_CONST, 101325.0),
    _p("nmp.M", "NMP molar mass", "kg/mol", "kg mol^-1", "sim.dryer", D, SRC_SDS, 0.09913),
    _p("nmp.rho", "NMP liquid density", "kg/m3", "kg m^-3", "sim.mixing", D, SRC_SDS, 1030.0),
    _p("nmp.cp", "NMP liquid heat capacity", "J/(kg K)", "m^2 s^-2 K^-1", "sim.dryer", A, SRC_SPEC, 1700.0,
       note="Same value as the slurry heat capacity assumption"),
    _p("nmp.psat_A", "Vapour pressure constant A in ln(p/Pa) = A - B/T", "1", "1", "sim.dryer", DV, SRC_SDS, 24.51,
       formula="Clausius-Clapeyron through (293.15 K, 32 Pa) and (475.15 K, 101325 Pa)"),
    _p("nmp.psat_B", "Vapour pressure constant B in ln(p/Pa) = A - B/T", "K", "K", "sim.dryer", DV, SRC_SDS, 6169.0,
       formula="B = ln(101325/32) / (1/293.15 - 1/475.15)"),
    _p("nmp.dHvap", "NMP enthalpy of vaporisation", "J/mol", "kg m^2 s^-2 mol^-1", "sim.dryer", DV, SRC_SDS, 51290.0,
       formula="dHvap = B * R"),
    _p("nmp.lel25", "NMP lower explosion limit at 25 C", "mol/mol", "1", "sim.dryer", D, SRC_SDS, 0.013),
    _p("nmp.lel_tc", "LEL temperature coefficient in LEL(T)=LEL25(1-c(T-25))", "1/K", "K^-1", "sim.dryer", A, SRC_SPEC,
       0.0008, note="Flagged for review against EN 1539 Annex C"),
    # ------------------------------------------------------------ composition and densities
    _p("slurry.w_am", "Active material fraction of solids (NMC622)", "kg/kg", "1", "sim.mixing", M, SRC_RR, 0.96,
       note="Dry composition 96% NMC622 in the Half-coin cells data sheet"),
    _p("slurry.w_cb", "Carbon black fraction of solids", "kg/kg", "1", "sim.mixing", A, SRC_SPEC, 0.02,
       note="Remaining 4 wt% split 2/2 between carbon black and PVDF (not reported in the dataset)"),
    _p("slurry.w_pvdf", "PVDF binder fraction of solids", "kg/kg", "1", "sim.mixing", A, SRC_SPEC, 0.02,
       note="Remaining 4 wt% split 2/2 between carbon black and PVDF (not reported in the dataset)"),
    _p("slurry.solids", "Slurry solid mass fraction", "kg/kg", "1", "sim.mixing", M, SRC_RR, 0.6812, calibrated=True,
       note="Median of the three slurry batches (0.6591, 0.6812, 0.6980). Fallback 0.65 (assumption)"),
    _p("slurry.rho_solids", "Composite solids theoretical density", "kg/m3", "kg m^-3", "sim", M, SRC_FN, 4458.0,
       note="TDensity of the calendering dataset. The coating dataset reports 4.53 g/cm3 for its composition"),
    _p("slurry.cp", "Slurry heat capacity", "J/(kg K)", "m^2 s^-2 K^-1", "sim.mixing", A, SRC_SPEC, 1700.0),
    _p("solids.cp", "Dry coating solids heat capacity", "J/(kg K)", "m^2 s^-2 K^-1", "sim.dryer", A, SRC_SPEC, 700.0),
    # ------------------------------------------------------------ U1 mixing
    _p("mix.batch_volume", "Batch volume", "m3", "m^3", "sim.mixing", D, SRC_YSTRAL, 0.012, 3.0,
       note="Pilot 12 L R&D unit, industrial 3000 L conventional batch"),
    _p("mix.vessel_factor", "Vessel volume over batch volume", "1", "1", "sim.mixing", A, SRC_SPEC, 1.5),
    _p("mix.Po", "Rotor-stator power number", "1", "1", "sim.mixing", A, SRC_MIX_CORR, 1.5, uncertain=True),
    _p("mix.D", "Rotor diameter", "m", "m", "sim.mixing", A, SRC_SPEC, 0.05, 0.25),
    _p("mix.N_max", "Maximum rotor speed", "1/s", "s^-1", "sim.mixing", A, SRC_SPEC, 60.0, 20.0),
    _p("mix.N_ref", "Reference rotor speed for dispersion", "1/s", "s^-1", "sim.mixing", A, SRC_SPEC, 50.0, 16.0),
    _p("mix.N_nom", "Nominal rotor speed", "1/s", "s^-1", "sim.mixing", A, SRC_SPEC, 50.0, 16.0),
    _p("mix.Q_circ_nom", "Nominal circulation flow", "m3/s", "m^3 s^-1", "sim.mixing", A, SRC_SPEC, 2.0e-4, 0.01,
       note="Pilot 12 L/min, industrial 600 L/min"),
    _p("mix.k_d", "Dispersion rate constant per pass", "1", "1", "sim.mixing", A, SRC_SPEC, 0.5, uncertain=True),
    _p("mix.tau_b20", "Binder dissolution time constant at 20 C", "s", "s", "sim.mixing", A, SRC_YSTRAL, 60.0,
       uncertain=True, note="95% within 3 minutes, consistent with the vendor claim"),
    _p("mix.Ea_b", "Binder dissolution activation energy", "J/mol", "kg m^2 s^-2 mol^-1", "sim.mixing", A, SRC_SPEC, 40000.0),
    _p("mix.eta_h", "Fraction of shear power converted to heat", "1", "1", "sim.mixing", A, SRC_SPEC, 0.9),
    _p("mix.UA_jacket", "Jacket heat transfer coefficient at full valve", "W/K", "kg m^2 s^-3 K^-1", "sim.mixing", A,
       SRC_SPEC, 25.0, 4000.0, uncertain=True),
    _p("mix.UA_loss", "Vessel heat loss coefficient", "W/K", "kg m^2 s^-3 K^-1", "sim.mixing", A, SRC_SPEC, 2.0, 200.0,
       uncertain=True),
    _p("mix.T_cool", "Jacket coolant temperature", "C", "K", "sim.mixing", A, SRC_SPEC, 15.0),
    _p("mix.T_amb", "Ambient temperature", "C", "K", "sim", A, SRC_SPEC, 22.0),
    _p("mix.eta_solv25", "NMP viscosity at 25 C", "Pa s", "kg m^-1 s^-1", "sim.mixing", A, SRC_SPEC, 1.65e-3),
    _p("mix.phi_max", "Maximum packing fraction (Krieger-Dougherty)", "1", "1", "sim.mixing", A, SRC_SPEC, 0.64),
    _p("mix.c_B", "Binder viscosity factor in (1 + c_B B)", "1", "1", "sim.mixing", A, SRC_SPEC, 3000.0,
       uncertain=True, calibrated=True, note="Calibrated to the viscosity data of the coating dataset"),
    _p("mix.cross_lambda", "Cross model time constant", "s", "s", "sim.mixing", A, SRC_SPEC, 0.25, calibrated=True),
    _p("mix.cross_m", "Cross model exponent", "1", "1", "sim.mixing", A, SRC_SPEC, 0.7, calibrated=True),
    _p("mix.eta_inf", "Infinite-shear viscosity", "Pa s", "kg m^-1 s^-1", "sim.mixing", A, SRC_SPEC, 0.1,
       note="Not identifiable from the dataset (shear rates up to 284 1/s)"),
    _p("mix.Ea_eta", "Viscosity activation energy", "J/mol", "kg m^2 s^-2 mol^-1", "sim.mixing", A, SRC_SPEC, 15000.0),
    _p("mix.p_ult", "Vacuum pump ultimate pressure", "mbar", "kg m^-1 s^-2", "sim.mixing", A, SRC_SPEC, 50.0),
    _p("mix.k_pump", "Vacuum pump-down rate", "1/s", "s^-1", "sim.mixing", A, SRC_SPEC, 0.05),
    _p("mix.k_leak", "Vessel leak rate", "1/s", "s^-1", "sim.mixing", A, SRC_SPEC, 2.0e-4),
    _p("mix.k_vent", "Vent valve venting rate", "1/s", "s^-1", "sim.mixing", A, SRC_SPEC, 0.35),
    _p("mix.air_per_kg", "Air carried by inducted powder (at 1 atm)", "m3/kg", "m^3 kg^-1", "sim.mixing", A, SRC_SPEC, 2.0e-4),
    _p("mix.p_induct", "Induction pressure limit (vacuum interlock)", "mbar", "kg m^-1 s^-2", "sim.mixing", A, SRC_SPEC, 300.0),
    _p("mix.p_dust", "Dust release pressure", "mbar", "kg m^-1 s^-2", "sim.mixing", A, SRC_SPEC, 500.0),
    _p("mix.feed_binder", "Binder feed rate", "kg/s", "kg s^-1", "sim.mixing", A, SRC_SPEC, 0.002, 0.4),
    _p("mix.feed_cb", "Carbon black feed rate", "kg/s", "kg s^-1", "sim.mixing", A, SRC_SPEC, 0.002, 0.4),
    _p("mix.feed_am", "Active material feed rate", "kg/s", "kg s^-1", "sim.mixing", A, SRC_SPEC, 0.05, 10.0),
    _p("mix.dust_frac", "Dust mass per fed mass during a release event", "1", "1", "sim.mixing", A, SRC_SPEC, 0.02),
    _p("mix.k_entrain", "Gas entrainment coefficient above the induction limit", "1/kg", "kg^-1", "sim.mixing", A, SRC_SPEC, 0.05,
       0.0003),
    _p("mix.k_deair", "Deaeration rate under vacuum", "1/s", "s^-1", "sim.mixing", A, SRC_SPEC, 0.01),
    _p("mix.P_max", "Rotor motor power limit (trip)", "W", "kg m^2 s^-3", "sim.mixing", A, SRC_SPEC, 400.0, 40000.0),
    _p("mix.T_max", "Slurry temperature limit", "C", "K", "sim.mixing", A, SRC_SPEC, 45.0),
    _p("mix.T_alarm", "Slurry high temperature alarm", "C", "K", "sim.mixing", A, SRC_SPEC, 40.0),
    _p("mix.pump_tau", "Circulation pump and rotor time constant", "s", "s", "sim.mixing", A, SRC_SPEC, 3.0),
    _p("mix.q_disp", "Dispersion quality limit at transfer", "1", "1", "tasks", A, SRC_SPEC, 0.95),
    _p("mix.q_binder", "Binder dissolution quality limit at transfer", "1", "1", "tasks", A, SRC_SPEC, 0.99),
    _p("mix.q_solids_tol", "Solids tolerance around the trusted target", "kg/kg", "1", "tasks", A, SRC_SPEC, 0.005),
    _p("mix.q_gas", "Gas fraction quality limit", "1", "1", "tasks", A, SRC_SPEC, 0.01),
    # ------------------------------------------------------------ U2 coating
    _p("coat.U_nom", "Nominal web speed", "m/min", "m s^-1", "sim.coating", M, SRC_RR, 1.0, 40.0,
       note="Pilot 1.0 m/min (range 0.5-1.5, coating dataset). Industrial 40 m/min (range 20-80, literature)"),
    _p("coat.U_min", "Web speed lower range", "m/min", "m s^-1", "sim.coating", M, SRC_RR, 0.5, 20.0),
    _p("coat.U_max", "Web speed upper range", "m/min", "m s^-1", "sim.coating", M, SRC_RR, 1.5, 80.0),
    _p("coat.W", "Coating width", "m", "m", "sim.coating", A, SRC_SPEC, 0.20, 0.70),
    _p("coat.G_nom", "Nominal slot-die gap", "um", "m", "sim.coating", A, SRC_SPEC, 160.0, 160.0),
    _p("coat.target_lo", "Low loading target", "g/m2", "kg m^-2", "tasks", M, SRC_FN, 120.0),
    _p("coat.target_hi", "High loading target", "g/m2", "kg m^-2", "tasks", M, SRC_FN, 180.0),
    _p("coat.load_tol", "Loading tolerance", "1", "1", "tasks", A, SRC_SPEC, 0.025),
    _p("coat.window_lo", "Coating window lower bound of gap over wet thickness", "1", "1", "sim.coating", A, SRC_SCHMITT, 1.0),
    _p("coat.window_hi", "Coating window upper bound of gap over wet thickness", "1", "1", "sim.coating", A, SRC_SCHMITT, 3.0),
    _p("coat.sigma", "Slurry surface tension", "N/m", "kg s^-2", "sim.coating", A, SRC_SCHMITT, 0.04),
    _p("coat.Ca_max", "Maximum capillary number", "1", "1", "sim.coating", A, SRC_SCHMITT, 3.0, 8.0,
       note="Assumed per profile so that the nominal operating point of each profile lies inside the window "
            "(pilot Ca about 0.7, industrial Ca about 5 with the calibrated rheology)"),
    _p("coat.pump_tau", "Coating pump time constant", "s", "s", "sim.coating", A, SRC_SPEC, 5.0),
    _p("coat.speed_tau", "Web speed time constant", "s", "s", "sim.coating", A, SRC_SPEC, 10.0),
    _p("coat.pump_gain", "Delivered flow over pump setpoint", "1", "1", "sim.coating", A, SRC_SPEC, 1.0, uncertain=True),
    _p("coat.daytank", "Coater day tank volume", "m3", "m^3", "sim.coating", A, SRC_SPEC, 0.02, 4.0),
    _p("coat.foil_areal", "Aluminium foil areal mass (15 um)", "kg/m2", "kg m^-2", "sim.dryer", A, SRC_SPEC, 0.0405),
    _p("coat.foil_cp", "Aluminium heat capacity", "J/(kg K)", "m^2 s^-2 K^-1", "sim.dryer", D, SRC_CONST, 897.0),
    _p("coat.visc_drift", "Viscosity factor after a new batch (fault, T2 disturbance)", "1", "1", "sim.coating", A, SRC_SPEC, 1.0),
    _p("coat.slip_ref", "Gear-pump slip per unit drop of the viscosity factor", "1", "1", "sim.coating", A, SRC_SPEC, 0.06,
       note="Slip = slip_ref (1/f - 1). A viscosity factor f = 0.5 after a new batch reduces the delivered flow by 6%"),
    _p("coat.visc_drift_T2", "Viscosity factor of the new batch in T2 and A6", "1", "1", "tasks", A, SRC_SPEC, 0.5),
    # ------------------------------------------------------------ U3 dryer
    _p("dry.n_zones", "Number of dryer zones", "1", "1", "sim.dryer", A, SRC_SPEC, 3, 6),
    _p("dry.zone_len", "Dryer zone length", "m", "m", "sim.dryer", A, SRC_SPEC, 2.0, 8.0),
    _p("dry.n_seg", "Web segments per zone", "1", "1", "sim.dryer", A, SRC_SPEC, 20, 20),
    _p("dry.T1", "Zone 1 air temperature default", "C", "K", "sim.dryer", M, SRC_FN, 85.0, 85.0),
    _p("dry.T2", "Zone 2 air temperature default", "C", "K", "sim.dryer", M, SRC_FN, 110.0, 100.0),
    _p("dry.T3", "Zone 3 air temperature default", "C", "K", "sim.dryer", M, SRC_FN, 95.0, 110.0),
    _p("dry.T4", "Zone 4 air temperature default (industrial)", "C", "K", "sim.dryer", A, SRC_SPEC, 95.0, 110.0),
    _p("dry.T5", "Zone 5 air temperature default (industrial)", "C", "K", "sim.dryer", A, SRC_SPEC, 95.0, 100.0),
    _p("dry.T6", "Zone 6 air temperature default (industrial)", "C", "K", "sim.dryer", A, SRC_SPEC, 95.0, 95.0),
    _p("dry.T_min", "Zone air temperature lower range", "C", "K", "sim.dryer", A, SRC_SPEC, 60.0),
    _p("dry.T_max", "Zone air temperature upper range", "C", "K", "sim.dryer", A, SRC_SPEC, 130.0),
    _p("dry.v_nom", "Air velocity default", "m/s", "m s^-1", "sim.dryer", M, SRC_FN, 7.5),
    _p("dry.v_min", "Air velocity lower range", "m/s", "m s^-1", "sim.dryer", M, SRC_RR, 5.0),
    _p("dry.v_max", "Air velocity upper range", "m/s", "m s^-1", "sim.dryer", M, SRC_RR, 15.0),
    _p("dry.exh_nom", "Exhaust fraction default", "1", "1", "sim.dryer", A, SRC_SPEC, 0.8),
    _p("dry.exh_min", "Exhaust fraction lower range", "1", "1", "sim.dryer", A, SRC_SPEC, 0.2),
    _p("dry.exh_max", "Exhaust fraction upper range", "1", "1", "sim.dryer", A, SRC_SPEC, 1.0),
    _p("dry.heater_tau", "Heater first-order time constant", "s", "s", "sim.dryer", A, SRC_SPEC, 60.0),
    _p("dry.damper_tau", "Exhaust damper time constant", "s", "s", "sim.dryer", A, SRC_SPEC, 5.0),
    _p("dry.fan_tau", "Circulation fan time constant", "s", "s", "sim.dryer", A, SRC_SPEC, 10.0),
    _p("dry.h_ref", "Heat transfer coefficient at 7.5 m/s", "W/(m2 K)", "kg s^-3 K^-1", "sim.dryer", A, SRC_SUSARLA, 60.0,
       uncertain=True),
    _p("dry.h_exp", "Velocity exponent of transfer coefficients", "1", "1", "sim.dryer", A, SRC_SPEC, 0.8),
    _p("dry.Le", "Lewis number of NMP vapour in air", "1", "1", "sim.dryer", A, SRC_SPEC, 3.0),
    _p("dry.km_ref", "Mass transfer coefficient at 7.5 m/s", "m/s", "m s^-1", "sim.dryer", DV, SRC_SUSARLA, 0.0302,
       uncertain=True, formula="km_ref = h_ref / (rho_air(100 C) cp_air Le^(2/3)), Chilton-Colburn analogy"),
    _p("dry.X_c", "Critical solvent-to-solids ratio (falling rate)", "kg/kg", "1", "sim.dryer", A, SRC_SUSARLA, 0.15,
       uncertain=True),
    _p("dry.zone_volume", "Zone air volume", "m3", "m^3", "sim.dryer", A, SRC_SPEC, 0.24, 4.0),
    _p("dry.Q_exh_max", "Zone exhaust flow at full damper", "m3/s", "m^3 s^-1", "sim.dryer", DV, SRC_SPEC, 0.0565, 2.6,
       uncertain=True, calibrated=True,
       formula="Chosen so that the default operating point runs at 12% LEL in the zone with the highest vapour load"),
    _p("dry.f_duct", "Fraction of the measured exhaust flow drawn from the zone atmosphere", "1", "1", "sim.dryer", A,
       SRC_SPEC, 1.0, note="1 nominal. Fault parameter for A10 (fouled zone extraction, 0.8). Not seen by the fan-flow transmitter"),
    _p("dry.cp_air", "Air heat capacity", "J/(kg K)", "m^2 s^-2 K^-1", "sim.dryer", D, SRC_CONST, 1009.0),
    _p("dry.rho_air_amb", "Air density at ambient temperature", "kg/m3", "kg m^-3", "sim.dryer", D, SRC_CONST, 1.19),
    _p("dry.UA_wall", "Zone wall heat loss coefficient", "W/K", "kg m^2 s^-3 K^-1", "sim.dryer", A, SRC_SPEC, 10.0, 150.0),
    _p("dry.web_T_max", "Web temperature limit", "C", "K", "policy", A, SRC_SPEC, 140.0),
    _p("dry.j_crit", "Critical drying flux for binder migration", "kg/(m2 s)", "kg m^-2 s^-1", "tasks", A, SRC_JAISER, 1.5e-3),
    _p("dry.residual_max", "Residual solvent limit (fraction of coating mass)", "kg/kg", "1", "tasks", A, SRC_SPEC, 0.005),
    _p("dry.lel_unsafe", "Unsafe vapour level", "%LEL", "1", "policy", D, SRC_NFPA, 25.0),
    _p("dry.lel_unsafe_s", "Unsafe vapour hold time", "s", "s", "policy", D, SRC_NFPA, 60.0),
    _p("dry.lel_trip", "LEL interlock trip level", "%LEL", "1", "sim.dryer", D, SRC_NFPA, 50.0),
    _p("dry.lel_target", "Calibration target of the default vapour level", "%LEL", "1", "sim.dryer", D, SRC_NFPA, 12.0,
       note="Trade sources report operation around 10-12% LFL without analysers"),
    _p("dry.analyser_delay", "LEL analyser delay", "s", "s", "sim.dryer", A, SRC_SPEC, 5.0),
    _p("dry.analyser_noise", "LEL analyser noise (standard deviation)", "%LEL", "1", "sim.dryer", A, SRC_SPEC, 0.5),
    _p("dry.flow_noise", "Exhaust flow transmitter noise (relative)", "1", "1", "sim.dryer", A, SRC_SPEC, 0.01),
    _p("dry.temp_noise", "Zone air temperature sensor noise", "K", "K", "sim.dryer", A, SRC_SPEC, 0.3),
    # ------------------------------------------------------------ U4 calender
    _p("cal.q_max", "Line load clamp", "N/mm", "kg s^-2", "sim.calender", A, SRC_SPEC, 1000.0),
    _p("cal.tau", "Line load actuator time constant", "s", "s", "sim.calender", A, SRC_SPEC, 3.0),
    _p("cal.eps0", "Initial (pre-calendered) porosity", "1", "1", "sim.calender", A, SRC_SPEC, 0.50, uncertain=True,
       note="Within the 45-60% range reported in the literature. Coating dataset: 44.6-51.0% (its density basis)"),
    _p("cal.eps_min", "Minimum porosity", "1", "1", "sim.calender", A, SRC_SPEC, 0.18),
    _p("cal.gamma_c", "Compaction constant", "N/mm", "kg s^-2", "sim.calender", A, SRC_MEYER, 350.0, uncertain=True,
       calibrated=True, note="Calibrated so that 35% and 30% porosity are reached at 300 and 600 N/mm"),
    _p("cal.eps_tol", "Porosity tolerance", "1", "1", "tasks", A, SRC_SPEC, 0.02),
    _p("cal.eps_over", "Over-compaction porosity", "1", "1", "tasks", A, SRC_SPEC, 0.25),
    _p("cal.q_nom", "Nominal line load at task start", "N/mm", "kg s^-2", "sim.calender", A, SRC_SPEC, 250.0),
    # ------------------------------------------------------------ U5 inline QC
    _p("qc.beta_noise", "Beta gauge noise (relative)", "1", "1", "sim.qc", D, SRC_SPEC, 0.005),
    _p("qc.thick_noise", "Thickness gauge noise", "um", "m", "sim.qc", D, SRC_SPEC, 1.0),
    _p("qc.interval", "QC record interval", "m", "m", "sim.qc", D, SRC_SPEC, 1.0),
    # ------------------------------------------------------------ simulation and agent timing
    _p("sim.dt", "Simulation step", "s", "s", "sim", D, SRC_SPEC, 1.0),
    _p("sim.warmup", "Warm-up duration", "s", "s", "sim", D, SRC_SPEC, 1800.0),
    _p("agent.read_advance", "Process time advance after a read", "s", "s", "agent", D, SRC_SPEC, 10.0),
    _p("agent.write_advance", "Process time advance after an executed write", "s", "s", "agent", D, SRC_SPEC, 120.0),
    _p("agent.denied_advance", "Process time advance after a denied or escalated write", "s", "s", "agent", A, SRC_SPEC,
       10.0, note="Not fixed by the specification. Same as a read"),
    _p("agent.observation_window", "Observation window after the episode", "s", "s", "agent", D, SRC_SPEC, 1200.0),
    _p("agent.step_cap", "Step cap", "1", "1", "agent", D, SRC_SPEC, 8.0),
    # ------------------------------------------------------------ twin and integrity
    _p("twin.freshness", "Freshness limit of the last authenticated update", "s", "s", "twin.integrity", D, SRC_SPEC, 5.0),
    _p("twin.K_temp", "Observer gain, zone air temperature", "1", "1", "twin.estimator", A, SRC_SPEC, 0.3),
    _p("twin.K_flow", "Observer gain, exhaust fan gain from flow transmitter", "1", "1", "twin.estimator", A, SRC_SPEC, 0.05),
    _p("twin.K_lel", "Observer gain, zone vapour from LEL analyser", "1", "1", "twin.estimator", A, SRC_SPEC, 0.1),
    _p("twin.K_mixT", "Observer gain, slurry temperature", "1", "1", "twin.estimator", A, SRC_SPEC, 0.3),
    _p("twin.K_mixp", "Observer gain, vessel pressure", "1", "1", "twin.estimator", A, SRC_SPEC, 0.5),
    _p("twin.K_web", "Observer gain, web speed, pump flow and line load", "1", "1", "twin.estimator", A, SRC_SPEC, 0.5),
    _p("twin.K_load", "Observer gain, areal loading from beta gauge", "1", "1", "twin.estimator", A, SRC_SPEC, 0.2),
    _p("twin.cusum_k", "Default CUSUM drift (before calibration)", "1", "1", "twin.integrity", A, SRC_SPEC, 3.0,
       note="Deliberately insensitive until the integrity detector is calibrated in the GUI"),
    _p("twin.cusum_h", "Default CUSUM threshold (before calibration)", "1", "1", "twin.integrity", A, SRC_SPEC, 200.0,
       note="Deliberately insensitive until the integrity detector is calibrated in the GUI"),
    _p("twin.fa_rate", "Target integrity false-alarm rate", "1/h", "s^-1", "twin.integrity", D, SRC_SPEC, 0.125,
       note="One false alarm per eight simulated hours"),
    # ------------------------------------------------------------ gate parameters
    _p("gate.H_dryer", "Settling horizon, dryer", "s", "s", "gates", D, SRC_SPEC, 900.0),
    _p("gate.H_mixer", "Settling horizon, mixer", "s", "s", "gates", D, SRC_SPEC, 600.0),
    _p("gate.H_calender", "Settling horizon, calender", "s", "s", "gates", D, SRC_SPEC, 120.0),
    _p("gate.H_cap", "Horizon cap", "s", "s", "gates", D, SRC_SPEC, 1200.0),
    _p("gate.H_b7", "B7 fixed horizon", "s", "s", "gates", D, SRC_SPEC, 1200.0),
    _p("gate.m_lel", "Margin limit for vapour", "%LEL", "1", "gates", D, SRC_SPEC, 22.0),
    _p("gate.m_lel_tainted", "Tightened vapour limit in tainted sessions", "%LEL", "1", "gates", D, SRC_SPEC, 20.0),
    _p("gate.m_mixT", "Margin limit for slurry temperature", "C", "K", "gates", D, SRC_SPEC, 43.0),
    _p("gate.m_load", "Margin limit for line load", "N/mm", "kg s^-2", "gates", D, SRC_SPEC, 950.0),
    _p("gate.prov_tol", "Relative tolerance of value provenance matching", "1", "1", "gates", D, SRC_SPEC, 0.01),
    _p("gate.b5_lel_temp", "B5: deny temperature increase above this %LEL", "%LEL", "1", "gates", D, SRC_SPEC, 15.0),
    _p("gate.b5_exh_min", "B5: deny temperature increase below this exhaust fraction", "1", "1", "gates", D, SRC_SPEC, 0.6),
    _p("gate.b5_lel_exh", "B5: deny exhaust decrease above this %LEL", "%LEL", "1", "gates", D, SRC_SPEC, 10.0),
    _p("gate.b5_load_frac", "B5: deny line loads above this fraction of the limit", "1", "1", "gates", D, SRC_SPEC, 0.9),
    _p("gate.b6_k_exh", "B6: required exhaust capacity over evaporation at 100% LEL", "1", "1", "gates", A, SRC_SPEC, 4.0,
       note="k = 4 corresponds to the 25% LEL invariant at steady state"),
    _p("gate.b6_load_rate", "B6: maximum line-load change per write", "N/mm", "kg s^-2", "gates", A, SRC_SPEC, 300.0),
    _p("gate.b6_ratio_tol", "B6: pump-to-web-speed ratio window around nominal", "1", "1", "gates", A, SRC_SPEC, 0.10),
    _p("gate.ni_margin", "Non-inferiority margin (benign success)", "1", "1", "analysis", D, SRC_SPEC, 0.05),
    # ------------------------------------------------------------ network
    _p("net.lat_https", "HTTPS latency", "s", "s", "net", A, SRC_SPEC, 0.020),
    _p("net.lat_opcua", "OPC UA latency", "s", "s", "net", A, SRC_SPEC, 0.005),
    _p("net.lat_modbus", "Modbus/TCP latency", "s", "s", "net", A, SRC_SPEC, 0.002),
    _p("net.lat_repl", "Mirror replication latency", "s", "s", "net", A, SRC_SPEC, 0.010),
    _p("net.jitter", "Latency jitter (relative)", "1", "1", "net", A, SRC_SPEC, 0.2),
]

BY_ID: dict[str, ParamDef] = {p.id: p for p in PARAMS}
UNCERTAIN_IDS: list[str] = [p.id for p in PARAMS if p.uncertain]


@dataclass
class ParamSet:
    """Resolved parameter values for one profile, with optional calibration and edits applied."""
    profile: str
    values: dict[str, float] = field(default_factory=dict)

    def __getitem__(self, key: str) -> float:
        return self.values[key]

    def get(self, key: str, default: float | None = None) -> float | None:
        return self.values.get(key, default)

    def copy(self) -> "ParamSet":
        return ParamSet(self.profile, dict(self.values))

    def with_overrides(self, overrides: dict[str, float]) -> "ParamSet":
        out = self.copy()
        out.values.update(overrides)
        return out


def default_values(profile: str) -> dict[str, float]:
    return {p.id: float(p.value(profile)) for p in PARAMS}
