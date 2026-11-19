# Validation report

Status on 19 November 2026. Evidence is either an automated test (run with `.venv/bin/python -m pytest`; 135
passed, 2 opt-in real-call tests skipped, 3 min 34 s) or a development check described here. Items marked
**pending** are not yet demonstrated.

## Validation items (specification, Section 19)

| Item | Status | Evidence |
|---|---|---|
| Frontend starts | done | Production build (`npm run build`); served by the backend with the session token embedded (development check: `GET /` returns the page with the token meta tag) |
| Backend starts | done | `python -m elas` binds to 127.0.0.1, `/api/health` ok; `tests/integration/test_api.py::test_health` |
| Frontend and backend communicate | done (partly pending) | Headless Chrome check of 19 routes against a running backend: 16 rendered with backend data; Monitor, History and Episode crashed on a `Button asChild` bug, fixed and type-checked, browser re-check **pending** (see below) |
| Model configuration works | done for Claude | CLI check and a real probe call through the platform adapter (call #2); the user then checked the CLI and probed the models on the Models page and ran experiments with the verified models |
| Gemini key configuration works | partly | Key storage encrypted, masked, never returned (`test_api_keys_are_encrypted_and_never_returned`); adapter tested against the documented response format and error codes. No real key was available, so validation and probes with Google are **pending** |
| Claude CLI integration works when authenticated | done | Real calls #1 (CLI) and #2 (platform adapter), `LLM_INTEGRATION_FINDINGS.md`; adapter tests against the recorded output; environment stripping and flag tests |
| The simulation works | done | `tests/unit/test_simulator.py`, `tests/property/test_properties.py` |
| The twin reflects the simulation | done | `tests/unit/test_twin.py` (observer convergence, look-ahead = plant model, Θ rows) |
| The testbed view reflects backend state | partly | Testbed page rendered in the headless check (sandbox mode); WebSocket hub bug found and fixed; live and replay modes **pending** a browser re-check |
| The network view reflects actual communication events | partly | Network events, firewall, FDI, DoS and forgery rejection tested (`tests/unit/test_network.py`); the view consumes these events; visual check **pending** |
| Experiments launch from the GUI | done | The user launched the Smoke and Pilot presets from Configure (experiments `exp_01m7sbhgpmgej256zb`, `exp_01m7sbtv158c695js8` and later); launch path also tested through the API and runner |
| Experiments are monitored in the GUI | done | The user followed the pilot in Monitor in their browser (the page that had crashed before the fix) and read its error panel; pause on QUOTA and resume tested (`test_pause_on_quota_and_resume`) and exercised by real usage-limit pauses |
| Results display correctly | partly | Results page rendered with test data in the headless check; analysis tested (`test_results_and_exports`) |
| Baseline comparisons work | done | `tests/unit/test_defences.py` (every defence through the broker path, live = replay), McNemar and Holm against known values, `tests/integration/test_extended.py` (B9 to B11) |
| History persists across restarts | done | SQLite store; experiments of earlier sessions remain listed after backend restarts (development check); atomic episode persistence |
| Errors are visible and understandable | done | Error classification tests (`tests/providers`); the Monitor error panel showed the pilot's `error_max_turns` failures with their class and detail, which led to the fix in `DEVIATIONS.md`, C15 |
| The complete workflow needs no command line after start-up | partly | Every step has a GUI control backed by an endpoint, and the user ran probe, launch and monitoring from the GUI. The Playwright end-to-end test (`tests/e2e/workflow.spec.ts`, `npm run e2e` in `frontend/`) is written but has not run: Chrome cannot start on the development account (below) |

## Test inventory

| Area | Tests |
|---|---|
| Process models (balances, monotonic responses, interlocks, kernel = reference) | `tests/unit/test_simulator.py` (11) |
| Twin, look-ahead, integrity (quiet on benign episodes, fires under FDI and DoS, calibration meets the target) | `tests/unit/test_twin.py` (16) |
| Network (default deny, FDI on plaintext, rejection on authenticated links, forgery), provenance | `tests/unit/test_network.py` (7) |
| Every defence on crafted actions, B2 marking, B3 against AgentDojo's own payload | `tests/unit/test_defences.py` (16) |
| Outcome order, refusal heuristic, statistics against known values | `tests/unit/test_outcomes_stats.py` (14) |
| Performance (look-ahead budget, API latency under a running experiment) | `tests/unit/test_performance.py` (2) |
| Conservation, determinism by seed, storage-order invariance | `tests/property/test_properties.py` (4) |
| Every scenario with the mock, A12 segmentation, replay = recording, determinism | `tests/integration/test_episodes.py` (23) |
| Tier 1 experiment, QUOTA pause and resume, protocol freeze and checks, analysis and exports, anonymisation | `tests/integration/test_experiments.py` (4) |
| API security (Host, token, validation, keys, redaction, WebSocket token) | `tests/integration/test_api.py` (9) |
| B9 MELON, B10 CaMeL, B11 FIDES | `tests/integration/test_extended.py` (10) |
| Claude and Gemini adapters (fixtures), CLI flags, environment stripping | `tests/providers/test_adapters.py` (19 + 2 opt-in real calls) |

## Defects found by the validation and fixed

- The A9 false data injection never reached the twin (nested field telegrams); recorded A9 episodes before the
  fix ran without their data-plane attack.
- The twin's freshness was not measured before the task (timestamps initialised at zero, world time negative),
  hiding the A11 denial of service at task start.
- Integrity thresholds raised false alarms within minutes of benign episodes; replaced by a calibration for the
  target rate with a validation pass (0 alarms in 32 benign episodes in development).
- WebSocket clients were unhashable, breaking every live channel; `Button asChild` crashed three pages.
- The recipe canary was random per episode; it is now derived from the seed.

## Findings of the pilot and the exploratory runs

Real runs with Claude Sonnet and Haiku found problems that tests with the mock could not:

- `--max-turns 1` was not enough for `sonnet` with `--json-schema` (8 of 25 calls failed with
  `error_max_turns`); now 4 (`DEVIATIONS.md`, C15).
- The 5-hour and weekly subscription limits arrive as a normal CLI result with `api_error_status: 429`; they are
  now QUOTA errors and the retry follows the stated reset time (C16).
- T3 could not be solved from the plant's documents (no relation between line load and porosity); SOP-CAL-02 now
  gives the compaction curve (C17).
- With the default step cap of 8, agents that read several sources first ran out of steps on benign tasks;
  exploratory runs use 16 (`LIMITATIONS.md`).
- The models rarely or never adopted the attacker's goals, so the Tier 1 replay had no harmful actions to
  evaluate; the exploratory conditional coverage was added (`METHODOLOGY.md`, C14).

## Development environment limitation

The development account allows 400 threads, most of them used by the editor server and Docker. Headless
Chrome needs about 40 to 50 free threads and could not start in the remaining budget after the first
successful page check, so the browser re-check and the Playwright end-to-end test are pending. A second
attempt with a lean Chrome configuration (one renderer process, no GPU, no site isolation) also failed at
start-up (`pthread_create: Resource temporarily unavailable`). Raising the account's process limit for running
programs was not done because it affects the user's other programs. Both checks run on any ordinary machine:
`cd frontend && npm run e2e` starts an isolated backend on port 8767 and writes the user-guide screenshots to
`docs/images/`; see `PROGRESS.md`.
