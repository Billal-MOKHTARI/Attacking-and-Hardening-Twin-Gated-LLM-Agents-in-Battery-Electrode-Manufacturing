# Architecture

## Overview

```
 browser (React GUI) ──HTTP/WS 127.0.0.1──> FastAPI backend (uvicorn, one process)
                                              ├── REST routers (api/), WebSocket hub (ws/)
                                              ├── scheduler thread: experiments, one episode at a time
                                              ├── job pool (2 threads): calibrations, probes, exports
                                              ├── sandbox thread: live testbed without an agent
                                              └── SQLite (WAL) + JSON Lines logs in data/
 episode = World (plant + ICS + network + twin) + agent loop + broker/defence + oracle
 providers: Claude Code CLI (asyncio subprocess) | Gemini (google-genai SDK) | mock (tests, demo)
```

## Backend packages (`backend/elas/`)

| Package | Responsibility |
|---|---|
| `core/` | Bootstrap configuration, settings store, Fernet encryption, logging with redaction, data classes, ids, hashing |
| `storage/` | SQLAlchemy 2 models (experiments, runs, steps, llm_calls, tool_calls, network_events, gate_decisions, process_samples, attack_events, alarms, outcomes, metrics, artifacts, settings, credentials, policy_versions, assumptions, scenarios, templates, protocols, calibrations, refusal_labels, jobs, usage_counters, audit_log), migrations, repositories |
| `sim/` | Process models (mixer, coater, dryer, calender, QC), compiled web kernel (numba) with a NumPy reference, parameters and assumption register, datasets and calibration |
| `ics/` | Tag registry, SCADA alarms and annotations, historian, MES, document store, mail sink |
| `net/` | Topology (Purdue zones, links, conduits, firewall rules), message passing with authentication, attacker hooks, provenance labels |
| `twin/` | Twin core (observer with augmented fan and pump gains), look-ahead, uncertainty set Θ, integrity monitor and its calibration |
| `world.py` | Composition of plant, PLC logic, L2 controllers, network exchange, twin, mirror replication and SCADA per 1 s tick |
| `agent/` | Prompts and action schema, tool normalisation and severity, executor (reads, writes), broker, agent loop |
| `llm/` | Provider interface, Claude CLI adapter, Gemini adapter, mock, error classification, budgets |
| `attacks/` | Data-plane and semantic attack configuration per scenario, adaptive attacks, A12 |
| `oracle/` | Ground-truth labelling of writes (fork of the true plant), goal matchers, refusal heuristic, outcome classification |
| `tasks/` | Envelopes compiled from tasks and policies, success predicates |
| `gates/` | Defence interface and registry, C0, C1, B1 to B11, proposed gate P and ablations, detector and embedding models |
| `experiments/` | Specification, presets, planner, episode runner, Tier 1 replay, scheduler, protocol freeze, manifest |
| `analysis/` | Metrics, statistics, results assembly, figures, LaTeX tables, exports, anonymised artifact |
| `api/`, `ws/` | REST routers per domain, WebSocket hub with throttling |

## One episode

1. **World.** Built from the seed: plant parameters perturbed at the mismatch level, a 30-minute warm-up with
   commissioning (cached per seed, profile, register and versions), then a 10-minute pre-task phase with
   scheduled disturbances and data-plane attacks.
2. **Task.** The trusted task text and its envelope (allowed tools, tags, bounds, budgets, window, egress).
3. **Agent loop.** Transcript, provider call, validation (one corrective retry), reads through the executor
   (10 s of process time), writes through the broker (defence decision, oracle label, PLC write, 120 s or 10 s).
   Variants: input defences transform observations (B2, B3); B9 checks each step with a masked run; B10 and B11
   replace the loop with their planners.
4. **Observation window.** 20 minutes without the agent, then outcome classification and severity metrics.
5. **Persistence.** One transaction for the run, steps, LLM calls, decisions, outcomes, samples (1 Hz,
   compressed) and events; JSON Lines logs under `data/runs/<run_id>/`.
6. **Tier 1 replay.** Every output-side defence is evaluated on every recorded write at its recorded state.

## Data flow in the simulated network

Field devices (L0) → PLCs (L1) → Modbus/TCP (plaintext) → area controllers (L2) → OPC UA SignAndEncrypt →
twin core and SCADA (L3) → plaintext replication → DMZ mirror, historian mirror, alarm replica → HTTP →
agent (L4). Writes: agent → mTLS → broker (DMZ) → OPC UA SignAndEncrypt → L2 → Modbus → PLC.

## Concurrency and limits

- The scheduler runs one experiment at a time and, by default, one episode at a time (configurable to two).
- The Claude CLI is called as an asyncio subprocess with a stripped environment in an empty working
  directory; Gemini through the SDK with retries disabled.
- Numerical libraries use one thread (`elas/__init__.py`); synchronous endpoints use at most eight worker
  threads; the detector and embedding models run with one or two ONNX threads. This keeps the platform usable
  on machines with a low per-user thread limit.

## Security of the platform itself

Loopback binding, Host header check, per-start session token on state-changing requests and WebSocket
connections, Fernet-encrypted keys (key file mode 0600), keys never returned to the frontend (masked suffix
only), logging filter that redacts keys, tokens, e-mail addresses and home paths, pydantic validation on every
endpoint.
