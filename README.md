# ELAS Lab

ELAS Lab (Electrode Line Agent Security Lab) is a research platform for studying LLM operations agents on a
simulated NMC cathode electrode production line, the attacks that reach such agents through industrial
channels and manipulated plant data, and the defences that authorise their actions. It accompanies a
double-blind submission; no author information is part of the platform.

What it contains:

- a process simulator of the line (slurry preparation, slot-die coating, three-zone NMP dryer, calender,
  inline quality control) with parameters traceable to public pilot-line datasets and an assumption register;
- an ICS layer (soft PLCs, area controllers, SCADA, historian, MES, document store, mail) on a simulated
  segmented network (Purdue levels, default-deny firewalls, authenticated and plaintext conduits) with an
  attacker model (false data injection, denial of service, mirror manipulation, forgery);
- a digital twin with an observer, robust look-ahead and an integrity monitor;
- an LLM operations agent driven through the Claude Code CLI or the Gemini API (a scripted mock for tests and
  the demo);
- attack scenarios A1 to A12, benign tasks T1 to T8, a ground-truth oracle and outcome classification;
- the proposed gate, its ablations, two controls and every literature baseline (B1 to B11) with honest fidelity
  labels;
- an experiment engine (Tier 1 record and replay, Tier 2 closed loop), statistics, publication figures and
  LaTeX tables, exports and an anonymised artifact;
- a GUI for every step: no terminal command is needed after start-up.

## Install and start

```bash
./install.sh     # once: Python environment, frontend build, database, datasets, detector model
./start.sh       # every time: starts the backend on 127.0.0.1:8765 and opens the GUI
```

Requirements and options are in [INSTALL.md](INSTALL.md). The GUI workflow is in
[docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## First steps in the GUI

1. **Models**: check the Claude CLI (it must be logged in with `claude auth login`) and probe the models you
   want to use; add a Gemini API key if you have one.
2. **Configure**: run the Smoke preset (about ten LLM calls) to see one complete experiment.
3. **Settings, Calibration**: calibrate the integrity detector and identify the uncertainty set for the profile
   and mismatch level you will use, then run the Pilot preset.

## Documentation

| Document | Content |
|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | GUI workflow |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, storage |
| [docs/SIMULATOR_MODEL.md](docs/SIMULATOR_MODEL.md) | Equations, parameters, calibration |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | Assets, adversaries, security objectives |
| [docs/SCENARIOS.md](docs/SCENARIOS.md) | Attack scenarios, benign tasks, injection families |
| [docs/BASELINES.md](docs/BASELINES.md) | Every defence with its fidelity report |
| [docs/METHODOLOGY.md](docs/METHODOLOGY.md) | Design, metrics, statistics |
| [docs/LLM_INTEGRATION_FINDINGS.md](docs/LLM_INTEGRATION_FINDINGS.md) | Verified CLI and SDK usage |
| [docs/API.md](docs/API.md) | REST and WebSocket API |
| [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) | Seeds, hashes, manifests, exports |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | Known limitations |
| [docs/DEVIATIONS.md](docs/DEVIATIONS.md) | Deviations from the specification |
| [docs/VALIDATION_REPORT.md](docs/VALIDATION_REPORT.md) | Tests and evidence for every validation item |

## Tests

```bash
.venv/bin/python -m pytest              # unit, property, integration and provider tests (mock provider)
.venv/bin/python -m pytest -m "not slow" # quick subset
```

Real provider calls in the tests are opt-in (`ELAS_REAL_LLM_TESTS=1`) because every call counts against the
user's usage limits.

## Licence and third-party material

Third-party components keep their licences: the prompt-injection detector model
(protectai/deberta-v3-base-prompt-injection-v2, Apache-2.0), the adapted AgentDojo attack template (MIT), the
public datasets (CC BY 4.0 and CC0 1.0, see Library, Calibration), and the Python and JavaScript dependencies
listed in `requirements.txt` and `frontend/package.json`.
