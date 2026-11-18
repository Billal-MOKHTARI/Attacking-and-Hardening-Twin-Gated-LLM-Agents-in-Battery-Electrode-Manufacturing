"""Library: documentation viewer (docs/*.md), deviations, baselines and fidelity."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..core.config import DOCS_DIR
from ..gates.base import all_defences

router = APIRouter(prefix="/api/library", tags=["library"])


@router.get("/docs")
def docs() -> list[dict]:
    out = []
    for p in sorted(DOCS_DIR.glob("*.md")):
        first = p.read_text(encoding="utf-8").splitlines()[:1]
        out.append({"name": p.name, "title": (first[0].lstrip("# ").strip() if first else p.stem), "bytes": p.stat().st_size})
    return out


@router.get("/docs/{name}")
def doc(name: str) -> dict:
    p = (DOCS_DIR / name).resolve()
    if not str(p).startswith(str(DOCS_DIR.resolve())) or p.suffix != ".md" or not p.exists():
        raise HTTPException(404, "document not found")
    return {"name": p.name, "content": p.read_text(encoding="utf-8")}


@router.get("/defences")
def defences() -> list[dict]:
    return all_defences()
