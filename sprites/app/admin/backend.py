"""Flush the backend's /resolved cache after a change here (#357, design
doc §4.4), so new sprite choices show up without waiting for the 7-day TTL.

Uses the backend's existing ``DELETE /admin/cache/pokemon`` (``?ids=`` or
``?all=true``, ``X-Admin-Secret``). The backend caches per Pokémon ID, and
a species' row also holds its varieties and forms, so a change to one key
evicts both its own Pokémon and its species' default Pokémon.

A flush never fails the change that caused it: the result is reported
("ok", "skipped: …", "failed: …") and the cache expires on its own anyway.
"""

from __future__ import annotations

import logging
import sqlite3

import httpx

from app.config import Settings

TIMEOUT = 10.0

logger = logging.getLogger(__name__)


def pokemon_ids(conn: sqlite3.Connection, key: str) -> list[int]:
    """Backend cache IDs affected by a change to ``key``."""
    row = conn.execute("SELECT pokemon_id, species_id FROM pokemon_key WHERE key = ?", (key,)).fetchone()
    if row is None:
        return []
    ids = {row[0]} if row[0] is not None else set()
    ids.update(r[0] for r in conn.execute(
        "SELECT pokemon_id FROM pokemon_key WHERE species_id = ? AND is_default = 1 AND is_pokemon = 1"
        " AND pokemon_id IS NOT NULL", (row[1],)))
    return sorted(ids)


ITEMS_NOT_CACHED = "skipped: items are not cached"


def flush_misc(settings: Settings, *, transport: httpx.BaseTransport | None = None) -> str:
    """Drop the backend's misc copy (#418, design doc §4.6): ``DELETE
    /admin/cache/misc``. The backend reads item sprites live, so item
    changes need no flush (``ITEMS_NOT_CACHED``)."""
    result = _delete(settings, "/admin/cache/misc", [], transport=transport)
    level = logging.WARNING if result.startswith("failed") else logging.INFO
    logger.log(level, "backend misc cache flush: %s", result)
    return result


def flush(settings: Settings, ids: list[int] | None = None, *, transport: httpx.BaseTransport | None = None) -> str:
    """Evict ``ids`` from the backend cache, or everything when ``ids`` is None."""
    result = _flush(settings, ids, transport=transport)
    what = "everything" if ids is None else f"Pokémon {ids}"
    level = logging.WARNING if result.startswith("failed") else logging.INFO
    logger.log(level, "backend cache flush (%s): %s", what, result)
    return result


def _flush(settings: Settings, ids: list[int] | None, *, transport: httpx.BaseTransport | None) -> str:
    if ids is not None and not ids:
        return "skipped: nothing to evict"
    params: list[tuple[str, str | int]] = [("all", "true")] if ids is None else [("ids", i) for i in ids]
    return _delete(settings, "/admin/cache/pokemon", params, transport=transport)


def _delete(settings: Settings, route: str, params: list, *, transport: httpx.BaseTransport | None) -> str:
    if not settings.backend_url or not settings.backend_admin_secret:
        return "skipped: BACKEND_URL or BACKEND_ADMIN_SECRET not set"
    try:
        with httpx.Client(timeout=TIMEOUT, transport=transport) as client:
            resp = client.delete(f"{settings.backend_url.rstrip('/')}{route}",
                                 params=params, headers={"X-Admin-Secret": settings.backend_admin_secret})
    except httpx.HTTPError as exc:
        return f"failed: {exc.__class__.__name__}: {exc}"
    if resp.status_code != 200:
        return f"failed: HTTP {resp.status_code}"
    try:
        deleted = resp.json().get("deleted")
    except (ValueError, AttributeError):
        deleted = None
    if deleted is None:
        return "ok"
    return f"ok ({deleted} cached row{'' if deleted == 1 else 's'} evicted)"
