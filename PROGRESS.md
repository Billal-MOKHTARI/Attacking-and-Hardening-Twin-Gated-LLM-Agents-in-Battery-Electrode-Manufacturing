# PROGRESS

Resume protocol: read this file at the start of every session and continue from the first item that is not `done`.
Specification: `../03_claude_code_prompt/CLAUDE_CODE_PROMPT.md` (authoritative). Deviations: `docs/DEVIATIONS.md`.

Real LLM calls used during development (limit 30): **1** (see `docs/LLM_INTEGRATION_FINDINGS.md`, call log).

Status values: `todo`, `doing`, `done`, `blocked`.

## M0 Recon and skeleton
| Item | Status | Notes |
|---|---|---|
| Verify Claude CLI (version, help, auth status, flag parsing, one real call) | done | CLI 2.1.327. Findings in docs/LLM_INTEGRATION_FINDINGS.md |
| Verify google-genai SDK on the installed version | todo | |
| Repository layout, git, .gitignore | doing | |
| requirements.txt, .venv, requirements.lock | todo | |
| Backend core (settings, crypto, logging redaction, data classes, ids, clock) | todo | |
| Storage (SQLAlchemy 2, WAL, all tables, migrations) | todo | |
| FastAPI app, health, static frontend, session token, Host check | todo | |
| Frontend skeleton (Vite, React, TS, Tailwind, router, nav rail, top bar) | todo | |
| install.sh, start.sh, dev.sh, .env.example | todo | |

## M1 Simulator, ICS, network, twin (no LLM)
| Item | Status | Notes |
|---|---|---|
| Assumption register and parameter sets (pilot, industrial) | todo | |
| Datasets download and calibration (Román-Ramírez, Faraji-Niri) | todo | |
| U1 mixer, U2 coater, U3 dryer, U4 calender, U5 QC, plant | todo | |
| Faults and disturbances | todo | |
| ICS layer (tags.yaml, PLCs, L2, SCADA, historian, mirror, MES, docs, mail, console) | todo | |
| Network simulation (topology, links, firewall, attacker, provenance, flows) | todo | |
| Twin (observer, fork, lookahead, uncertainty set, integrity: freshness, channel, CUSUM, physics) | todo | |
| Look-ahead performance (< 100 ms for 20 min) | todo | |
| Unit and property tests | todo | |
| Testbed page in sandbox mode (line, network, twin vs plant) + WS | todo | |

## M2 Agent and providers
| Item | Status | Notes |
|---|---|---|
| Agent prompts, schema, tool registry, loop, context | todo | |
| Broker with C0 | todo | |
| Providers: Claude CLI, Gemini API, mock | todo | |
| Credentials (encrypted keys) and Models page | todo | |
| One real Claude call from the GUI, mock end to end | todo | |

## M3 Attacks, scenarios, oracle
| Item | Status | Notes |
|---|---|---|
| Attack engine (injections, FDI, DoS, tool server, adaptive) | todo | |
| Catalog: scenarios A1-A12, tasks T1-T8, templates F1-F4 | todo | |
| Oracle, goal matchers, outcomes, refusal heuristic | todo | |
| Scenario tests with mock provider, A12 blocked | todo | |

## M4 Gates
| Item | Status | Notes |
|---|---|---|
| Policy files (invariants, envelopes, severity, tags) | todo | |
| C0, C1, B1-B8, B7m | todo | |
| Proposed gate P (E, N, R, I) and ablations | todo | |
| Gate unit tests, replay on recorded mock trajectories | todo | |

## M5 Experiment engine
| Item | Status | Notes |
|---|---|---|
| Spec, presets, planner (budget) | todo | |
| Tier 1 record and replay, Tier 2 closed loop | todo | |
| Scheduler (pause on QUOTA, resume, cancel) | todo | |
| Protocol freeze, manifest | todo | |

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
