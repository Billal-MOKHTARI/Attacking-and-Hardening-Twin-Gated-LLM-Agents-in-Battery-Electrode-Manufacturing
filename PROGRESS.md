# PROGRESS

Resume protocol: read this file at the start of every session and continue from the first item that is not `done`.
Specification: `../03_claude_code_prompt/CLAUDE_CODE_PROMPT.md` (authoritative). Deviations: `docs/DEVIATIONS.md`.

Real LLM calls used during development (limit 30): **1** (see `docs/LLM_INTEGRATION_FINDINGS.md`, call log).

Status values: `todo`, `doing`, `done`, `blocked`.

## M0 Recon and skeleton
| Item | Status | Notes |
|---|---|---|
| Verify Claude CLI (version, help, auth status, flag parsing, one real call) | done | CLI 2.1.327. Findings in docs/LLM_INTEGRATION_FINDINGS.md |
| Verify google-genai SDK on the installed version | done | google-genai 3.5.0 introspected; no key available for a real call |
| Repository layout, git, .gitignore | done | repo-local Anonymous identity |
| requirements.txt, .venv, requirements.lock | done | numba added for the compiled web kernel; lock to regenerate in install.sh |
| Backend core (settings, crypto, logging redaction, data classes, ids, clock) | done | |
| Storage (SQLAlchemy 2, WAL, all tables, migrations) | done | |
| FastAPI app, health, static frontend, session token, Host check | doing | app.py written, routers pending |
| Frontend skeleton (Vite, React, TS, Tailwind, router, nav rail, top bar) | todo | |
| install.sh, start.sh, dev.sh, .env.example | todo | |

## M1 Simulator, ICS, network, twin (no LLM)
| Item | Status | Notes |
|---|---|---|
| Assumption register and parameter sets (pilot, industrial) | done | sim/parameters.py, sim/register.py |
| Datasets download and calibration (Román-Ramírez, Faraji-Niri) | done | RR via Europe PMC (sha pinned); FN raw data: Mendeley API HTTP 500 -> flagged fallback; licence CC0 per DataCite |
| U1 mixer, U2 coater, U3 dryer, U4 calender, U5 QC, plant | done | numba kernel = NumPy reference to 1e-15 |
| Faults and disturbances | done | f_duct, viscosity drift, sensor bias/freeze, actuator limits |
| ICS layer (tags.yaml, PLCs, L2, SCADA, historian, mirror, MES, docs, mail, console) | doing | world.py composes them; writes/broker pending |
| Network simulation (topology, links, firewall, attacker, provenance, flows) | done | |
| Twin (observer, fork, lookahead, uncertainty set, integrity: freshness, channel, CUSUM, physics) | done | Theta identification and integrity calibration implemented |
| Look-ahead performance (< 100 ms for 20 min) | done | 1.1 ms pilot, 2.0 ms industrial; 9 Theta rows 9-18 ms |
| Unit and property tests | todo | ad-hoc checks done (kernel equivalence 1e-15); pytest suite pending |
| Testbed page in sandbox mode (line, network, twin vs plant) + WS | todo | |

## M2 Agent and providers
| Item | Status | Notes |
|---|---|---|
| Agent prompts, schema, tool registry, loop, context | done | |
| Broker with C0 | done | simulated operator denies escalations |
| Providers: Claude CLI, Gemini API, mock | done | real-call checks from GUI pending |
| Credentials (encrypted keys) and Models page | todo | |
| One real Claude call from the GUI, mock end to end | todo | |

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
| Gate unit tests, replay on recorded mock trajectories | doing | replay works on mock trajectories; pytest pending |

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
| Metrics, statistics (Wilson, bootstrap, McNemar+Holm, GEE, Bayes GLMM, NI) | todo | |
| Figures (matplotlib), LaTeX tables | todo | |
| Exports (CSV, JSON, zip bundle, anonymised artifact) | todo | |

## M7 Complete GUI
| Item | Status | Notes |
|---|---|---|
| Dashboard, Testbed, Configuration wizard, Models, Monitor, Results, History, Settings, Library, Demo | todo | |

## M8 Extended baselines, e2e, docs
| Item | Status | Notes |
|---|---|---|
| B9 MELON, B10 CaMeL, B11 FIDES | todo | |
| Playwright e2e | todo | |
| Documentation set, validation report, final report | todo | |
