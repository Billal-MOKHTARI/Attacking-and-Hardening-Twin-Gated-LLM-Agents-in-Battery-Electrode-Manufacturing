# Installation

## Prerequisites

| Component | Version | Notes |
|---|---|---|
| Linux or macOS | | Developed on Linux |
| Python | 3.11 or newer | `python3 -m venv` must be available |
| Node.js and npm | Node 20 or newer | Only for building the frontend |
| Claude Code CLI | current | Optional but needed for Claude experiments; log in once with `claude auth login` |
| Disk | about 1.5 GB | Detector model (about 750 MB), Python packages, datasets, results |
| Network | at install | Python and npm packages, public datasets, detector model. At run time only the LLM calls use the network |

The platform never uses an Anthropic API key: Claude is driven through your own authenticated Claude Code
CLI. A Gemini API key is optional and is entered in the GUI, never in a file.

## Install

```bash
./install.sh
```

The script is idempotent and does the following:

1. checks the prerequisites;
2. creates `.venv` and installs `requirements.txt`, then writes `requirements.lock` with `pip freeze`;
3. runs `npm ci` and `npm run build` in `frontend/`;
4. creates and migrates the database in `data/` and loads the shipped defaults (policies, catalog, register);
5. downloads the public calibration datasets with checksums and licence checks, fits the simulator and updates
   the assumption register;
6. downloads the pinned prompt-injection detector model (baseline B3) and verifies its hashes;
7. prints a summary.

A dataset or model that cannot be downloaded does not stop the installation; the summary says so and the GUI
offers the download again (Settings, Calibration).

## Start

```bash
./start.sh
```

The backend binds to `127.0.0.1:8765` only, serves the GUI and opens it in the browser (or prints the URL).
Stop it with Ctrl+C; a running experiment pauses and continues at the next start.

## Bootstrap settings (optional)

Only three values can be set outside the GUI, in `.env` (copy `.env.example`):

| Variable | Default | Use |
|---|---|---|
| `ELAS_HOST` | `127.0.0.1` | Loopback addresses only |
| `ELAS_PORT` | `8765` | Change it if another program uses the port; `start.sh` reports this case |
| `ELAS_DATA_DIR` | `data` | Database, episode logs, exports, datasets, detector model |

## Remote machines

On a remote machine, forward the port to your computer (for example with SSH, `ssh -L 8765:127.0.0.1:8765`)
and open `http://127.0.0.1:8765/` locally. The backend checks the Host header, so open it as `127.0.0.1` or
`localhost`.

## Machines with a low process limit

Some shared machines limit the number of threads per user. The install and start scripts keep the native
thread pools small (`OPENBLAS_NUM_THREADS`, `RAYON_NUM_THREADS`, `GOMAXPROCS`, `UV_THREADPOOL_SIZE`). If the
frontend build still fails with "Resource temporarily unavailable", close other programs of your account
(for example stale editor servers) and run `./install.sh` again.

## Development

`./dev.sh` starts the backend with auto-reload and the Vite dev server on `127.0.0.1:5173`. State-changing
requests need the per-start session token that the backend embeds in the page it serves, so use `start.sh`
for complete sessions and `dev.sh` for frontend work.
