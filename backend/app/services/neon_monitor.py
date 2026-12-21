"""Neon usage monitor (#558, design: docs/investigation/556-neon-quota-failover.md).

Every ``NEON_CHECK_INTERVAL_S`` it reads the project's usage for the billing
period from Neon's API (``GET /projects/{id}``: a control-plane call, so it
doesn't wake the database or count as data transfer) and alerts on Discord
once per period when data transfer or compute reaches ``NEON_ALERT_PCT`` and
``NEON_SWITCH_PCT`` of the free plan's limits. Past 100%, Neon refuses every
connection until the next billing period.

A reset (new billing period) is spotted by the usage totals falling back,
not only by ``consumption_period_start`` changing: Neon documents those
fields only by example, so the drop is the signal that doesn't depend on
what the period means. Neon calls the figures approximate (not for billing),
which is why the switch threshold sits below 100%.

Off unless ``NEON_API_KEY`` and ``NEON_PROJECT_ID`` are set.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings, settings
from app.services.db_state import load_state, save_state
from app.services.notify import GREEN, ORANGE, RED, Notifier

logger = logging.getLogger(__name__)

TIMEOUT = 15.0
INITIAL_DELAY_S = 30            # let startup finish before the first check
FAILURES_BEFORE_ALERT = 3       # consecutive failed checks before alerting
RESET_DROP = 0.5                # a total below half its last value = new period

# The project fields Neon documents as usage (GET /projects/{id}). Kept as
# they arrive under `raw`, so GET /admin/database shows their real names
# and units.
USAGE_FIELDS = (
    "data_transfer_bytes", "compute_time_seconds", "active_time_seconds", "cpu_used_sec",
    "written_data_bytes", "synthetic_storage_size", "data_storage_bytes_hour",
    "consumption_period_start", "consumption_period_end", "compute_last_active_at",
)

BACKUPS_RESTORE_URL = "https://kwasiasante.github.io/PokeTeamDex/operations/backups/#restore"


class NeonUsageError(Exception):
    """Neon's API couldn't be read, or answered without the usage fields."""


@dataclass
class NeonUsage:
    transfer_bytes: int
    compute_seconds: int
    period_start: str | None
    period_end: str | None
    fetched_at: datetime
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class Limit:
    key: str            # "transfer" | "compute": the alert keys' prefix
    label: str
    used: int
    limit: int

    @property
    def percent(self) -> float:
        return 100.0 * self.used / self.limit if self.limit > 0 else 0.0


class NeonClient:
    def __init__(self, api_url: str, api_key: str, project_id: str, *,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.url = f"{api_url.rstrip('/')}/projects/{project_id}"
        self.api_key = api_key
        self.transport = transport

    async def fetch(self) -> NeonUsage:
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self.transport) as client:
                resp = await client.get(self.url, headers=headers)
        except httpx.HTTPError as exc:
            raise NeonUsageError(f"Neon API unreachable: {exc.__class__.__name__}") from exc
        if resp.status_code != 200:
            raise NeonUsageError(f"Neon API answered HTTP {resp.status_code}")
        try:
            project = resp.json()["project"]
            transfer = int(project["data_transfer_bytes"])
            compute = int(project.get("compute_time_seconds") or 0)
        except (ValueError, KeyError, TypeError) as exc:
            raise NeonUsageError(f"Neon API answer has no usage fields ({exc.__class__.__name__}: {exc})") from exc
        return NeonUsage(
            transfer_bytes=transfer,
            compute_seconds=compute,
            period_start=project.get("consumption_period_start"),
            period_end=project.get("consumption_period_end"),
            fetched_at=datetime.now(timezone.utc),
            raw={k: project[k] for k in USAGE_FIELDS if k in project},
        )


def _gb(n: int) -> str:
    return f"{n / 1e9:.2f} GB"


def _hours(n: int) -> str:
    return f"{n / 3600:.1f} h"


class NeonMonitor:
    def __init__(self, cfg: Settings, *, client: NeonClient | None = None,
                 notifier: Notifier | None = None):
        self.cfg = cfg
        self.enabled = bool(cfg.neon_api_key and cfg.neon_project_id)
        self.client = client or NeonClient(cfg.neon_api_url, cfg.neon_api_key, cfg.neon_project_id)
        self.notifier = notifier or Notifier(cfg.discord_webhook_url)
        self.last_usage: NeonUsage | None = None
        self.last_check_at: datetime | None = None
        self.last_error: str | None = None
        self.consecutive_failures = 0
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # -- limits --------------------------------------------------------------

    def limits(self, usage: NeonUsage) -> list[Limit]:
        out = [Limit("transfer", "data transfer", usage.transfer_bytes, self.cfg.neon_transfer_limit_bytes)]
        if self.cfg.neon_compute_limit_seconds > 0:
            out.append(Limit("compute", "compute", usage.compute_seconds, self.cfg.neon_compute_limit_seconds))
        return out

    def _describe(self, limit: Limit) -> str:
        fmt = _gb if limit.key == "transfer" else _hours
        return f"{fmt(limit.used)} of {fmt(limit.limit)}"

    # -- one check -------------------------------------------------------------

    async def check(self) -> NeonUsage | None:
        """Read usage, spot a reset, send due alerts. None when Neon's API
        couldn't be read (counted; alerted after a few in a row)."""
        async with self._lock:
            self.last_check_at = datetime.now(timezone.utc)
            try:
                usage = await self.client.fetch()
            except NeonUsageError as exc:
                await self._failed(str(exc))
                return None
            if self.consecutive_failures >= FAILURES_BEFORE_ALERT:
                await self.notifier.send("Neon usage checks are working again", color=GREEN)
            self.consecutive_failures = 0
            self.last_error = None
            self.last_usage = usage
            await self._apply(usage)
            return usage

    async def _failed(self, error: str) -> None:
        self.consecutive_failures += 1
        self.last_error = error
        logger.warning("Neon usage check failed (%d in a row): %s", self.consecutive_failures, error)
        if self.consecutive_failures == FAILURES_BEFORE_ALERT:
            await self.notifier.send(
                "Neon usage can't be checked",
                f"{FAILURES_BEFORE_ALERT} checks in a row failed: {error}. "
                "Quota alerts are paused until a check succeeds.",
                color=ORANGE,
            )

    async def _apply(self, usage: NeonUsage) -> None:
        path = self.cfg.db_state_path
        state = load_state(path)
        if self._is_reset(state, usage):
            logger.info("Neon usage reset: new billing period (%s)", usage.period_start)
            await self.notifier.send(
                "Neon quota reset",
                "A new billing period has started: usage is back near zero.",
                color=GREEN,
                fields={"Data transfer": _gb(usage.transfer_bytes)},
            )
            state.alerts_sent = []
        state.period_start = usage.period_start
        state.last_transfer_bytes = usage.transfer_bytes
        state.last_compute_seconds = usage.compute_seconds

        thresholds = sorted({self.cfg.neon_alert_pct, self.cfg.neon_switch_pct})
        for limit in self.limits(usage):
            crossed = [t for t in thresholds if limit.percent >= t]
            new = [t for t in crossed if f"{limit.key}:{t:g}" not in state.alerts_sent]
            if not new:
                continue
            await self._alert(limit, max(new))
            state.alerts_sent += [f"{limit.key}:{t:g}" for t in new]
        save_state(path, state)

    @staticmethod
    def _is_reset(state, usage: NeonUsage) -> bool:
        last_t, last_c = state.last_transfer_bytes, state.last_compute_seconds
        if last_t is None:
            return False
        dropped = usage.transfer_bytes < last_t * RESET_DROP or (
            last_c is not None and usage.compute_seconds < last_c * RESET_DROP
        )
        new_period_lower = (
            state.period_start is not None
            and usage.period_start is not None
            and usage.period_start != state.period_start
            and usage.transfer_bytes < last_t
        )
        return dropped or new_period_lower

    async def _alert(self, limit: Limit, threshold: float) -> None:
        at_switch = threshold >= self.cfg.neon_switch_pct
        title = f"Neon {limit.label} at {limit.percent:.0f}% of the monthly limit"
        description = f"{self._describe(limit)} this billing period."
        if at_switch:
            description += (
                " At 100% Neon refuses every connection until the next billing period."
                " Automatic switching to the local database isn't available yet (#559–#561);"
                f" to switch by hand see {BACKUPS_RESTORE_URL}"
            )
        await self.notifier.send(title, description, color=RED if at_switch else ORANGE)

    # -- background task ---------------------------------------------------------

    async def run(self) -> None:
        await asyncio.sleep(INITIAL_DELAY_S)
        while True:
            try:
                await self.check()
            except Exception:  # never let the loop die
                logger.exception("Neon usage check crashed")
            await asyncio.sleep(self.cfg.neon_check_interval_s)

    def start(self) -> None:
        if not self.enabled:
            logger.info("Neon usage monitor off (NEON_API_KEY / NEON_PROJECT_ID unset)")
            return
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


neon_monitor = NeonMonitor(settings)
