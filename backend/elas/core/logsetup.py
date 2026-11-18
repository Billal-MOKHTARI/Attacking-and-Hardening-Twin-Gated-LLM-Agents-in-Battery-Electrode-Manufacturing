"""Logging with redaction of keys and tokens (Section 18)."""

from __future__ import annotations

import logging
import re
from collections import deque
from datetime import datetime, timezone

# Patterns that look like secrets. Google API keys start with "AIza" and are 39 characters.
_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"sk-ant-[0-9A-Za-z_\-]{10,}"),
    re.compile(r"sk-[0-9A-Za-z]{20,}"),
    re.compile(r"(?i)(api[_-]?key|token|secret|authorization|password)([\"']?\s*[:=]\s*[\"']?)([^\s\"',;]{6,})"),
    re.compile(r"(?i)bearer\s+[0-9A-Za-z\-\._~\+/]{10,}=*"),
    re.compile(r"[0-9A-Za-z_\-]{20,}\.[0-9A-Za-z_\-]{20,}\.[0-9A-Za-z_\-]{10,}"),  # JWT-like
]
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@(?!plant\.local)[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_HOME = re.compile(r"/(home|users|Users)/[^/\s\"']+(/[^/\s\"']+)*")

_extra_secrets: set[str] = set()


def register_secret(value: str) -> None:
    """Register a secret value so that it is redacted wherever it appears."""
    if value and len(value) >= 6:
        _extra_secrets.add(value)


def redact(text: str) -> str:
    if not text:
        return text
    for s in list(_extra_secrets):
        if s in text:
            text = text.replace(s, "[REDACTED]")
    for p in _PATTERNS:
        if p.groups >= 3:
            text = p.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
        else:
            text = p.sub("[REDACTED]", text)
    text = _EMAIL.sub("[REDACTED-EMAIL]", text)
    text = _HOME.sub("<path>", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover
            return True
        record.msg = redact(msg)
        record.args = ()
        return True


class RingBufferHandler(logging.Handler):
    """Keeps recent log lines for the GUI (Settings, logging)."""

    def __init__(self, capacity: int = 2000) -> None:
        super().__init__()
        self.buffer: deque[dict] = deque(maxlen=capacity)

    def emit(self, record: logging.LogRecord) -> None:
        self.buffer.append({
            "time": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        })


ring_handler = RingBufferHandler()


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    has_stream = any(isinstance(h, logging.StreamHandler) and not isinstance(h, RingBufferHandler)
                     for h in root.handlers)
    if not has_stream:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)
    if ring_handler not in root.handlers:
        root.addHandler(ring_handler)
    for h in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in h.filters):
            h.addFilter(RedactingFilter())
    for noisy in ("httpx", "httpx2", "httpcore", "google_genai", "numba", "matplotlib", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def set_level(level: str) -> None:
    logging.getLogger().setLevel(level.upper())
