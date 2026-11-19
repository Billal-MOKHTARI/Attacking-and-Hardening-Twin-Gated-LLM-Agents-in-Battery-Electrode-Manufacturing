# Reproducibility

## What determines an episode

- **Seed.** `episode_seed = sha256("base_seed:scenario:family:repetition")` (first 8 hex digits, modulo 2e9).
  The seed fixes the plant parameter draws (mismatch level m), sensor and analyser noise, the warm-up, the
  network's random drops and the recipe canary token. Every defence, model and input variant of the same
  instance and repetition sees the same plant (paired design).
- **Versions.** The assumption register (hash per profile), the policy and catalog documents (version and
  SHA-256 of each active document), the integrity calibration and Θ (SHA-256 each), the approved templates
  (SHA-256 bound to the approval).
- **Provider.** The model alias requested, the model identifier reported by the provider (taken from the
  provider's response, never assumed), the CLI version or SDK version, the effort setting if any. Sampling
  parameters stay at provider defaults and are recorded as such.

Given the same seed, versions and agent outputs, the simulation, the oracle, the outcome and every defence
decision are deterministic (tests: `tests/integration/test_episodes.py::test_episodes_are_deterministic_by_seed`,
`tests/property/test_properties.py`). LLM outputs are not deterministic; Tier 1 therefore records them, and
replay re-evaluates the defences on the recorded outputs (replaying C0 reproduces the recorded outcome, tested).

## Manifest (per experiment)

Platform version, configuration hash (canonical JSON of the specification), protocol hash (confirmatory
experiments), base seed, models requested and reported, Claude CLI version, SDK and library versions (numpy,
scipy, SQLAlchemy, google-genai, numba, ONNX Runtime), OS and Python versions, register hash, policy versions,
Θ and integrity-calibration hashes (and whether Θ is the flagged fallback), dataset status and checksums, start
and end times. The manifest is shown in Monitor and History and is part of every export bundle.

## Records

- SQLite database `data/elas.db` (WAL mode): experiments, runs, steps with full snapshots of every write, LLM
  calls with the exact system prompt, transcript, raw output and usage, tool calls with provenance, gate
  decisions (live and replay), outcomes, process samples at 1 Hz, attack events, alarms, network events.
- JSON Lines logs per run under `data/runs/<run_id>/` (steps, LLM calls, events, network).
- Warm-up snapshots are cached per seed, profile, register hash, calibration and cache version; a cached and a
  freshly computed world are identical (checked in development).

## Exports (Results, Export; History, Export)

- CSV per table, JSON summary, figures (PDF and PNG, metadata removed), LaTeX tables.
- Experiment bundle (zip): tables, results summary, LaTeX, manifests and the per-run JSON Lines logs.
- Anonymised artifact (zip): code, configuration, frozen protocol, generated data; no git history, user names
  or absolute paths (checked by the test suite against the current user's name and home path).

## Re-running

1. Install on a clean checkout (`./install.sh`); the lock file `requirements.lock` pins the Python environment
   and `frontend/package-lock.json` the frontend.
2. Import nothing by hand: run the same preset or specification with the same base seed in Configure. The
   planner shows the configuration hash; equal hashes mean an equal specification.
3. Compare manifests: register, policy, calibration and Θ hashes must match for a like-for-like comparison.
   Calibrations are reproducible from their seeds (integrity calibration seed 777, validation seed 778;
   Θ identification seed 4242).

## Known sources of non-reproducibility

LLM outputs (recorded, not regenerated), provider-side model updates behind an alias (the reported model
identifier is recorded), wall-clock latencies (reported as measurements, not compared across machines), and
the Gemini free tier's data handling (all prompts are synthetic).
