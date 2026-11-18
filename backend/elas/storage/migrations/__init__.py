"""Versioned schema migrations. Append new migrations; never edit applied ones."""

from __future__ import annotations

from typing import Callable

from sqlalchemy.engine import Engine


def _m0001_initial(engine: Engine) -> None:
    from ..models import Base
    Base.metadata.create_all(engine)


MIGRATIONS: list[tuple[str, Callable[[Engine], None]]] = [
    ("0001_initial", _m0001_initial),
]
