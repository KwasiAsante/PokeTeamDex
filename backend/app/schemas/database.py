"""Response of ``GET /admin/database`` (#558)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class UsageLimit(BaseModel):
    used: int = Field(description="Usage this billing period, in the limit's unit.")
    limit: int = Field(description="The configured limit (NEON_TRANSFER_LIMIT_BYTES / NEON_COMPUTE_LIMIT_SECONDS).")
    percent: float


class NeonUsageInfo(BaseModel):
    fetched_at: datetime
    period_start: str | None = Field(description="Neon's consumption_period_start.")
    period_end: str | None = Field(description="Neon's consumption_period_end.")
    transfer: UsageLimit = Field(description="Data transfer out of Neon, in bytes.")
    compute: UsageLimit | None = Field(description="Neon's compute_time_seconds; null when NEON_COMPUTE_LIMIT_SECONDS=0.")
    raw: dict[str, Any] = Field(
        description="The project's usage fields exactly as Neon sent them, to check their names and units.",
    )


class MonitorInfo(BaseModel):
    enabled: bool = Field(description="False unless NEON_API_KEY and NEON_PROJECT_ID are set.")
    discord: bool = Field(description="Whether DISCORD_WEBHOOK_URL is set; without it alerts are only logged.")
    interval_s: int
    alert_pct: float
    switch_pct: float
    last_check_at: datetime | None
    last_error: str | None
    consecutive_failures: int


class DatabaseStatusResponse(BaseModel):
    active: str = Field(description="The database in use: `neon` (DATABASE_URL) or `local` (LOCAL_DATABASE_URL).")
    local_configured: bool = Field(description="Whether LOCAL_DATABASE_URL is set, so the API can switch to it.")
    switched_at: str | None = Field(description="When the last switch happened.")
    auto_switch: bool = Field(
        description="Whether the API switches by itself (DB_AUTO_SWITCH and LOCAL_DATABASE_URL set).",
    )
    stale_since: str | None = Field(description=(
        "Set while on a local copy moved to without copying: the last backup's time "
        "(or `unknown`). Neon may hold later writes; no automatic switch back."
    ))
    id_gap_opened: bool = Field(
        default=False,
        description="The stale copy's id sequences were moved ahead, so Neon's later rows can be merged under their own ids.",
    )
    sync_back_pending: bool = Field(
        description="Neon's quota has reset and the API is switching back to it at each check until that works.",
    )
    monitor: MonitorInfo
    usage: NeonUsageInfo | None = Field(description="The last successful check; null before the first.")
    alerts_sent: list[str] = Field(description="Alerts already sent this billing period, e.g. `transfer:50`.")


class DatabaseSwitchResponse(BaseModel):
    status: str = "ok"
    message: str = Field(examples=["switched from neon to local", "already on local"])
    active: str


class ReconcileTableCounts(BaseModel):
    inserted: int = Field(description="Rows the local data didn't have.")
    updated: int = Field(description="Rows where Neon's version is newer.")
    kept_local: int = Field(description="Rows edited on both sides after T where the local edit is newer.")
    unchanged: int = Field(description="Rows already the same on both sides.")
    skipped: int = Field(description="Rows not merged; `notes` says why.")


class ReconcileResponse(BaseModel):
    """Response of ``POST /admin/database/reconcile`` (#569)."""

    applied: bool = Field(description="False for a preview: nothing was written.")
    since: datetime = Field(description="T: Neon's rows changed after this were read.")
    tables: dict[str, ReconcileTableCounts]
    notes: list[str] = Field(description="Rows skipped or adjusted, with the reason. Ids only, no account details.")
    message: str
