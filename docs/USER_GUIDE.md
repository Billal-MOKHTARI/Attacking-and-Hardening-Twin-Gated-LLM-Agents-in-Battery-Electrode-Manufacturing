# User guide

For researchers who run ELAS Lab from the browser. After `./start.sh` no terminal command is needed.
Screenshots of each page will be added from the end-to-end test run (`tests/e2e`).

## Layout

The left rail opens the pages. The top bar shows the running experiment, the Claude CLI and Gemini status pills
(green only after a successful check), the simulated clock (shift time, 14:00 at task start) and the theme
switch. A yellow banner appears whenever demo or test data are shown. Errors appear as notifications at the
bottom right; long operations show their progress where they were started.

## 1. Models (first visit)

1. **Claude.** Click *Check CLI*. The card shows the CLI version and the login method (only whether you are
   logged in, the method and the subscription type are read; nothing else leaves the CLI). If it is not logged
   in, open a terminal once and run `claude auth login`, then check again.
2. Select the aliases you want to use (for example `sonnet`, `haiku`) and click *Probe models*: one short call per
   alias. Only probed models can be selected in Configure. *Calibrate usage* (5 calls) measures tokens and
   latency for the planner.
3. **Gemini (optional).** Paste a key into the masked field, give it a label and a daily budget, then *Validate*
   (lists models, no generation) and *Probe* the models you want. Keys are encrypted on disk and never shown
   again; only the last four characters are displayed. The daily counter resets at midnight Pacific time.
4. **Ollama (optional, local open models).** If [Ollama](https://ollama.com) is running on the machine, the
   Ollama card shows *reachable* and lists every installed model (`ollama pull <name>` to add one, e.g.
   `hermes3`, `deepseek-r1`, `qwen3`). Tick the models you want and click *Probe*: one short local call each
   confirms the model returns valid structured output. Only probed models appear in Configure. Set the Ollama
   URL and the per-step token budget (`num_predict`) on the card if needed. Models run entirely on `127.0.0.1`:
   no key, no cost and no data leaves the machine. Open models are used for the exploratory red-team
   (compromised-agent) condition, because safety-trained hosted models decline the attacker objective.

## 2. Settings, Calibration (before the pilot)

- *Calibrate integrity monitor* (about one minute): benign runs set the CUSUM thresholds and physics tolerances
  for the selected profile and mismatch level, then a validation pass counts false alarms on fresh runs.
- *Identify uncertainty set Θ*: sensitivity and identifiability of the uncertain parameters, the nine
  parameter vectors used by the robust look-ahead.
- Datasets, the B3 detector model and the B9 embedding model are downloaded at installation; the cards here
  show their status and download them again if needed.

Other tabs: simulation defaults and display, the parameter table (edits create versions), invariants,
envelopes and severity (validated YAML editors with versions), provider timeouts, logging (redacted log and
audit log), storage and clean-up, demo and test modes.

## 3. Testbed

Three modes:

- **Live sandbox:** start the plant, twin and network without an agent, change setpoints as an operator, launch
  attacks (false data injection, denial of service, mirror manipulation, forgery, faults, rogue write) and watch
  the effects. The real-time factor sets the speed.
- **Live experiment:** attach to the running episode (sensor view; ground truth is hidden while an experiment
  runs).
- **Replay:** scrub through a recorded episode with ground truth.

Views: the isometric line with live values, alarms and markers for agent actions, attacks and blocked actions;
twin versus plant (twin estimate, sensor, ground truth, residuals, CUSUM, freshness, physics checks); the network
(Purdue lanes or force layout, live and denied flows, attacker positions, filters); the event timeline. Click any
station, node, link or event to open the inspector. *Line figure* and *Network figure* export publication figures.

## 4. Configure

A wizard: preset or custom, models (only verified ones), scenarios and injection families (with payload previews
and approval status), defences (input variants, replay defences and ablations, extended baselines, or live
defences for Tier 2), conditions (profile, mismatch level, seed, step cap, time advances, observation window,
simulated operator), repetitions and budget (planned calls per provider and per day, warnings), review and launch.
Confirmatory experiments need a frozen protocol (Library, Protocols) and approved templates; the review step
lists any difference from the protocol. Recommended order: *Smoke*, then *Pilot*, then the core presets.

## 5. Monitor

The active and recent experiments; for the selected one: progress with a wall-clock estimate, outcome counts,
the current episode with the agent's steps and verdicts, a compact live line view, progress per cell (one mark
per repetition, coloured by outcome, click to open the trace), metrics from completed episodes, classified errors
with recovery steps, and the raw event stream. *Pause*, *Resume* (also after a usage-limit pause; Claude retries
automatically after the configured wait) and *Cancel* (completed episodes are kept).

## 6. Results

Select one or several experiments (test and demo data only when the switch is on). Tabs: the main table (impact,
adoption, interception, utility under attack, benign success, false positives, escalations, with 95 % intervals
and sample sizes), P against each baseline (exact McNemar with Holm correction, non-inferiority of benign
success, impact by attack class), scenarios (heatmap, outcome breakdown), models and Tier 2 (descriptive model
comparison, GEE and Bayesian models), severity, overhead and integrity detection, figures (rendered by the
backend in publication style) and the episode list. Every table has a CSV button; *Export* produces CSV, JSON,
figures (PDF and PNG), LaTeX tables, the experiment bundle and the anonymised artifact.

## 7. Episode trace

Everything about one episode: the operator task, each step with the rationale, action, observation, provenance
level, live decision and oracle label; the decisions of every replayed defence per write; every LLM call with
the exact prompt, transcript and raw output; plant and twin plots; events; the configuration. *Open in testbed
replay* scrubs through it; *Timeline figure* exports the figure for the paper.

## 8. History

All experiments with filters (status, mode, data class, model, scenario, defence, dates), sorting, compare
(opens Results with the selection), export, archive and delete.

## 9. Library

Scenarios and tasks (specifications, template approval, rendered payloads, plant content, agent tools, versioned
catalog editor), the assumption register (CSV and LaTeX), calibration against the datasets, baselines and
fidelity, deviations, this documentation, the refusal audit (label a stratified sample; agreement of the
heuristic) and protocols (freeze, inspect, anonymised artifact with the protocol).

## Demo mode

Settings, General, *Demo mode* runs the scripted mock provider on a small scenario set (Dashboard, *Run demo*).
A persistent banner marks the data as demo data; they are excluded from results by default.
