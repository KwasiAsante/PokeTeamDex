"""Switching the API between Neon and the local Postgres (#559, design:
docs/investigation/556-neon-quota-failover.md §3.3, §3.5).

A switch:
1. pauses writes and waits for the running ones (``write_gate``);
2. migrates the target database (``alembic upgrade head``), so a copy made
   before a schema change still matches the code;
3. points every new session at the target (``swap_engine``, which connects
   first);
4. saves the target as active in the state file, so a restart stays there;
5. resumes writes and posts to Discord.

With ``copy`` (the default, #560) step 2 starts by copying the data from the
database being left (``db_copy``: dump, restore, exact row-count check), so
nothing is lost: writes are paused, so the copy has every one. Without it the
target must already hold the data (the emergency move to the backup copy).
After a switch the in-memory catalog is written to the target's (empty)
catalog_cache.

A step that fails leaves the API on the database it was using.

A move to local without a copy marks the local data stale (#561):
``stale_since`` is the last backup's time, and the local id sequences jump
ahead (#569, ``db_reconcile``). Neon may then hold later writes: merge them
(``db_reconcile.reconcile``), or switch back with ``force``, which drops them.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings, settings
from app.core.write_gate import write_gate
from app.services.db_copy import CopyError, copy_database
from app.services.db_reconcile import open_id_gap_at
from app.services.db_state import DATABASES, database_url, last_backup_time, load_state, save_state
from app.services.notify import GREEN, RED, Notifier

logger = logging.getLogger(__name__)

DRAIN_TIMEOUT_S = 30
MIGRATE_TIMEOUT_S = 120
BACKEND_DIR = Path(__file__).resolve().parents[2]      # where alembic.ini lives

# Held by a switch, and by the monitor while it updates the state file, so
# neither overwrites the other's change (#561).
state_lock = asyncio.Lock()


class SwitchError(Exception):
    """The switch didn't happen; the API is still on the database it was using."""


def _alembic() -> str:
    """The ``alembic`` command, as start.sh runs it. Not ``python -m alembic``:
    run from the backend folder, its ``alembic/`` migrations folder would
    shadow the package."""
    beside_python = Path(sys.executable).with_name("alembic")
    return str(beside_python) if beside_python.exists() else (shutil.which("alembic") or "alembic")


async def migrate(url: str) -> None:
    """``alembic upgrade head`` on ``url`` (a subprocess: Alembic runs its
    own event loop)."""
    env = {**os.environ, "ALEMBIC_DATABASE_URL": url}
    proc = await asyncio.create_subprocess_exec(
        _alembic(), "upgrade", "head",
        cwd=BACKEND_DIR, env=env,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), MIGRATE_TIMEOUT_S)
    except asyncio.TimeoutError:
        proc.kill()
        raise SwitchError(f"migrating the target database took over {MIGRATE_TIMEOUT_S} s")
    if proc.returncode != 0:
        tail = out.decode(errors="replace").strip().splitlines()[-1:] or ["no output"]
        raise SwitchError(f"migrating the target database failed: {tail[0]}")


def _row_summary(counts: str) -> str:
    rows = [line.split("|") for line in counts.splitlines() if "|" in line]
    return f"{sum(int(n) for _, n in rows)} rows in {len(rows)} tables"


async def _persist_catalog() -> None:
    from app.services.catalog_service import catalog_service

    try:
        await catalog_service.persist_loaded()
    except Exception:
        logger.exception("writing the catalog to the new database failed; it refills on the next preload")


async def switch_database(to: str, *, copy: bool = True, force: bool = False,
                          cfg: Settings = settings, notifier: Notifier | None = None,
                          notify: bool = True) -> str:
    """Switch to ``to`` ('neon' | 'local'), copying the data there first
    unless ``copy`` is False. Returns a short message; raises SwitchError
    (still on the same database) or ValueError (bad request, or Neon while
    the local copy is stale and not ``force``). ``notify=False`` leaves the
    Discord messages to the caller (the automation, #561)."""
    from app.database import swap_engine

    if to not in DATABASES:
        raise ValueError(f"unknown database {to!r}: use 'neon' or 'local'")
    if to == "local" and not cfg.local_database_url:
        raise ValueError("LOCAL_DATABASE_URL isn't set")
    notifier = notifier or Notifier(cfg.discord_webhook_url)

    async with state_lock:
        state = load_state(cfg.db_state_path)
        if state.active == to:
            return f"already on {to}"
        if to == "neon" and state.stale_since and not force:
            raise ValueError(
                f"the local data dates from {state.stale_since} and Neon may hold later writes: "
                "merge them first with POST /admin/database/reconcile?apply=true, or switch "
                "with force=true, which replaces Neon's data with the local data (unless "
                "copy=false) and drops them"
            )
        url = database_url(cfg, to)
        if not await write_gate.pause(DRAIN_TIMEOUT_S):
            raise SwitchError(f"writes were still running after {DRAIN_TIMEOUT_S} s; nothing changed")
        copied = ""
        try:
            if copy:
                try:
                    counts = await copy_database(database_url(cfg, state.active), url)
                except CopyError as exc:
                    raise SwitchError(f"copying {state.active} to {to}: {exc}") from exc
                copied = f" Copied {_row_summary(counts)} first."
            await migrate(url)
            gap_opened = False
            if to == "local" and not copy:
                # A stale copy: keep its new ids clear of Neon's (#569).
                try:
                    await open_id_gap_at(url)
                    gap_opened = True
                except Exception:
                    logger.exception("couldn't open the id gap on the local copy; the next start retries")
            try:
                await swap_engine(url)
            except Exception as exc:
                raise SwitchError(f"couldn't connect to {to}: {exc.__class__.__name__}") from exc
            previous = state.active
            state.active = to
            state.switched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            state.sync_back_pending = False
            state.id_gap_opened = gap_opened
            state.stale_since = None if (copy or to == "neon") else (
                last_backup_time(cfg.backup_dir) or "unknown")
            if not save_state(cfg.db_state_path, state):
                # Running on `to` but a restart would go back: undo.
                await swap_engine(database_url(cfg, previous))
                raise SwitchError(f"couldn't save the state file {cfg.db_state_path}; switched back")
        except Exception as exc:
            err = exc if isinstance(exc, SwitchError) else SwitchError(f"{exc.__class__.__name__}: {exc}")
            logger.error("database switch to %s failed: %s", to, err)
            if notify:
                await notifier.send(f"Database switch to {to} failed", str(err), color=RED)
            raise err from exc
        finally:
            write_gate.resume()

    message = f"switched from {previous} to {to}" + (" (data copied)" if copy else " (no copy)")
    if state.stale_since:
        message += f"; the local data dates from {state.stale_since}"
    logger.info("database %s", message)
    asyncio.create_task(_persist_catalog())
    if notify:
        stale = f" The local data dates from {state.stale_since}." if state.stale_since else ""
        await notifier.send(f"API now on the {to} database", f"Switched from {previous}.{copied}{stale}",
                            color=GREEN)
    return message
