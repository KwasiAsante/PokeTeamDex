"""Bringing Neon's changes back after an emergency switch (#569).

An emergency switch (failover.py) moves the API to the local copy as it is.
That copy dates from the last backup (``stale_since``, T), and Neon may hold
writes made after T. Two parts make them recoverable without touching the
app:

1. **An id gap.** When the API moves to a stale copy, every id sequence of
   the local database jumps ``SEQUENCE_GAP`` ahead (``open_id_gap``). Rows
   created there can't take an id Neon handed out after T, so Neon's rows can
   come back under their own ids, and the server ids devices hold stay valid.
2. **A merge** (``reconcile``, ``POST /admin/database/reconcile``). It reads
   Neon's rows changed after T (accounts created after T) and writes them into
   the live local data:
   - a row the local data doesn't have is inserted;
   - a row both sides have takes Neon's version only when Neon's is newer
     (``updated_at``): with both edited after T, the later edit wins;
   - a new account whose email the local data already uses is skipped, with
     the rows that belong to it;
   - a new tag whose name the user already uses locally is replaced by the
     local tag in teams' and folders' ``tag_ids``;
   - a missing optional reference (folder, instance, parent instance) becomes
     null; a row whose owner or team is missing is skipped.

   Every written row gets ``updated_at = now()``, so every device pulls it at
   its next sync. A preview (the default) changes nothing.

After a merge the copy is no longer stale, so a normal switch to Neon (with a
copy) carries everything back.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.core.config import Settings, settings
from app.models.team import PokemonInstance, Tag, Team, TeamFolder, TeamSlot
from app.models.user import User
from app.services.db_state import load_state, save_state
from app.services.notify import GREEN, Notifier

logger = logging.getLogger(__name__)

SEQUENCE_GAP = 1_000_000
CONNECT_TIMEOUT_S = 20

# Tables with an id sequence, in the order rows are written (parents first),
# and each table's references: column → (table, optional).
USERS = User.__table__
SYNCED = (
    (Tag.__table__, {"user_id": ("users", False)}),
    (TeamFolder.__table__, {"user_id": ("users", False)}),
    (PokemonInstance.__table__, {"user_id": ("users", False), "parent_instance_id": ("pokemon_instances", True)}),
    (Team.__table__, {"user_id": ("users", False), "folder_id": ("team_folders", True)}),
    (TeamSlot.__table__, {"team_id": ("teams", False), "instance_id": ("pokemon_instances", True)}),
)
ID_TABLES = ("users",) + tuple(t.name for t, _ in SYNCED)
TAG_ARRAYS = ("team_folders", "teams")          # tables whose tag_ids hold Tag ids


class ReconcileError(Exception):
    """Nothing was merged; the message says why."""


# -- the id gap -----------------------------------------------------------------------------


async def open_id_gap(conn: AsyncConnection, gap: int = SEQUENCE_GAP) -> dict[str, int]:
    """Move every id sequence ``gap`` past the highest id it or its table has
    used (``gap=0``: just past it). Returns the new values."""
    out = {}
    for table in ID_TABLES:
        seq = await conn.scalar(text("SELECT pg_get_serial_sequence(:t, 'id')"), {"t": f"public.{table}"})
        if seq is None:
            continue
        out[table] = await conn.scalar(text(
            f"SELECT setval('{seq}', GREATEST(COALESCE((SELECT max(id) FROM public.{table}), 1),"
            f" (SELECT last_value FROM {seq})) + :gap)"
        ), {"gap": gap})
    return out


async def open_id_gap_at(url: str) -> dict[str, int]:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            return await open_id_gap(conn)
    finally:
        await engine.dispose()


async def ensure_id_gap(cfg: Settings = settings) -> None:
    """At startup: a stale local copy whose gap isn't open yet (the startup
    check moved the API there before the app could reach it) gets it now."""
    from app.services.db_state import database_url
    from app.services.db_switch import state_lock

    async with state_lock:
        state = load_state(cfg.db_state_path)
        if state.active != "local" or not state.stale_since or state.id_gap_opened:
            return
        try:
            values = await open_id_gap_at(database_url(cfg, "local"))
        except Exception:
            logger.exception("couldn't open the id gap on the local copy; retrying at the next start")
            return
        state.id_gap_opened = True
        save_state(cfg.db_state_path, state)
        logger.info("opened the id gap on the local copy: %s", values)


# -- planning (no database) ------------------------------------------------------------------


@dataclass
class Counts:
    inserted: int = 0
    updated: int = 0          # Neon's version was newer
    kept_local: int = 0       # both edited after T, the local edit is newer
    unchanged: int = 0        # the same version on both sides
    skipped: int = 0          # see the notes

    def as_dict(self) -> dict[str, int]:
        return dict(self.__dict__)


@dataclass
class Plan:
    writes: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    counts: dict[str, Counts] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(len(rows) for rows in self.writes.values())


def plan_merge(
    neon: dict[str, list[dict[str, Any]]],
    local_rows: dict[str, dict[int, dict[str, Any]]],
    local_ids: dict[str, set[int]],
    local_emails: dict[str, int],
    local_tag_names: dict[tuple[int, str], int],
) -> Plan:
    """Decide what to write. ``neon``: the changed rows per table (users
    included), by ascending id. ``local_rows``: the local rows with the same
    ids. ``local_ids``: ids that exist locally, for every id the rows refer
    to. ``local_emails``: lower-case email → local user id.
    ``local_tag_names``: (user id, lower-case name) → live local tag id."""
    plan = Plan()
    available = {name: set(ids) for name, ids in local_ids.items()}
    skipped_users: set[int] = set()
    tag_map: dict[int, int] = {}

    counts = plan.counts.setdefault("users", Counts())
    for row in neon.get("users", []):
        if row["id"] in local_ids.get("users", set()):
            counts.unchanged += 1
            continue
        owner = local_emails.get(row["email"].lower())
        if owner is not None:
            counts.skipped += 1
            skipped_users.add(row["id"])
            plan.notes.append(
                f"users {row['id']}: an account with the same email exists locally (id {owner}); "
                "kept the local one and skipped this account's rows"
            )
            continue
        plan.writes.setdefault("users", []).append(dict(row))
        available.setdefault("users", set()).add(row["id"])
        counts.inserted += 1

    for table, refs in SYNCED:
        name = table.name
        counts = plan.counts.setdefault(name, Counts())
        for neon_row in neon.get(name, []):
            row = dict(neon_row)
            rid = row["id"]
            missing = [col for col, (target, optional) in refs.items()
                       if not optional and row[col] not in available.get(target, set())]
            if missing:
                counts.skipped += 1
                why = "its account was skipped" if row.get("user_id") in skipped_users else \
                    f"its {missing[0].removesuffix('_id')} is missing"
                plan.notes.append(f"{name} {rid}: skipped, {why}")
                continue
            for col, (target, optional) in refs.items():
                if optional and row[col] is not None and row[col] not in available.get(target, set()):
                    row[col] = None
            if name == "tags" and not row["is_deleted"]:
                same_name = local_tag_names.get((row["user_id"], row["name"].lower()))
                if same_name is not None and same_name != rid:
                    tag_map[rid] = same_name
                    counts.skipped += 1
                    plan.notes.append(f"tags {rid}: a local tag has the same name; uses tag {same_name} instead")
                    continue
            if name in TAG_ARRAYS:
                tag_ids: list[int] = []
                for t in row["tag_ids"] or []:
                    t = tag_map.get(t, t)
                    if t in available.get("tags", set()) and t not in tag_ids:
                        tag_ids.append(t)
                row["tag_ids"] = tag_ids
            local = local_rows.get(name, {}).get(rid)
            if local is None:
                counts.inserted += 1
            elif row["updated_at"] > local["updated_at"]:
                counts.updated += 1
            elif row["updated_at"] == local["updated_at"]:
                counts.unchanged += 1
                available.setdefault(name, set()).add(rid)
                continue
            else:
                counts.kept_local += 1
                available.setdefault(name, set()).add(rid)
                continue
            plan.writes.setdefault(name, []).append(row)
            available.setdefault(name, set()).add(rid)
    return plan


# -- reading and writing ------------------------------------------------------------------------


def _rows(result) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in result]


async def read_neon_changes(conn: AsyncConnection, since: datetime) -> dict[str, list[dict[str, Any]]]:
    out = {"users": _rows(await conn.execute(
        select(USERS).where(USERS.c.created_at > since).order_by(USERS.c.id)))}
    for table, _ in SYNCED:
        out[table.name] = _rows(await conn.execute(
            select(table).where(table.c.updated_at > since).order_by(table.c.id)))
    return out


async def read_local(conn: AsyncConnection, neon: dict[str, list[dict[str, Any]]]):
    """What plan_merge needs to know about the live data."""
    wanted: dict[str, set[int]] = {name: {r["id"] for r in rows} for name, rows in neon.items()}
    for table, refs in SYNCED:
        for row in neon.get(table.name, []):
            for col, (target, _) in refs.items():
                if row[col] is not None:
                    wanted.setdefault(target, set()).add(row[col])
            if table.name in TAG_ARRAYS:
                wanted.setdefault("tags", set()).update(row["tag_ids"] or [])

    tables = {"users": USERS, **{t.name: t for t, _ in SYNCED}}
    local_rows: dict[str, dict[int, dict[str, Any]]] = {}
    local_ids: dict[str, set[int]] = {}
    for name, ids in wanted.items():
        if not ids:
            local_ids[name] = set()
            continue
        table = tables[name]
        found = _rows(await conn.execute(select(table).where(table.c.id.in_(ids))))
        local_ids[name] = {r["id"] for r in found}
        local_rows[name] = {r["id"]: r for r in found if r["id"] in {x["id"] for x in neon.get(name, [])}}

    emails = [r["email"].lower() for r in neon.get("users", [])]
    local_emails = {}
    if emails:
        res = await conn.execute(text("SELECT lower(email), id FROM users WHERE lower(email) = ANY(:e)"), {"e": emails})
        local_emails = {e: i for e, i in res}

    owners = list({r["user_id"] for r in neon.get("tags", [])})
    local_tag_names = {}
    if owners:
        res = await conn.execute(text(
            "SELECT user_id, lower(name), id FROM tags WHERE NOT is_deleted AND user_id = ANY(:u)"), {"u": owners})
        local_tag_names = {(u, n): i for u, n, i in res}
    return local_rows, local_ids, local_emails, local_tag_names


async def write_plan(conn: AsyncConnection, plan: Plan) -> None:
    now = datetime.now(timezone.utc)
    tables = {"users": USERS, **{t.name: t for t, _ in SYNCED}}
    for name in ID_TABLES:
        for row in plan.writes.get(name, []):
            if name != "users":
                row = {**row, "updated_at": now}
            stmt = pg_insert(tables[name]).values(**row)
            if name != "users":
                stmt = stmt.on_conflict_do_update(
                    index_elements=["id"], set_={k: v for k, v in row.items() if k != "id"})
            await conn.execute(stmt)
    # Keep every sequence past the ids just written (Neon's are below the gap).
    await open_id_gap(conn, gap=0)


def _since(state, override: datetime | None) -> datetime:
    if override is not None:
        return override if override.tzinfo else override.replace(tzinfo=timezone.utc)
    if not state.stale_since:
        raise ReconcileError("the local data isn't stale: nothing to reconcile")
    if state.stale_since == "unknown":
        raise ReconcileError(
            "the local copy's date is unknown (BACKUP_DIR was unset): pass since=<time of the last backup>")
    return datetime.fromisoformat(state.stale_since)


async def reconcile(*, apply: bool = False, since: datetime | None = None, cfg: Settings = settings,
                    notifier: Notifier | None = None) -> dict[str, Any]:
    """Preview (default) or merge Neon's changes after T into the live local
    data. Raises ReconcileError (nothing merged)."""
    import app.database as database
    from app.services import db_switch
    from app.services.failover import is_quota_error

    state = load_state(cfg.db_state_path)
    if state.active != "local":
        raise ReconcileError("the API isn't on the local database: nothing to reconcile")
    t = _since(state, since)

    neon_engine = create_async_engine(cfg.database_url, connect_args={"timeout": CONNECT_TIMEOUT_S})
    try:
        async with neon_engine.connect() as conn:
            neon = await read_neon_changes(conn, t)
    except Exception as exc:
        if is_quota_error(exc):
            raise ReconcileError("Neon still refuses connections over its quota: wait for the reset") from exc
        raise ReconcileError(f"couldn't read Neon: {exc.__class__.__name__}: {exc}") from exc
    finally:
        await neon_engine.dispose()

    async def plan_on(conn) -> Plan:
        return plan_merge(neon, *await read_local(conn, neon))

    if not apply:
        async with database.engine.connect() as conn:
            plan = await plan_on(conn)
        return _report(plan, t, applied=False)

    async with db_switch.state_lock:
        if not await db_switch.write_gate.pause(db_switch.DRAIN_TIMEOUT_S):
            raise ReconcileError(f"writes were still running after {db_switch.DRAIN_TIMEOUT_S} s; nothing merged")
        try:
            async with database.engine.begin() as conn:
                plan = await plan_on(conn)
                await write_plan(conn, plan)
            state = load_state(cfg.db_state_path)
            state.stale_since = None
            state.id_gap_opened = False
            save_state(cfg.db_state_path, state)
        finally:
            db_switch.write_gate.resume()

    report = _report(plan, t, applied=True)
    logger.info("reconciled: %s", report["message"])
    await (notifier or Notifier(cfg.discord_webhook_url)).send(
        "Neon's changes merged into the local database", report["message"], color=GREEN)
    return report


def _report(plan: Plan, since: datetime, *, applied: bool) -> dict[str, Any]:
    verb = "merged" if applied else "would merge"
    message = f"{verb} {plan.total} rows changed on Neon after {since.isoformat()}"
    if plan.notes:
        message += f"; {len(plan.notes)} notes"
    if applied:
        message += ". The local data is no longer stale: switch to Neon with POST /admin/database/switch?to=neon"
    return {
        "applied": applied,
        "since": since,
        "tables": {name: c.as_dict() for name, c in plan.counts.items()},
        "notes": plan.notes,
        "message": message,
    }
