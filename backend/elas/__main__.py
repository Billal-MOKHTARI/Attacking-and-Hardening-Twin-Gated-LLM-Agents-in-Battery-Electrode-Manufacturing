"""Start the ELAS Lab server (`python -m elas`, used by start.sh). Binds to the loopback interface only."""

from __future__ import annotations

import sys

import uvicorn

from .core.config import get_bootstrap

LOOPBACK = ("127.0.0.1", "localhost", "::1")


def main() -> int:
    b = get_bootstrap()
    if b.host not in LOOPBACK:
        print("ELAS_HOST must be a loopback address; the platform binds to 127.0.0.1 only.", file=sys.stderr)
        return 2
    uvicorn.run("elas.app:create_app", factory=True, host=b.host, port=b.port, workers=1,
                log_level="warning", ws_ping_interval=20, ws_ping_timeout=20, server_header=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
