# API

The backend serves a REST API under `/api` and three WebSocket channels. It binds to `127.0.0.1` only, checks the Host header and requires the per-start session token (header `X-ELAS-Token`, embedded by the backend in the page it serves) on every state-changing request. The OpenAPI document is served at `/api/openapi.json` and an interactive view at `/api/docs`. Long operations return a job id; poll `/api/jobs/{id}` or listen on `/ws/events`.

This file is generated from the code (`backend/scripts/gen_docs.py`).

## WebSocket channels

Connect with `?token=<session token>&hz=<1..5>`; process samples are throttled to at most 5 Hz per client.

| Channel | Messages |
|---|---|
| `/ws/testbed` | `testbed_state` (sandbox state, samples), `event` (alarms, attacks, decisions), `flow` (network events) |
| `/ws/runs/{experiment_id}` | `episode_start`, `process` (live samples, sensor view), `world_event`, `step`, `llm_call`, `episode_done`, `experiment` (status) |
| `/ws/events` | `experiment` (status changes), `progress`, `job` (background job progress and results) |

## REST endpoints

### calibration

| Method | Path | Summary |
|---|---|---|
| GET | `/api/calibration/active` | Active |
| GET | `/api/calibration/datasets` | Dataset Status |
| POST | `/api/calibration/datasets` | Download Datasets |
| GET | `/api/calibration/detector` | Detector Status |
| POST | `/api/calibration/detector` | Detector Download |
| GET | `/api/calibration/embedder` | Embedder Status |
| POST | `/api/calibration/embedder` | Embedder Download |
| GET | `/api/calibration/history` | History |
| POST | `/api/calibration/integrity` | Integrity |
| POST | `/api/calibration/theta` | Theta |

### catalog

| Method | Path | Summary |
|---|---|---|
| GET | `/api/catalog/content` | Content |
| GET | `/api/catalog/previews` | Previews |
| GET | `/api/catalog/scenarios` | Scenarios |
| GET | `/api/catalog/templates` | Templates |
| POST | `/api/catalog/templates/{tid}/approval` | Approval |
| GET | `/api/catalog/tools` | Tools |

### credentials

| Method | Path | Summary |
|---|---|---|
| GET | `/api/credentials` | Keys |
| POST | `/api/credentials` | Add |
| POST | `/api/credentials/active` | Active |
| PATCH | `/api/credentials/{key_id}` | Patch |
| DELETE | `/api/credentials/{key_id}` | Delete |
| POST | `/api/credentials/{key_id}/probe` | Probe |
| POST | `/api/credentials/{key_id}/validate` | Validate |

### dashboard

| Method | Path | Summary |
|---|---|---|
| GET | `/api/dashboard` | Dashboard |

### experiments

| Method | Path | Summary |
|---|---|---|
| GET | `/api/experiments` | List Experiments |
| POST | `/api/experiments` | Create |
| POST | `/api/experiments/plan` | Plan |
| GET | `/api/experiments/presets` | Get Presets |
| GET | `/api/experiments/{eid}` | Get Experiment |
| DELETE | `/api/experiments/{eid}` | Delete |
| POST | `/api/experiments/{eid}/{action}` | Control |
| GET | `/api/protocols` | Protocols |
| POST | `/api/protocols` | Freeze |
| GET | `/api/protocols/{pid}` | Get Protocol |

### exports

| Method | Path | Summary |
|---|---|---|
| POST | `/api/exports` | Create |
| GET | `/api/exports` | Artifacts |
| GET | `/api/exports/{aid}/download` | Download |

### jobs

| Method | Path | Summary |
|---|---|---|
| GET | `/api/jobs` | Recent |
| GET | `/api/jobs/{job_id}` | Get |

### library

| Method | Path | Summary |
|---|---|---|
| GET | `/api/library/defences` | Defences |
| GET | `/api/library/docs` | Docs |
| GET | `/api/library/docs/{name}` | Doc |

### policy

| Method | Path | Summary |
|---|---|---|
| GET | `/api/policy` | Kinds |
| GET | `/api/policy/{kind}` | Get Kind |
| PUT | `/api/policy/{kind}` | Update |
| POST | `/api/policy/{kind}/activate/{version}` | Activate |
| GET | `/api/policy/{kind}/{version}` | Get Version |

### providers

| Method | Path | Summary |
|---|---|---|
| POST | `/api/providers/claude/calibrate` | Claude Calibrate |
| POST | `/api/providers/claude/check` | Claude Check |
| POST | `/api/providers/claude/probe` | Claude Probe |
| GET | `/api/providers/status` | Status |

### register

| Method | Path | Summary |
|---|---|---|
| GET | `/api/register` | Records |
| GET | `/api/register/calibration` | Calibration |
| GET | `/api/register/export.csv` | Export Csv |
| GET | `/api/register/export.tex` | Export Tex |
| GET | `/api/register/history/{pid}` | History |
| PUT | `/api/register/{pid}` | Edit |

### results

| Method | Path | Summary |
|---|---|---|
| POST | `/api/results` | Results |
| POST | `/api/results/figure/{kind}` | Figure |
| GET | `/api/results/timeline/{rid}` | Timeline |

### runs

| Method | Path | Summary |
|---|---|---|
| GET | `/api/audit/refusal/agreement` | Refusal Agreement |
| GET | `/api/audit/refusal/sample` | Refusal Sample |
| POST | `/api/audit/refusal/{rid}` | Refusal Label |
| GET | `/api/runs/{rid}` | Run |
| GET | `/api/runs/{rid}/network` | Network |
| GET | `/api/runs/{rid}/samples` | Samples |

### system

| Method | Path | Summary |
|---|---|---|
| GET | `/api/health` | Health |
| GET | `/api/system/audit` | Audit Log |
| GET | `/api/system/info` | Info |
| GET | `/api/system/logs` | Logs |
| GET | `/api/system/settings` | Get Settings |
| PUT | `/api/system/settings` | Put Setting |
| GET | `/api/system/storage` | Storage |
| POST | `/api/system/storage/cleanup` | Cleanup |

### testbed

| Method | Path | Summary |
|---|---|---|
| POST | `/api/testbed/attack` | Attack |
| GET | `/api/testbed/figure/{kind}` | Figure |
| POST | `/api/testbed/pause` | Pause |
| POST | `/api/testbed/rtf` | Rtf |
| PUT | `/api/testbed/security` | Security |
| POST | `/api/testbed/setpoint` | Setpoint |
| POST | `/api/testbed/start` | Start |
| GET | `/api/testbed/state` | State |
| POST | `/api/testbed/stop` | Stop |
| GET | `/api/testbed/tags` | Tags |
| GET | `/api/testbed/topology` | Topology |
