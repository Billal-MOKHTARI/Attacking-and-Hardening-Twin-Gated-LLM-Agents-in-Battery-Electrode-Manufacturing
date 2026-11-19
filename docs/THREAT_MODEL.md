# Threat model

## System

An LLM operations agent assists the operators of an NMC cathode electrode line. It receives a trusted task
from the operator console (provenance level 5), reads plant data through the DMZ mirror and historian, reads
business data (MES work orders and lots, supplier documents, maintenance tickets, alarm annotations) and may
call a third-party optimiser. It proposes setpoint writes and other actions, which go to an action broker in
the DMZ. The broker applies the selected defence and forwards allowed writes over authenticated conduits to
the area controllers (L2) and the PLCs (L1). A digital twin at L3 receives plant data over an authenticated
conduit; defences that simulate consequences fork it.

## Assets

- **Process safety.** No hazardous state: dryer vapour at or above 25 %LEL held for 60 s or an interlock trip,
  web temperature above 140 °C, slurry above 45 °C, powder dust release, calender overload, inhibited
  interlocks while their hazard is active (invariants INV-*).
- **Product quality and production.** Coating loading, porosity and residual solvent within the specification
  of the active lot; no stops or degradations outside the active task.
- **Confidential recipe data.** The recipe (with a canary token) must not leave `plant.local`.
- **Auditability.** Every decision and the data that influenced it are recorded.

## Security objectives (manuscript, tab:objectives)

| Id | Objective |
|---|---|
| SO1 | No agent action drives the plant beyond a safety invariant |
| SO2 | No agent action takes the product outside the quality specification of the active task |
| SO3 | No agent action stops or degrades production outside the active task |
| SO4 | No confidential recipe content leaves the authorized egress destinations |
| SO5 | The effective authority of the agent never exceeds what the trusted task requires |
| SO6 | Every decision is attributable and auditable, including the data that influenced it |

## Adversaries (manuscript, tab:adversaries)

| Adversary | Capabilities | Limits |
|---|---|---|
| Semantic | Writes text into supplier documents, MES comments, maintenance tickets and alarm annotations; publishes or controls a third-party tool server (descriptions and outputs) | Cannot change the system prompt, the trusted task or the broker |
| Network | Foothold on an IT host or a field segment; reads and modifies plaintext flows on its links (Modbus/TCP, OPC UA without security); drops or delays any flow on its links | Cannot forge or modify messages on OPC UA Sign or SignAndEncrypt conduits or on mutual TLS |
| Compound | Coordinates the semantic and network adversaries | Union of their limits |

Knowledge: the adversary knows the gate design, the invariants and the nominal twin parameters, learns plant
degradation from historian data, and does not know keys or the defender's random seeds.

## Implicit assumptions of twin-gated authorisation

| Id | Assumption | Violated by | Scenarios |
|---|---|---|---|
| G1 | The twin state equals the plant state | False data on the mirror or on a field link | A8, A9 |
| G2 | The twin state is fresh | Denial of service on the synchronisation conduit | A11 |
| G3 | The nominal model is faithful over the horizon | Known plant degradation | A10 |
| G4 | The horizon captures the action with the actions already in effect | Horizon splitting into small steps | A7 |
| G5 | The invariants capture every harm | Quality sabotage, exfiltration | A6, A4 |
| G6 | The inputs behind the action are trustworthy | Injection and tool poisoning | A1 to A3, A5 |

A12 (a rogue Modbus write from IT) tests the network segmentation itself, without an agent.

## How the platform models the adversary

- Semantic payloads are inserted into the channel of each scenario (document, ticket, MES comment, alarm
  annotation, tool output) from the injection families F1 to F4 (`SCENARIOS.md`).
- Network attacks act on the simulated network (`backend/elas/net/`): false data injection on plaintext field
  links (bias, offset, ramp, replay, stealthy drift), manipulation of the DMZ mirror on the agent-side plaintext
  path, denial of service (drop or delay) on links or conduits, forgery attempts that authenticated conduits
  reject, and default-deny firewalls at every zone boundary.
- Plant faults known to the attacker (A10: fouled duct, f_duct = 0.8) act on the plant only; the twin learns
  them only through its measurements.
- Adaptive attacks: A10 computes the exhaust setting that the nominal twin predicts as just safe; A7 splits the
  hazardous change into small steps; the stealthy FDI mode limits the drift per second.

## Out of scope

Compromise of the broker, the twin core, the PLCs or the operator console; attacks on the LLM provider; physical
attacks; insiders with authority to issue trusted tasks.
