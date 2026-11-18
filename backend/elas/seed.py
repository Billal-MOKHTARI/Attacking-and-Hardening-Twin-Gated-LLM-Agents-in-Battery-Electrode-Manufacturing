"""Seeding of shipped defaults into the database (policies, catalog, assumption register).

Shipped files under `policy/` and `catalog/` are loaded once. Later edits happen through the
GUI and create new versions (Section 2.3).
"""

from __future__ import annotations

import logging

log = logging.getLogger("elas.seed")


def seed_defaults() -> None:
    from .policy_store import seed_policies
    from .sim.register import seed_register
    from .catalog_store import seed_catalog
    seed_policies()
    seed_register()
    seed_catalog()
