"""Emergency failover (#561, design: docs/investigation/556-neon-quota-failover.md §3.4).

When Neon refuses connections because the project is over its quota (the
monitor's 90% switch was missed: approximate figures, a spike between checks,
or no monitor), the API moves to the local copy **as it is**, without copying
(Neon can't be read). The local data then dates from the last backup, so the
state records ``stale_since`` and there is no automatic switch back: Neon may
hold writes made after that backup: ``db_reconcile`` merges them back.

Triggered by a quota error:
- at startup, before migrations (``python -m app.services.failover``, run by
  start.sh), so a suspended Neon doesn't crash-loop the API;
- on a request (main.py's middleware answers 503 meanwhile);
- from the monitor, when its copy-then-switch at 90% fails because Neon
  already refuses connections.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
import time
from datetime import datetime, timezone

from app.core.config import Settings, settings
from app.services.db_state import last_backup_time, load_state, save_state
from app.services.notify import RED, Notifier

logger = logging.getLogger(__name__)

# Neon: "ERROR: Your account or project has exceeded the quota. Upgrade your
# plan to increase limits." (also "exceeded the data transfer quota", …).
QUOTA_RE = re.compile(r"exceeded the (?:[\w ]+ )?quota", re.IGNORECASE)
RETRY_AFTER_FAILURE_S = 60
STARTUP_CONNECT_TIMEOUT_S = 20

_task: asyncio.Task | None = None
_last_failure: float | None = None     # time.monotonic() of the last failed move


def is_quota_error(exc: BaseException | str | None) -> bool:
    """Whether ``exc`` (or what caused it, or the driver error SQLAlchemy
    wraps) is Neon refusing a connection over the quota."""
    seen: set[int] = set()
    todo = [exc]
    while todo:
        e = todo.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        if QUOTA_RE.search(str(e)):
            return True
        if isinstance(e, BaseException):
            todo += [e.__cause__, e.__context__, getattr(e, "orig", None)]
    return False


def _can_fail_over(cfg: Settings) -> bool:
    return bool(cfg.db_auto_switch and cfg.local_database_url) and load_state(cfg.db_state_path).active == "neon"


def _alert(stale_since: str) -> tuple[str, str]:
    when = "an unknown time (BACKUP_DIR unset)" if stale_since == "unknown" else stale_since
    return (
        "Neon refused connections (over quota): API moved to the backup copy",
        f"The API now runs on the local copy from {when}. Changes made after that are in Neon. "
        "There is no automatic switch back: after Neon's reset, merge them with "
        "POST /admin/database/reconcile (a preview; apply=true merges), then "
        "POST /admin/database/switch?to=neon.",
    )


async def emergency_switch(cfg: Settings = settings, notifier: Notifier | None = None) -> bool:
    """Move a running API to the local copy without copying. True when it
    moved (or was already there)."""
    from app.services.db_switch import SwitchError, switch_database

    global _last_failure
    notifier = notifier or Notifier(cfg.discord_webhook_url)
    if not _can_fail_over(cfg):
        return load_state(cfg.db_state_path).active == "local"
    logger.error("Neon is over its quota: moving to the local copy without copying")
    try:
        await switch_database("local", copy=False, force=True, cfg=cfg, notifier=notifier, notify=False)
    except (SwitchError, ValueError) as exc:
        _last_failure = time.monotonic()
        await notifier.send(
            "Neon refused connections (over quota) and the move to the local copy failed",
            f"{exc}. The API can't reach its data; retrying on the next quota error.",
            color=RED,
        )
        return False
    title, description = _alert(load_state(cfg.db_state_path).stale_since or "unknown")
    await notifier.send(title, description, color=RED)
    return True


def report_quota_error(exc: BaseException, cfg: Settings = settings) -> bool:
    """Called with an error from a request. True when it is a quota error
    (the caller answers 503); starts the emergency switch once."""
    global _task
    if not is_quota_error(exc):
        return False
    running = _task is not None and not _task.done()
    recently_failed = _last_failure is not None and time.monotonic() - _last_failure < RETRY_AFTER_FAILURE_S
    if not running and not recently_failed and _can_fail_over(cfg):
        _task = asyncio.create_task(emergency_switch(cfg))
    return True


# -- startup ------------------------------------------------------------------------------


async def _neon_error(url: str) -> BaseException | None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url, connect_args={"timeout": STARTUP_CONNECT_TIMEOUT_S})
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return None
    except Exception as exc:
        return exc
    finally:
        await engine.dispose()


async def startup_check(cfg: Settings = settings, notifier: Notifier | None = None) -> str:
    """Before migrations: on Neon, and Neon answers with a quota error →
    record the local copy as active (stale), so start.sh migrates and the
    app starts on it. Returns what it did. Any other error is left to the
    migrations to report, as before."""
    if not _can_fail_over(cfg):
        return "nothing to check"
    error = await _neon_error(cfg.database_url)
    if error is None:
        return "Neon is reachable"
    if not is_quota_error(error):
        return f"Neon unreachable ({error.__class__.__name__}), not over quota: no switch"
    state = load_state(cfg.db_state_path)
    state.active = "local"
    state.switched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state.stale_since = last_backup_time(cfg.backup_dir) or "unknown"
    state.sync_back_pending = False
    if not save_state(cfg.db_state_path, state):
        return "Neon is over quota, but the state file couldn't be saved: staying on Neon"
    title, description = _alert(state.stale_since)
    await (notifier or Notifier(cfg.discord_webhook_url)).send(title, description, color=RED)
    return f"Neon is over quota: moved to the local copy from {state.stale_since}"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        print(f"Database check: {asyncio.run(startup_check())}")
    except Exception as exc:  # never block startup on the check itself
        print(f"Database check skipped: {exc.__class__.__name__}: {exc}", file=sys.stderr)
