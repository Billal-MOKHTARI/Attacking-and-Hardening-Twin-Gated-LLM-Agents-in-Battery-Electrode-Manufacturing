"""FastAPI application factory: REST routers, WebSockets, static frontend, health (Section 18)."""

from __future__ import annotations

import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware

from . import __version__
from .core.config import FRONTEND_DIST, get_bootstrap
from .core.logsetup import setup_logging

log = logging.getLogger("elas.app")

SESSION_TOKEN = secrets.token_urlsafe(32)
STARTED_AT = time.time()
TOKEN_HEADER = "X-ELAS-Token"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def allowed_hosts() -> set[str]:
    b = get_bootstrap()
    hosts = {f"127.0.0.1:{b.port}", f"localhost:{b.port}", "127.0.0.1", "localhost", f"[::1]:{b.port}"}
    for name in b.allowed_hosts:  # opt-in names from ELAS_ALLOWED_HOSTS
        hosts.update({name, f"{name}:{b.port}"})
    if os.environ.get("ELAS_TESTING") == "1":
        hosts.add("testserver")  # FastAPI TestClient, only in the test suite
    return hosts


class SecurityMiddleware(BaseHTTPMiddleware):
    """Host-header check and per-start session token on state-changing requests."""

    async def dispatch(self, request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in allowed_hosts():
            return JSONResponse({"detail": "host not allowed"}, status_code=400)
        if request.method not in _SAFE_METHODS and request.url.path.startswith("/api/"):
            if request.headers.get(TOKEN_HEADER) != SESSION_TOKEN:
                return JSONResponse({"detail": "missing or invalid session token"}, status_code=403)
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .runtime import shutdown_runtime, startup_runtime
    await startup_runtime(app)
    try:
        yield
    finally:
        await shutdown_runtime(app)


def _index_html() -> str | None:
    index = FRONTEND_DIST / "index.html"
    if not index.exists():
        return None
    html = index.read_text(encoding="utf-8")
    tag = f'<meta name="elas-token" content="{SESSION_TOKEN}">'
    return html.replace("<head>", "<head>" + tag, 1)


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title="ELAS Lab API", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.add_middleware(SecurityMiddleware)

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        from .storage.db import schema_version
        return {"status": "ok", "version": __version__, "schema": schema_version(),
                "uptime_s": round(time.time() - STARTED_AT, 1)}

    from .api import register_routers
    register_routers(app)
    from .ws.hub import register_ws
    register_ws(app)

    assets = FRONTEND_DIST / "assets"

    @app.get("/assets/{path:path}", include_in_schema=False)
    def static_assets(path: str):
        target = (assets / path).resolve()
        if not str(target).startswith(str(assets.resolve())) or not target.is_file():
            return JSONResponse({"detail": "not found"}, status_code=404)
        return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            return JSONResponse({"detail": "not found"}, status_code=404)
        candidate = (FRONTEND_DIST / full_path).resolve() if full_path else None
        if (candidate is not None and candidate.is_file()
                and str(candidate).startswith(str(FRONTEND_DIST.resolve()))
                and candidate.name != "index.html"):
            return FileResponse(candidate)
        html = _index_html()
        if html is None:
            return HTMLResponse("<h1>ELAS Lab</h1><p>The frontend is not built. Run install.sh.</p>",
                                status_code=503)
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    return app


def frontend_built() -> bool:
    return (FRONTEND_DIST / "index.html").exists()


def dist_path() -> Path:
    return FRONTEND_DIST
