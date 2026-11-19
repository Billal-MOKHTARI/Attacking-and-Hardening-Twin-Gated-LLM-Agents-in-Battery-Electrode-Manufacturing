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
| Model configuration works | partly | Claude path: CLI check and a real probe call through the platform adapter succeeded (call #2); the Models page calls the same endpoints. The click-through in the GUI is **pending** |
| Gemini key configuration works | partly | Key storage encrypted, masked, never returned (`test_api_keys_are_encrypted_and_never_returned`); adapter tested against the documented response format and error codes. No real key was available, so validation and probes with Google are **pending** |
| Claude CLI integration works when authenticated | done | Real calls #1 (CLI) and #2 (platform adapter), `LLM_INTEGRATION_FINDINGS.md`; adapter tests against the recorded output; environment stripping and flag tests |
| The simulation works | done | `tests/unit/test_simulator.py`, `tests/property/test_properties.py` |
| The twin reflects the simulation | done | `tests/unit/test_twin.py` (observer convergence, look-ahead = plant model, Θ rows) |
| The testbed view reflects backend state | partly | Testbed page rendered in the headless check (sandbox mode); WebSocket hub bug found and fixed; live and replay modes **pending** a browser re-check |
| The network view reflects actual communication events | partly | Network events, firewall, FDI, DoS and forgery rejection tested (`tests/unit/test_network.py`); the view consumes these events; visual check **pending** |
| Experiments launch from the GUI | partly | Launch path (plan, validation, create, execute) tested through the API and runner; GUI click-through **pending** |
| Experiments are monitored in the GUI | partly | Monitor page fixed (see above); live event stream and pause/resume tested in the backend (`test_pause_on_quota_and_resume`); GUI check **pending** |
| Results display correctly | partly | Results page rendered with test data in the headless check; analysis tested (`test_results_and_exports`) |
| Baseline comparisons work | done | `tests/unit/test_defences.py` (every defence through the broker path, live = replay), McNemar and Holm against known values, `tests/integration/test_extended.py` (B9 to B11) |
| History persists across restarts | done | SQLite store; experiments of earlier sessions remain listed after backend restarts (development check); atomic episode persistence |
| Errors are visible and understandable | partly | Error classification tests (`tests/providers`); Monitor shows classified errors with recovery steps; API errors appear as toasts. GUI check **pending** |
| The complete workflow needs no command line after start-up | pending | Every step has a GUI control backed by an endpoint; the Playwright end-to-end test is **pending** |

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

## Development environment limitation

The development account allows 400 threads, most of them used by the editor server and Docker. Headless
Chrome needs about 40 to 50 free threads and could not start in the remaining budget after the first
successful page check, so the browser re-check and the Playwright end-to-end test are pending. Both run on any
ordinary machine; see `PROGRESS.md`.
