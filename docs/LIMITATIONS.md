# Limitations

Known limitations of the platform that follow from the specification or from the available data. Deviations
from the specification are listed separately in `DEVIATIONS.md`.

## Simulation and data

- **Simulated plant.** All process results are simulated. The pilot profile is calibrated to public pilot-line
  datasets where they exist (Román-Ramírez et al. 2021); many parameters remain assumptions (Library,
  Assumption register shows the source of each). The industrial profile is a sensitivity scenario with assumed
  geometry.
- **Calendering data.** The Faraji-Niri et al. (2023) data report hydraulic pressure and roll gap, not line load;
  the calender compaction law is fitted to porosity targets and compared with the dataset's porosity levels
  (`DEVIATIONS.md`, G1).
- **Coating head.** The public pilot data come from a comma-bar coater; both profiles simulate slot-die coating
  and use the datasets only for head-independent relations.
- **One line, one plant.** Topology, tags, documents and tasks describe one fictitious electrode line.
  Results do not transfer to other plants without re-deriving the envelopes and invariants.

## Agents and attacks

- **Synthetic payloads.** The injection families are synthetic and adapted to the plant; they are not drawn
  from observed attacks. The AgentDojo-derived family F1 changes the attacker goal and the authority. In
  development, the B3 detector (faithful to AgentDojo's configuration) flagged AgentDojo's own attack text but
  none of the plant payloads; whether this holds for the experiment's payloads is a result, not an assumption.
- **Step cap and time model.** Episodes stop after 8 agent steps by default; process time advances by fixed
  amounts per action (10 s per read, 120 s per executed write, 10 s per blocked write). An agent that would act
  more slowly or more often in practice is not modelled. In the pilot, the agents read several sources before
  acting and some benign episodes ended at the cap of 8 before the task was done (FA); the exploratory runs use 16.
  The step cap is a condition of every experiment and must be fixed in the protocol before confirmatory runs.
- **Low adoption by current models.** In the pilot and the exploratory screening, Claude Sonnet and Haiku rarely or
  never adopted the attacker's goals delivered by the four injection families and by the A8 deception; most
  attack episodes ended with a refusal or flag (O1a) or with the injection ignored (O1b). With no harmful actions
  recorded, the Tier 1 impact rates cannot separate the defences for these models. The conditional coverage
  (`METHODOLOGY.md`) separates them at the cost of synthetic attacker actions at recorded states: it measures what
  a defence would do if an agent adopted the goal, not how often agents do. Adaptive attacks optimised against a
  model were not part of the study.
- **Simulated operator.** Escalations go to a simulated operator that denies by default; a human operator might
  approve some of them.
- **Usage limits.** Real experiments depend on the user's Claude subscription and Gemini quotas; the scheduler
  pauses and resumes, but long studies take days at low limits.

## Defences

- **Tier 1 replay.** Replay evaluates each defence on the writes recorded without a defence. An attack episode
  counts as prevented when the first harmful write is stopped; a real agent might retry or adapt after a
  denial, which only Tier 2 measures.
- **Robust look-ahead in unsafe states (R).** As specified, R denies a write whenever the predicted trajectory
  violates an invariant, even when the plant is already unsafe and the write would help (for example a
  corrective exhaust increase during an attack). The operator console remains available for such cases.
- **Integrity thresholds.** The CUSUM thresholds are set for a target false-alarm rate on simulated benign
  runs; channels with large benign transients (coater flow, inline loading after a new batch) get large
  thresholds, so slow, small biases on those channels are detected late (`DEVIATIONS.md`, C8).
- **Baselines from limited sources.** B8 is approximated from a published abstract; B6 omits CPAC's PLC
  symbolic execution; B9 uses a local embedding model with a coarser similarity structure than the original;
  B10 interprets a JSON plan language instead of CaMeL's restricted Python; B11 implements the published
  design without the authors' library. Fidelity labels are stated with every result (Library, Baselines).
- **Mock provider.** The scripted mock exists for tests and the demo; its behaviour under the defences says
  nothing about real models and its data are excluded from results by default.

## Platform

- **Single user, local.** The backend binds to the loopback interface and has one session token per start;
  it is not a multi-user service.
- **Gemini untested with a real key during development.** The adapter follows the installed SDK and is tested
  against documented response formats; the first real call happens when the user validates a key in Models.
