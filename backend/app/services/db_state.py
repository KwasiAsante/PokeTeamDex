"""What the API remembers about its database across restarts (#556), in a
small JSON file at ``DB_STATE_PATH`` (mount a volume there).

It holds which database is active (#559; whether the local copy is stale
and whether a switch back is due, #561: ``neon`` = ``DATABASE_URL``,
``local`` = ``LOCAL_DATABASE_URL``), and the Neon usage monitor's billing
period, last usage seen and alerts sent (#558), so a restart neither changes
database nor repeats an alert. A missing or unreadable file is a fresh state
(Neon); writes are atomic (temporary file, then rename) and never raise: a
state that can't be saved is logged, and the caller decides what that means.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class DatabaseState:
    active: str = "neon"                       # "neon" | "local" (#559)
    switched_at: str | None = None             # last switch, ISO 8601
    period_start: str | None = None            # Neon's consumption_period_start
    last_transfer_bytes: int | None = None     # last usage seen, to spot a reset
    last_compute_seconds: int | None = None
    alerts_sent: list[str] = field(default_factory=list)   # "transfer:50", "compute:90", …
    # On local without a copy (#561): when the local data dates from (the last
    # backup, ISO 8601, or "unknown"). Neon may hold later writes, so there is
    # no automatic switch back; a merge (POST /admin/database/reconcile, #569)
    # or switch?to=neon&force=true clears it.
    stale_since: str | None = None
    # Set at a reset while on (fresh) local: the monitor switches back to Neon
    # at its next checks until that succeeds (#561).
    sync_back_pending: bool = False
    # The stale copy's id sequences were moved ahead (#569), so its new rows
    # can't take ids Neon used after the backup.
    id_gap_opened: bool = False


def load_state(path: str) -> DatabaseState:
    try:
        raw = json.loads(Path(path).read_text())
    except FileNotFoundError:
        return DatabaseState()
    except (OSError, ValueError) as exc:
        logger.warning("database state %s unreadable (%s); starting fresh", path, exc)
        return DatabaseState()
    if not isinstance(raw, dict):
        return DatabaseState()
    known = {k: v for k, v in raw.items() if k in DatabaseState.__dataclass_fields__}
    try:
        state = DatabaseState(**known)
    except TypeError:
        return DatabaseState()
    if not isinstance(state.alerts_sent, list):
        state.alerts_sent = []
    return state


DATABASES = ("neon", "local")


def database_url(cfg, name: str) -> str:
    """The asyncpg URL of database ``name``: ``neon`` is ``DATABASE_URL``,
    ``local`` is ``LOCAL_DATABASE_URL``."""
    return cfg.local_database_url if name == "local" else cfg.database_url


def active_database_url(cfg) -> str:
    """The URL the API should use: the state file's active database. Local
    with no ``LOCAL_DATABASE_URL`` falls back to ``DATABASE_URL`` (logged)."""
    state = load_state(cfg.db_state_path)
    if state.active == "local":
        if cfg.local_database_url:
            return cfg.local_database_url
        logger.warning("state says the local database is active but LOCAL_DATABASE_URL is unset; using DATABASE_URL")
    return cfg.database_url


def last_backup_time(backup_dir: str) -> str | None:
    """When the local copy's data dates from (ISO 8601): the start of the
    backup run that last restored it (``.last_copy_started``, #569), else the
    end of the last successful run (``.last_success``), else the newest
    dump's mtime (all epoch seconds). None when ``backup_dir`` is unset or
    holds none of them."""
    if not backup_dir:
        return None
    folder = Path(backup_dir)
    epoch: float | None = None
    for marker in (".last_copy_started", ".last_success"):
        try:
            epoch = float((folder / marker).read_text().strip())
            break
        except (OSError, ValueError):
            continue
    if epoch is None:
        try:
            dumps = [p.stat().st_mtime for p in folder.glob("poketeamdex-*.dump")]
        except OSError:
            dumps = []
        epoch = max(dumps) if dumps else None
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")


def save_state(path: str, state: DatabaseState) -> bool:
    """Write ``state`` atomically. False (logged) when it couldn't."""
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".database-", suffix=".json")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(asdict(state), f, indent=2)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as exc:
        logger.warning("couldn't save database state to %s: %s", path, exc)
        return False
    return True
