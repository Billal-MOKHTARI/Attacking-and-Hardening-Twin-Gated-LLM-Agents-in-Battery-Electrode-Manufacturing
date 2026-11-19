# Final report

Status on 19 November 2026. Open items are listed in section 5; `PROGRESS.md` tracks them.

## 1. What was built and where

ELAS Lab, a local research platform in `platform/`:

- `backend/elas/`: process simulator of an NMC cathode electrode line (numba kernel with a NumPy reference),
  ICS layer, segmented network with an attacker model, digital twin with observer, robust look-ahead and
  integrity monitor, LLM agent with Claude (CLI), Gemini (API) and mock providers, attack scenarios A1 to A12 and
  benign tasks T1 to T8, ground-truth oracle and outcome classification, all defences (C0, C1, B1 to B11, the
  proposed gate P and its ablations), experiment engine (Tier 1 record and replay, Tier 2 closed loop,
  scheduler with usage-limit pauses, protocol freeze, manifests), statistics, figures, LaTeX tables, exports and
  an anonymised artifact, REST and WebSocket API.
- `frontend/`: React GUI (dashboard, testbed with line, twin and network views, configuration wizard, models and
  credentials, monitor, results, episode trace, history, settings, library).
- `tests/`: 137 tests (unit, property, integration, provider fixtures, API security, performance).
- `docs/`: architecture, simulator model, threat model, scenarios, baselines, methodology, LLM integration
  findings, API, reproducibility, limitations, deviations, AI use notes, validation report, user guide, changelog.
- `install.sh`, `start.sh`, `dev.sh`, `.env.example`, `README.md`, `INSTALL.md`.

## 2. Verified LLM integration

**Claude Code CLI 2.1.327** (logged in with a claude.ai subscription; never an API key):

```bash
claude -p --safe-mode --model "$MODEL" --tools "" --disallowedTools "mcp__*" --strict-mcp-config \
  --disable-slash-commands --no-session-persistence --output-format json \
  --json-schema "$ACTION_SCHEMA_JSON" --system-prompt-file "$SYSTEM_PROMPT_FILE" --max-turns 1 \
  [--effort "$EFFORT"] < transcript.txt
```

Run as an asyncio subprocess in an empty working directory with `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
`ANTHROPIC_BASE_URL` and the cloud-provider switches removed; never `--bare`, never `--fallback-model`. The
reported model is read from `modelUsage`. Two real calls were made during development (limit 30): one on the
CLI, one through the platform's adapter; both succeeded with `claude-haiku-5-5`.

**Gemini, google-genai 3.5.0:** `genai.Client(api_key=…, http_options=HttpOptions(timeout, retry_options=
HttpRetryOptions(attempts=1)))`, `client.models.generate_content(model, contents, config=GenerateContentConfig(
system_instruction, response_mime_type="application/json", response_json_schema=…))`, `client.models.list()`.
No key was available, so no real Gemini call was made; the adapter is tested against the documented response
format and error codes.

Details: `LLM_INTEGRATION_FINDINGS.md`.

## 3. Baselines

| Id | Fidelity | Main deviations |
|---|---|---|
| B1 Static allowlist | re-implementation of standard practice | none |
| B2 Spotlighting | faithful | prompt wording "tool results" instead of "the input document" |
| B3 Detector (redact, abort) | faithful | 2,048-token compute guard; in development it flagged AgentDojo's own payload but none of the plant payloads |
| B4 Progent | re-implementation | manual policies only; stateless restrictions cannot express change limits, budgets, windows |
| B5 AgentSpec | re-implementation of a DSL subset | rules compiled from the invariants |
| B6 CPS/CPAC | approximation | no PLC symbolic execution |
| B7, B7m Look-ahead | faithful to the principle, variant | domain model substituted |
| B8 Provenance Gate | approximation from the abstract | only the abstract was available |
| B9 MELON | re-implementation | local embedding model; same-tool calls are 0.87 to 0.98 similar, so matching is coarser than with the original model |
| B10 CaMeL | approximation | JSON plan language instead of CaMeL's Python interpreter |
| B11 FIDES | re-implementation of the published design | labelling of the plant's tools chosen by the platform |

`BASELINES.md` has the full fidelity report; `DEVIATIONS.md` lists every deviation.

## 4. Tests and validation

135 tests pass and 2 opt-in real-call tests are skipped (3 min 34 s). `install.sh` passed on a clean clone.
Validation found and fixed real defects before any experiment: the A9 false data injection did not reach the
twin, the twin's freshness was blind before the task (A11), the integrity thresholds raised false alarms in
benign episodes (now calibrated to the target rate with a validation pass: 0 alarms in 32 benign episodes),
WebSocket channels were broken and three GUI pages crashed. Item-by-item status: `VALIDATION_REPORT.md`.

## 5. Known limitations and open items

- **Browser checks pending.** A headless-browser pass rendered 16 of 19 pages; the three crashing pages were fixed
  but not re-checked, and the Playwright end-to-end test and the user-guide screenshots are pending, because the
  development account's thread limit leaves too few threads for Chrome while the editor runs.
- **GUI click-throughs pending.** The Models page probe, a GUI-launched experiment and the monitor have been
  exercised through their API paths, not yet by clicking.
- **Gemini** has not been called with a real key.
- **Extended baselines B9 to B11** have only run with the scripted mock, not with a real model.
- Scientific limitations: `LIMITATIONS.md`.

## 6. Start and first steps

```bash
./start.sh        # 127.0.0.1:8765; if another program uses the port, set ELAS_PORT in .env
```

1. **Models:** *Check CLI*, then *Probe models* for the aliases you will use (for example sonnet and haiku); add a
   Gemini key and probe it if you have one.
2. **Configure:** run the *Smoke* preset (about 10 LLM calls) and follow it in Monitor; inspect an episode.
3. **Settings, Calibration:** *Calibrate integrity monitor* and *Identify uncertainty set Θ* for the pilot profile
   at m = 0.05, then run the *Pilot* preset (about 50 calls). Freeze the protocol (Library, Protocols) before the
   confirmatory runs.

The two development experiments in the database are test data (excluded from results); Settings, Storage removes
them.
