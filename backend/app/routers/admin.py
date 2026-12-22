import asyncio
import json
import logging
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Security, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field
from sqlalchemy import delete

from app.core.config import settings
from app.core.deps import DB
from app.core.openapi import enum_list_schema
from app.schemas.database import (
    ReconcileResponse,
    DatabaseStatusResponse,
    DatabaseSwitchResponse,
    MonitorInfo,
    NeonUsageInfo,
    UsageLimit,
)
from app.schemas.meta import AppVersionResponse
from app.models.catalog_cache import CatalogCache
from app.models.pokemon_resolved import PokemonResolved

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])

# In-memory store for the latest release info (persists for process lifetime).
# On restart, the version falls back to the env-configured APP_VERSION.
_latest_version: str = settings.app_version
_latest_release_url: str = ""


class NotifyUpdateRequest(BaseModel):
    """Body of `POST /admin/notify-update`, sent by CI after a release."""

    version: str = Field(description="Release version; a leading 'v' is stripped.", examples=["v1.4.0"])
    release_url: str = Field(
        description="GitHub release page the app links to.",
        examples=["https://github.com/KwasiAsante/PokeTeamDex/releases/tag/v1.4.0"],
    )


# Security schemes (#405): /docs shows an Authorize button for each, instead of
# a free-text header field on every endpoint. auto_error=False keeps the
# existing behaviour: a missing header is an empty secret, answered with 401.
_notify_secret = APIKeyHeader(
    name="X-Notify-Secret", auto_error=False, scheme_name="NotifySecret",
    description="The server's NOTIFY_UPDATE_SECRET. Sent by CI after a release.",
)
_admin_secret = APIKeyHeader(
    name="X-Admin-Secret", auto_error=False, scheme_name="AdminSecret",
    description="The server's NOTIFY_UPDATE_SECRET, for cache maintenance.",
)
NotifySecret = Annotated[str | None, Security(_notify_secret)]
AdminSecret = Annotated[str | None, Security(_admin_secret)]

CATALOG_KINDS = ["move", "item", "ability"]


def _require_admin_secret(secret: str | None) -> None:
    if not settings.notify_update_secret or secret != settings.notify_update_secret:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid secret")


def _get_fcm_app() -> Any | None:
    """Lazily initialise Firebase Admin SDK. Returns None if unconfigured."""
    try:
        import firebase_admin
        from firebase_admin import credentials

        sa_json = settings.firebase_service_account_json.strip()
        if not sa_json or sa_json == "{}":
            return None

        # Return existing app if already initialised.
        try:
            return firebase_admin.get_app()
        except ValueError:
            pass

        sa_dict = json.loads(sa_json)
        cred = credentials.Certificate(sa_dict)
        return firebase_admin.initialize_app(cred)
    except Exception as exc:
        logger.warning("Firebase Admin SDK not available: %s", exc)
        return None


@router.post(
    "/notify-update",
    status_code=status.HTTP_200_OK,
    summary="Notify new app release",
)
async def notify_update(
    body: NotifyUpdateRequest,
    x_notify_secret: NotifySecret,
) -> dict:
    """
    Called by `release.yml`'s `notify-backend` job after a tagged release
    finishes building.

    Updates the in-memory latest version and release URL reported by
    `GET /admin/version`, then sends an FCM push notification to the
    `app-updates` topic (if Firebase is configured). Requires the
    `X-Notify-Secret` header (`NOTIFY_UPDATE_SECRET`).
    """
    _require_admin_secret(x_notify_secret)

    global _latest_version, _latest_release_url
    _latest_version = body.version.lstrip("v")
    _latest_release_url = body.release_url

    _send_fcm_notification(body.version, body.release_url)

    return {"status": "ok", "version": _latest_version}


@router.get("/version", summary="Get latest app version", response_model=AppVersionResponse)
async def get_version() -> dict:
    """
    Returns the most-recently-notified app version and its release URL.
    No secret needed.

    Falls back to the server's `APP_VERSION` env var until
    `POST /admin/notify-update` is called for the first time. The app doesn't
    call this: it checks GitHub Releases for updates itself.
    """
    return {
        "latest_version": _latest_version,
        "release_url": _latest_release_url,
    }


@router.delete("/cache/catalog", status_code=status.HTTP_200_OK, summary="Evict catalog cache entries")
async def clear_catalog_cache(
    db: DB,
    x_admin_secret: AdminSecret,
    kinds: Annotated[list[str], Query(
        description="Catalog kinds to evict: 'move', 'item', 'ability' (repeatable).",
    ), enum_list_schema(CATALOG_KINDS)] = [],
    clear_all: bool = Query(default=False, alias="all", description="Evict all catalog entries."),
) -> dict:
    """Evict rows from the catalog_cache table and reset in-memory state.

    After running sync_ps_data.py with updated move/item/ability data, evict
    the affected kinds here so the server reloads fresh data from PokéAPI
    rather than serving the stale DB cache until TTL expires.
    A background re-preload starts automatically after eviction.

    Pass `kinds` (repeatable: `move`, `item`, `ability`) or `?all=true` for every
    catalog row; the misc copies (#424) that share the table are always kept.
    Requires the `X-Admin-Secret` header (`NOTIFY_UPDATE_SECRET`).
    """
    from app.services.catalog_service import catalog_service

    _require_admin_secret(x_admin_secret)
    if not kinds and not clear_all:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide ?kinds=move (repeatable) or ?all=true",
        )

    # Only the catalog's own kinds: the misc copies (#424) share the table.
    stmt = delete(CatalogCache).where(CatalogCache.kind.in_(kinds or CATALOG_KINDS))
    result = await db.execute(stmt)
    await db.commit()

    catalog_service.evict(kinds if kinds else None)
    asyncio.create_task(catalog_service.preload_and_persist())

    return {"status": "ok", "deleted": result.rowcount}


@router.delete("/cache/misc", status_code=status.HTTP_200_OK, summary="Drop the misc copy")
async def clear_misc_cache(x_admin_secret: AdminSecret) -> dict:
    """Drop the in-memory copy of `/misc` (#424), so the next request asks the
    sprite service again instead of waiting up to 5 minutes. The sprite
    service calls this after a misc preference or file change. The stored
    copy stays: it's only served while the sprite service is down.
    `deleted` is the number of answers dropped (the category list and each
    category asked for). Requires the `X-Admin-Secret` header
    (`NOTIFY_UPDATE_SECRET`)."""
    from app.services.misc_service import misc_service

    _require_admin_secret(x_admin_secret)
    return {"status": "ok", "deleted": misc_service.evict()}


@router.delete("/cache/pokemon", status_code=status.HTTP_200_OK, summary="Evict Pokémon cache entries")
async def clear_pokemon_cache(
    db: DB,
    x_admin_secret: AdminSecret,
    ids: list[int] = Query(default=[], description="Pokémon IDs to evict (species or variety IDs)."),
    clear_all: bool = Query(default=False, alias="all", description="Evict every cached entry."),
) -> dict:
    """Evict rows from the pokemon_resolved cache table.

    Resolved data (incl. nested varieties) is cached for ttl_days=7. After
    fixing a sprite/registry override, the affected pokemon_id(s) must be
    evicted here for the fix to show up before the TTL expires.

    Pass `ids` (repeatable) or `?all=true` for every row. Requires the
    `X-Admin-Secret` header (`NOTIFY_UPDATE_SECRET`).
    """
    _require_admin_secret(x_admin_secret)
    if not ids and not clear_all:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide ?ids=<id> (repeatable) or ?all=true",
        )

    from app.services.pokemon_resolver import pokemon_resolver_service

    stmt = delete(PokemonResolved)
    if ids:
        stmt = stmt.where(PokemonResolved.pokemon_id.in_(ids))
    result = await db.execute(stmt)
    await db.commit()
    # The resolver keeps recent rows in memory (#553): drop those too.
    pokemon_resolver_service.forget_cached_rows(ids or None)
    return {"status": "ok", "deleted": result.rowcount}


@router.get("/database", response_model=DatabaseStatusResponse, summary="Database and Neon usage")
async def database_status(
    x_admin_secret: AdminSecret,
    refresh: bool = Query(default=False, description="Check Neon's usage now instead of showing the last check."),
) -> DatabaseStatusResponse:
    """The database the API uses and the Neon usage monitor's view of it
    (#558). Requires the `X-Admin-Secret` header (`NOTIFY_UPDATE_SECRET`).

    With `NEON_API_KEY` and `NEON_PROJECT_ID` set, the API reads the Neon
    project's usage for the billing period every `NEON_CHECK_INTERVAL_S`
    (Neon's API, so the database isn't woken) and posts to
    `DISCORD_WEBHOOK_URL` once per period when data transfer or compute
    reaches `NEON_ALERT_PCT` (50) and `NEON_SWITCH_PCT` (90) of the limits.
    A reset of the totals (a new billing period) is announced too.

    `?refresh=true` runs a check now (alerts included). `usage.raw` holds
    Neon's usage fields as sent, to check their names and units.
    """
    from app.services.db_state import load_state
    from app.services.neon_monitor import neon_monitor as monitor

    _require_admin_secret(x_admin_secret)
    if refresh and monitor.enabled:
        await monitor.check()
    state = load_state(monitor.cfg.db_state_path)
    usage = None
    if monitor.last_usage is not None:
        u = monitor.last_usage
        limits = {lim.key: UsageLimit(used=lim.used, limit=lim.limit, percent=round(lim.percent, 2))
                  for lim in monitor.limits(u)}
        usage = NeonUsageInfo(
            fetched_at=u.fetched_at, period_start=u.period_start, period_end=u.period_end,
            transfer=limits["transfer"], compute=limits.get("compute"), raw=u.raw,
        )
    return DatabaseStatusResponse(
        active=state.active,
        local_configured=bool(monitor.cfg.local_database_url),
        switched_at=state.switched_at,
        auto_switch=monitor.auto_switch,
        stale_since=state.stale_since,
        sync_back_pending=state.sync_back_pending,
        id_gap_opened=state.id_gap_opened,
        monitor=MonitorInfo(
            enabled=monitor.enabled, discord=monitor.notifier.enabled,
            interval_s=monitor.cfg.neon_check_interval_s,
            alert_pct=monitor.cfg.neon_alert_pct, switch_pct=monitor.cfg.neon_switch_pct,
            last_check_at=monitor.last_check_at, last_error=monitor.last_error,
            consecutive_failures=monitor.consecutive_failures,
        ),
        usage=usage,
        alerts_sent=state.alerts_sent,
    )


@router.post("/database/switch", response_model=DatabaseSwitchResponse, summary="Switch database")
async def switch_database(
    x_admin_secret: AdminSecret,
    to: str = Query(description="`neon` (DATABASE_URL) or `local` (LOCAL_DATABASE_URL).",
                    json_schema_extra={"enum": ["neon", "local"]}),
    copy: bool = Query(default=True, description="Copy the data to the target first (#560)."),
    force: bool = Query(default=False, description=(
        "Required with `copy=false` (the target must already hold the data), and to "
        "switch to Neon while the local copy is stale (#561)."
    )),
) -> DatabaseSwitchResponse:
    """Move the API to the other database without a restart (#559).
    Requires the `X-Admin-Secret` header (`NOTIFY_UPDATE_SECRET`).

    Writes are paused (other requests that would write get `503` with
    `Retry-After`; the app retries them) and the running ones finish. Then
    the data is copied to the target (#560): the same dump as the backup
    runner (cache tables schema only, refilled by the API), restored over the
    target's `public` schema, with an exact per-table row-count check. The
    target is migrated (`alembic upgrade head`), every new session moves to
    it, and the state file records it, so a restart stays on it. Anything
    failing leaves the API where it was (`409`). Posts to
    `DISCORD_WEBHOOK_URL` either way.

    `copy=false&force=true` skips the copy: only when the target already
    holds the data, e.g. moving to the local backup copy while Neon refuses
    connections. Switching without copying from a database that took writes
    since the target's copy leaves those writes behind.

    A move to local without copying marks the local data **stale**
    (`stale_since`, the last backup's time, #561): Neon may hold later
    writes, so the API never switches back by itself. After reconciling
    them by hand, `to=neon&force=true` copies the local data to Neon
    (replacing Neon's) and clears the mark; without `force` it is `400`.

    The API also switches by itself (#561, `DB_AUTO_SWITCH`): to local with
    a copy at `NEON_SWITCH_PCT`, back to Neon with a copy after the reset,
    and to the stale local copy when Neon refuses connections over the quota.
    """
    from app.services.db_switch import SwitchError
    from app.services.db_switch import switch_database as do_switch

    _require_admin_secret(x_admin_secret)
    if not copy and not force:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A switch without copying needs force=true: the target must already hold the data.",
        )
    try:
        message = await do_switch(to, copy=copy, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except SwitchError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{exc}; still on the same database")
    return DatabaseSwitchResponse(message=message, active=to)


@router.post("/database/reconcile", response_model=ReconcileResponse, summary="Merge Neon's changes into a stale local copy")
async def reconcile_database(
    x_admin_secret: AdminSecret,
    apply: bool = Query(default=False, description="Write the merge. Without it, a preview that changes nothing."),
    since: datetime | None = Query(
        default=None,
        description="T, when `stale_since` is `unknown`: the start of the backup the local copy came from.",
    ),
) -> ReconcileResponse:
    """After an emergency switch (#569). Requires the `X-Admin-Secret` header
    (`NOTIFY_UPDATE_SECRET`).

    The API is on a **stale** local copy (`stale_since` in
    `GET /admin/database`, T), and Neon may hold writes made after T. This
    reads Neon's rows changed after T (accounts created after T) and, with
    `apply=true`, writes them into the live local data under their own ids,
    which the emergency switch kept free by moving the local id sequences
    ahead:

    - a row the local data doesn't have is inserted;
    - a row both sides have takes Neon's version only if it is newer;
    - a new account whose email exists locally is skipped, with its rows;
    - a new tag whose name the user already has locally is replaced by the
      local tag;
    - a missing optional reference (folder, instance) becomes null; a row
      whose account or team is missing is skipped.

    Merged rows get a new `updated_at`, so devices pull them at their next
    sync. Writes are paused while it runs. Afterwards the copy is no longer
    stale: `POST /admin/database/switch?to=neon` copies everything back to
    Neon. Needs Neon to accept connections again (after the quota reset);
    `409` otherwise, or when there is nothing to reconcile.
    """
    from app.services.db_reconcile import ReconcileError, reconcile

    _require_admin_secret(x_admin_secret)
    try:
        report = await reconcile(apply=apply, since=since)
    except ReconcileError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return ReconcileResponse(**report)


def _send_fcm_notification(version: str, release_url: str) -> None:
    app = _get_fcm_app()
    if app is None:
        logger.info("FCM not configured — skipping push notification")
        return

    try:
        from firebase_admin import messaging

        message = messaging.Message(
            topic="app-updates",
            data={
                "version": version,
                "release_url": release_url,
                "type": "app_update",
            },
            notification=messaging.Notification(
                title=f"PokeTeamDex {version} available",
                body="A new update is ready. Tap to download.",
            ),
        )
        response = messaging.send(message)
        logger.info("FCM notification sent: %s", response)
    except Exception as exc:
        logger.error("FCM send failed: %s", exc)
