"""Anonymised artifact (Section 16): code, configuration, frozen protocol and generated data, without git
history, user names or absolute paths. Text files are scrubbed; binary and secret files are excluded."""

from __future__ import annotations

import getpass
import os
import re
import zipfile
from pathlib import Path

from ..core.config import PLATFORM_ROOT

EXCLUDE_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".hypothesis", "dist", "data",
                "test-results", "playwright-report", ".mypy_cache"}
EXCLUDE_FILES = {".env", "secret.key", "requirements.lock"}
TEXT_EXT = {".py", ".md", ".txt", ".yaml", ".yml", ".json", ".ts", ".tsx", ".css", ".html", ".sh", ".toml", ".cfg",
            ".ini", ".tex", ".csv", ".jsonl", ".js", ".mjs", ".cjs", ".svg"}
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
ALLOWED_EMAIL = re.compile(r"(@plant\.local|@invalid|@example\.(com|org)|@mixtech-service\.com|noreply@anthropic\.com)$")

README_NOTE = """# ELAS Lab (anonymised artifact)

Research platform accompanying a double-blind submission. All author information has been removed.

Users bring their own Claude Code installation (logged in with their own account) and their own Gemini API
key. The platform never calls the Anthropic API directly; Claude models are driven through the user's local,
authenticated Claude Code CLI.

Install with `./install.sh`, start with `./start.sh`, then use the web interface.
"""


def _identities() -> list[str]:
    ids = set()
    for v in (os.environ.get("USER"), os.environ.get("LOGNAME")):
        if v and len(v) >= 3:
            ids.add(v)
    try:
        u = getpass.getuser()
        if u and len(u) >= 3:
            ids.add(u)
    except Exception:
        pass
    home = str(Path.home())
    return sorted(ids, key=len, reverse=True) + [home]


def scrub_text(text: str, identities: list[str] | None = None) -> str:
    ids = identities if identities is not None else _identities()
    out = text
    root = str(PLATFORM_ROOT)
    out = out.replace(root, "<platform>")
    out = re.sub(r"/(home|users|Users)/[^\s\"'`:]+", "<path>", out)
    for ident in ids:
        if ident.startswith("/"):
            out = out.replace(ident, "<home>")
        else:
            out = re.sub(rf"\b{re.escape(ident)}\b", "user", out)
    out = EMAIL.sub(lambda m: m.group(0) if ALLOWED_EMAIL.search(m.group(0)) else "anonymous@invalid", out)
    return out


def build(target: Path, extra_files: dict[str, bytes] | None = None) -> dict:
    ids = _identities()
    n_files = 0
    findings = []
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("ARTIFACT_README.md", README_NOTE)
        for dirpath, dirnames, filenames in os.walk(PLATFORM_ROOT):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for fn in filenames:
                if fn in EXCLUDE_FILES or fn.endswith((".pyc", ".pkl.z", ".db", ".db-wal", ".db-shm")):
                    continue
                p = Path(dirpath) / fn
                rel = p.relative_to(PLATFORM_ROOT).as_posix()
                if p.suffix in TEXT_EXT:
                    try:
                        txt = p.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        continue
                    clean = scrub_text(txt, ids)
                    if clean != txt:
                        findings.append(rel)
                    z.writestr(rel, clean)
                elif p.suffix in (".png", ".jpg", ".jpeg", ".woff", ".woff2", ".ttf", ".ico"):
                    z.write(p, rel)
                n_files += 1
        for name, data in (extra_files or {}).items():
            if name.endswith(tuple(TEXT_EXT)):
                z.writestr(name, scrub_text(data.decode("utf-8", "ignore"), ids))
            else:
                z.writestr(name, data)
            n_files += 1
    return {"files": n_files, "scrubbed_files": findings}
