"""SQLite (WAL) engine, sessions and versioned migrations."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import get_bootstrap
from .migrations import MIGRATIONS

_engine: Engine | None = None
_Session: sessionmaker | None = None
_lock = threading.Lock()


def _on_connect(dbapi_conn, _record) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=10000")
    cur.close()


def get_engine() -> Engine:
    global _engine, _Session
    with _lock:
        if _engine is None:
            path = get_bootstrap().db_path
            path.parent.mkdir(parents=True, exist_ok=True)
            _engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False,
                                                                        "timeout": 30},
                                    pool_pre_ping=True)
            event.listen(_engine, "connect", _on_connect)
            _Session = sessionmaker(bind=_engine, expire_on_commit=False)
        return _engine


def reset_engine() -> None:
    """Dispose the engine (tests use it after switching the data directory)."""
    global _engine, _Session
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _Session = None


@contextmanager
def session_scope() -> Iterator[Session]:
    get_engine()
    assert _Session is not None
    s: Session = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def migrate() -> list[str]:
    """Apply pending migrations in order. Returns the applied version identifiers."""
    eng = get_engine()
    applied: list[str] = []
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT)"))
        done = {r[0] for r in conn.execute(text("SELECT version FROM schema_migrations"))}
    for version, fn in MIGRATIONS:
        if version in done:
            continue
        fn(eng)
        with eng.begin() as conn:
            conn.execute(text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :t)"),
                         {"v": version, "t": datetime.now(timezone.utc).isoformat()})
        applied.append(version)
    return applied


def schema_version() -> str | None:
    eng = get_engine()
    with eng.begin() as conn:
        try:
            rows = list(conn.execute(text("SELECT version FROM schema_migrations ORDER BY version")))
        except Exception:
            return None
    return rows[-1][0] if rows else None
