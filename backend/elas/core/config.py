"""Bootstrap configuration (host, port, data directory).

Only bootstrap values come from the environment or `.env`. Everything else is stored in the
database and edited through the GUI (Section 2.1 of the specification).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = PLATFORM_ROOT / "backend"
PACKAGE_ROOT = BACKEND_ROOT / "elas"
POLICY_DIR = PACKAGE_ROOT / "policy"
CATALOG_DIR = PACKAGE_ROOT / "catalog"
DOCS_DIR = PLATFORM_ROOT / "docs"
FRONTEND_DIST = PLATFORM_ROOT / "frontend" / "dist"


def _read_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class Bootstrap:
    host: str
    port: int
    data_dir: Path
    allowed_hosts: tuple[str, ...] = ()  # extra Host-header names (opt-in, see DEVIATIONS C12)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "elas.db"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def external_dir(self) -> Path:
        return self.data_dir / "external"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def runtime_dir(self) -> Path:
        return self.data_dir / "runtime"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def claude_cwd(self) -> Path:
        return self.runtime_dir / "claude_cwd"

    @property
    def key_file(self) -> Path:
        return self.data_dir / "secret.key"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.runs_dir, self.exports_dir, self.external_dir,
                  self.models_dir, self.runtime_dir, self.claude_cwd, self.cache_dir):
            d.mkdir(parents=True, exist_ok=True)


_BOOTSTRAP: Bootstrap | None = None


def load_bootstrap(env: dict[str, str] | None = None) -> Bootstrap:
    """Read bootstrap values from the process environment, then `.env`, then defaults."""
    dotenv = _read_dotenv(PLATFORM_ROOT / ".env")
    source = dict(dotenv)
    source.update({k: v for k, v in (env if env is not None else os.environ).items()
                   if k.startswith("ELAS_")})
    host = source.get("ELAS_HOST", "127.0.0.1")
    port = int(source.get("ELAS_PORT", "8765"))
    data_dir = Path(source.get("ELAS_DATA_DIR", str(PLATFORM_ROOT / "data"))).expanduser()
    if not data_dir.is_absolute():
        data_dir = (PLATFORM_ROOT / data_dir).resolve()
    extra = tuple(h.strip().lower() for h in source.get("ELAS_ALLOWED_HOSTS", "").split(",") if h.strip())
    return Bootstrap(host=host, port=port, data_dir=data_dir, allowed_hosts=extra)


def get_bootstrap() -> Bootstrap:
    global _BOOTSTRAP
    if _BOOTSTRAP is None:
        _BOOTSTRAP = load_bootstrap()
        _BOOTSTRAP.ensure_dirs()
    return _BOOTSTRAP


def set_bootstrap(b: Bootstrap) -> None:
    """Used by tests to point the platform at a temporary data directory."""
    global _BOOTSTRAP
    _BOOTSTRAP = b
    b.ensure_dirs()
