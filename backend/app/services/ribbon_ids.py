"""Ribbon IDs (#491): the IDs the app stored before #490 → today's.

``shared/ribbons.json`` (the app's ribbon catalog, #490) has two maps:
``legacyIds`` (old ID → today's) and ``retiredIds`` (old IDs of ribbons that
don't exist). The push/PUT/PATCH schemas run every incoming ribbon list
through :func:`normalize_ribbons`, so an app that hasn't updated can't bring
an old ID back after migration ``0012`` rewrote the stored ones.

Other IDs (today's, or any the file doesn't know) are kept as they are.
"""

from __future__ import annotations

import json
import logging
import os
from functools import lru_cache

logger = logging.getLogger(__name__)

_SHARED_DIR = os.environ.get("SHARED_DIR", "../shared")


@lru_cache(maxsize=1)
def _maps() -> tuple[dict[str, str], frozenset[str]]:
    path = os.path.join(_SHARED_DIR, "ribbons.json")
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError) as exc:
        logger.warning("ribbons: can't read %s (%s); ribbon IDs are stored as sent", path, exc)
        return {}, frozenset()
    return dict(raw.get("legacyIds", {})), frozenset(raw.get("retiredIds", {}))


def normalize_ids(ids: list[str], legacy: dict[str, str], retired: frozenset[str] | set[str]) -> list[str]:
    """Map legacy IDs, drop retired ones and duplicates; order kept."""
    out: list[str] = []
    for i in ids:
        if i in retired:
            continue
        i = legacy.get(i, i)
        if i not in out:
            out.append(i)
    return out


def normalize_ribbons(value: str | None) -> str | None:
    """A stored ribbon list (JSON text) with today's IDs. ``None`` and text
    that isn't a JSON list of strings come back unchanged, as does a list
    that needs no change (so its text isn't rewritten)."""
    if value is None:
        return None
    try:
        ids = json.loads(value)
    except ValueError:
        return value
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return value
    legacy, retired = _maps()
    fixed = normalize_ids(ids, legacy, retired)
    return value if fixed == ids else json.dumps(fixed, separators=(",", ":"))
