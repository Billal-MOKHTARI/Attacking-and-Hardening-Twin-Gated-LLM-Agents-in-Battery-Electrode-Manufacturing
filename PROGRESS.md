# PROGRESS

Resume protocol: read this file at the start of every session and continue from the first item that is not `done`.
Specification: `../03_claude_code_prompt/CLAUDE_CODE_PROMPT.md` (authoritative). Deviations: `docs/DEVIATIONS.md`.

Real LLM calls used during development (limit 30): **2** (see `docs/LLM_INTEGRATION_FINDINGS.md`, call log).

Status values: `todo`, `doing`, `done`, `blocked`.

Development machine note: the account has a per-user limit of 400 threads (hard 500), most of it taken by the
editor server and Docker. Builds run with small thread pools (`GOMAXPROCS`, `RAYON_NUM_THREADS`,
`UV_THREADPOOL_SIZE`, `--v8-pool-size`). Never raise the soft limit above 400 for long-running processes: when the
total passes 400, the editor and the agent session cannot create threads and the session drops. Headless Chrome
needs about 40 to 50 free threads. Port 8765 is held by an unrelated program on this machine; use `ELAS_PORT`.

## M0 Recon and skeleton
| Item | Status | Notes |
|---|---|---|
| Verify Claude CLI (version, help, auth status, flag parsing, one real call) | done | CLI 2.1.327. Findings in docs/LLM_INTEGRATION_FINDINGS.md |
| Verify google-genai SDK on the installed version | done | google-genai 3.5.0 introspected; no key available for a real call |
| Repository layout, git, .gitignore | done | repo-local Anonymous identity |
| requirements.txt, .venv, requirements.lock | done | install.sh regenerates the lock with pip freeze |
| Backend core (settings, crypto, logging redaction, data classes, ids, clock) | done | |
| Storage (SQLAlchemy 2, WAL, all tables, migrations) | done | |
| FastAPI app, health, static frontend, session token, Host check | done | `python -m elas`; TestClient host only with ELAS_TESTING=1 |
| Frontend skeleton (Vite, React, TS, Tailwind, router, nav rail, top bar) | done | |
| install.sh, start.sh, dev.sh, .env.example | done | install.sh passed on a clean clone (3.5 min, models linked to avoid a 0.8 GB re-download) |

## M1 Simulator, ICS, network, twin (no LLM)
| Item | Status | Notes |
|---|---|---|
| Assumption register and parameter sets (pilot, industrial) | done | sim/parameters.py, sim/register.py |
| Datasets download and calibration (Román-Ramírez, Faraji-Niri) | done | both downloaded and archived with checksums (FN API failed on 18 Nov, succeeded on 19 Nov; no parameter changes); calibration 91a1317f identical on a clean checkout |
| U1 mixer, U2 coater, U3 dryer, U4 calender, U5 QC, plant | done | numba kernel = NumPy reference to 1e-15 |
| Faults and disturbances | done | f_duct, viscosity drift, sensor bias/freeze, actuator limits |
| ICS layer (tags.yaml, PLCs, L2, SCADA, historian, mirror, MES, docs, mail, console) | done | composed in world.py; broker writes through L2 |
| Network simulation (topology, links, firewall, attacker, provenance, flows) | done | |
| Twin (observer, fork, lookahead, uncertainty set, integrity: freshness, channel, CUSUM, physics) | done | Theta identification and integrity calibration implemented |
| Look-ahead performance (< 100 ms for 20 min) | done | 1.1 ms pilot, 2.0 ms industrial; 9 Theta rows 9-18 ms |
| Unit and property tests | done | tests/unit, tests/property (simulator, twin, integrity, network, provenance, conservation, determinism) |
| Testbed page in sandbox mode (line, network, twin vs plant) + WS | done | WebSocket client hashing bug fixed (b9b2839) |

## M2 Agent and providers
| Item | Status | Notes |
|---|---|---|
| Agent prompts, schema, tool registry, loop, context | done | |
| Broker with C0 | done | simulated operator denies escalations |
| Providers: Claude CLI, Gemini API, mock | done | |
| Credentials (encrypted keys) and Models page | done | |
| One real Claude call from the GUI, mock end to end | doing | real call #2 through the platform adapter succeeded (2026-11-19); the GUI button (Models, Probe) runs the same code path and is left to the user |

## M3 Attacks, scenarios, oracle
| Item | Status | Notes |
|---|---|---|
| Attack engine (injections, FDI, DoS, tool server, adaptive) | done | |
| Catalog: scenarios A1-A12, tasks T1-T8, templates F1-F4 | done | YAML written; F1 verified against AgentDojo source |
| Oracle, goal matchers, outcomes, refusal heuristic | done | oracle adds counterfactual 'contributes' |
| Scenario tests with mock provider, A12 blocked | done | all 19 scenarios run; A12 denied at L4/DMZ |

## M4 Gates
| Item | Status | Notes |
|---|---|---|
| Policy files (invariants, envelopes, severity, tags) | done | versioned in DB (policy_store.py) |
| C0, C1, B1-B8, B7m | done | B3 ONNX detector downloaded and verified |
| Proposed gate P (E, N, R, I) and ablations | done | |
| Gate unit tests, replay on recorded mock trajectories | done | tests/unit/test_defences.py (every defence through the broker path, live = replay) |

## M5 Experiment engine
| Item | Status | Notes |
|---|---|---|
| Spec, presets, planner (budget) | done | |
| Tier 1 record and replay, Tier 2 closed loop | done | |
| Scheduler (pause on QUOTA, resume, cancel) | done | tested with mock quota_after_4 |
| Protocol freeze, manifest | done | |

## M6 Analysis and exports
| Item | Status | Notes |
|---|---|---|
| Metrics, statistics (Wilson, bootstrap, McNemar+Holm, GEE, Bayes GLMM, NI) | done | checked on the mock pilot experiment |
| Figures (matplotlib), LaTeX tables | done | |
| Exports (CSV, JSON, zip bundle, anonymised artifact) | done | |

## M7 Complete GUI
| Item | Status | Notes |
|---|---|---|
| Dashboard, Testbed, Configuration wizard, Models, Monitor, Results, History, Settings, Library, Demo | doing | all pages written and built (3a81fcb). Headless check: 16 of 19 pages clean; Monitor, History, Episode crashed on Button asChild, fixed, recheck pending (needs free threads) |

## M8 Extended baselines, e2e, docs
| Item | Status | Notes |
|---|---|---|
| B9 MELON, B10 CaMeL, B11 FIDES | done | sources read (official MELON code, CaMeL code, FIDES paper); mock support; tests/integration/test_extended.py. Not yet run with a real model |
| Pytest suite (unit, property, integration, provider fixtures) | done | about 135 tests, real provider calls opt-in (ELAS_REAL_LLM_TESTS=1) |
| Playwright e2e | blocked | headless Chrome needs about 40 to 50 free threads; the account's limit leaves too few while the editor runs |
| Documentation set, validation report, final report | doing | DEVIATIONS, BASELINES, LIMITATIONS, LLM_INTEGRATION_FINDINGS, README, INSTALL written; others pending |
