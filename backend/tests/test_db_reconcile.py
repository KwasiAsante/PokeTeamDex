"""Merging Neon's changes into a stale local copy (#569): the merge plan (no
database), and, with TEST_DATABASE_URL, the id gap and a full merge between
two real databases (TEST_DATABASE_URL as the local copy, a second database
created next to it as Neon). Their tables are dropped and recreated: only use
a database whose data can be lost."""

import os
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException

from app.core.config import Settings
from app.services import db_reconcile, db_switch
from app.services.db_reconcile import ReconcileError, plan_merge
from app.services.db_state import DatabaseState, last_backup_time, load_state, save_state

T = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)
BEFORE, AFTER, LATER = T - timedelta(days=1), T + timedelta(hours=1), T + timedelta(hours=2)


def _team(id_, user=1, updated=AFTER, **kw):
    return {"id": id_, "user_id": user, "folder_id": None, "name": f"team {id_}", "format_label": None,
            "sort_order": 0, "is_box": False, "tag_ids": [], "created_at": BEFORE, "updated_at": updated,
            "is_deleted": False, **kw}


def _plan(neon, local_rows=None, local_ids=None, emails=None, tag_names=None):
    return plan_merge(neon, local_rows or {}, local_ids or {"users": {1}}, emails or {}, tag_names or {})


# -- the plan ------------------------------------------------------------------------------------


def test_rows_the_local_data_lacks_are_inserted_and_newer_ones_update():
    plan = _plan(
        {"teams": [_team(5), _team(6, updated=LATER), _team(7, updated=AFTER)]},
        local_rows={"teams": {6: _team(6, updated=BEFORE), 7: _team(7, updated=LATER)}},
        local_ids={"users": {1}, "teams": {6, 7}},
    )
    assert [r["id"] for r in plan.writes["teams"]] == [5, 6]
    assert plan.counts["teams"].as_dict() == {"inserted": 1, "updated": 1, "kept_local": 1, "unchanged": 0, "skipped": 0}


def test_identical_rows_are_left_alone():
    plan = _plan({"teams": [_team(6)]}, local_rows={"teams": {6: _team(6)}}, local_ids={"users": {1}, "teams": {6}})
    assert plan.writes == {} and plan.counts["teams"].unchanged == 1


def test_a_new_account_whose_email_exists_locally_is_skipped_with_its_rows():
    user = {"id": 40, "email": "Someone@Example.com", "hashed_password": "x", "created_at": AFTER}
    plan = _plan({"users": [user], "teams": [_team(9, user=40)]}, emails={"someone@example.com": 3})
    assert plan.writes == {}
    assert plan.counts["users"].skipped == 1 and plan.counts["teams"].skipped == 1
    assert "account was skipped" in plan.notes[-1]
    assert not any("example.com" in n.lower() for n in plan.notes)          # ids only in the report


def test_a_new_account_and_its_rows_come_back_together():
    user = {"id": 40, "email": "new@example.com", "hashed_password": "x", "created_at": AFTER}
    folder = {"id": 8, "user_id": 40, "name": "F", "sort_order": 0, "tag_ids": [], "created_at": AFTER,
              "updated_at": AFTER, "is_deleted": False}
    plan = _plan({"users": [user], "team_folders": [folder], "teams": [_team(9, user=40, folder_id=8)]})
    assert [r["id"] for r in plan.writes["users"]] == [40]
    assert plan.writes["teams"][0]["folder_id"] == 8


def test_missing_references():
    slot = {"id": 3, "team_id": 77, "instance_id": None, "updated_at": AFTER}
    plan = _plan({"teams": [_team(9, folder_id=55)], "team_slots": [slot]})
    assert plan.writes["teams"][0]["folder_id"] is None                   # optional: dropped
    assert "team_slots" not in plan.writes and "team is missing" in plan.notes[-1]   # required: skipped


def test_a_new_tag_whose_name_exists_locally_maps_to_the_local_tag():
    tag = {"id": 21, "user_id": 1, "name": "VGC", "color": None, "sort_order": 0, "created_at": AFTER,
           "updated_at": AFTER, "is_deleted": False}
    plan = _plan({"tags": [tag], "teams": [_team(9, tag_ids=[21, 4, 99])]},
                 local_ids={"users": {1}, "tags": {4, 12}}, tag_names={(1, "vgc"): 12})
    assert "tags" not in plan.writes
    assert plan.writes["teams"][0]["tag_ids"] == [12, 4]                   # 21 → 12; unknown 99 dropped


# -- the stale copy's date ---------------------------------------------------------------------------


def test_the_copy_dates_from_the_start_of_the_backup_that_restored_it(tmp_path):
    (tmp_path / ".last_success").write_text("1797555600")                # 01:00
    assert last_backup_time(str(tmp_path)) == "2026-12-18T01:00:00+00:00"
    (tmp_path / ".last_copy_started").write_text("1797552000")           # 00:00, preferred
    assert last_backup_time(str(tmp_path)) == "2026-12-18T00:00:00+00:00"


# -- the endpoint ------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reconcile_endpoint(monkeypatch):
    from app.routers import admin

    monkeypatch.setattr(admin.settings, "notify_update_secret", "s3cret")
    seen = []

    async def fake(*, apply, since):
        seen.append((apply, since))
        if since is not None:
            raise ReconcileError("the local data isn't stale: nothing to reconcile")
        return {"applied": apply, "since": T, "tables": {}, "notes": [], "message": "would merge 0 rows"}

    monkeypatch.setattr(db_reconcile, "reconcile", fake)
    with pytest.raises(HTTPException) as info:
        await admin.reconcile_database(x_admin_secret="wrong", apply=False, since=None)
    assert info.value.status_code == 401
    assert (await admin.reconcile_database(x_admin_secret="s3cret", apply=False, since=None)).applied is False
    with pytest.raises(HTTPException) as info:
        await admin.reconcile_database(x_admin_secret="s3cret", apply=True, since=T)
    assert info.value.status_code == 409


@pytest.mark.asyncio
async def test_nothing_to_reconcile_unless_on_a_stale_local_copy(tmp_path):
    cfg = Settings(database_url="postgresql+asyncpg://neon/db", secret_key="x",
                   db_state_path=str(tmp_path / "database.json"))
    with pytest.raises(ReconcileError, match="isn't on the local database"):
        await db_reconcile.reconcile(cfg=cfg)
    save_state(cfg.db_state_path, DatabaseState(active="local"))
    with pytest.raises(ReconcileError, match="isn't stale"):
        await db_reconcile.reconcile(cfg=cfg)
    save_state(cfg.db_state_path, DatabaseState(active="local", stale_since="unknown"))
    with pytest.raises(ReconcileError, match="since="):
        await db_reconcile.reconcile(cfg=cfg)


# -- two real databases ---------------------------------------------------------------------------------

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
needs_pg = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set (needs PostgreSQL)")
NEON_DB = "test_reconcile_neon"


@pytest_asyncio.fixture
async def two_databases(monkeypatch, tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.database as database
    import app.models  # noqa: F401 — registers every model
    from app.core.write_gate import WriteGate
    from app.database import Base

    admin = create_async_engine(TEST_DATABASE_URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text(f"DROP DATABASE IF EXISTS {NEON_DB} WITH (FORCE)"))
        await conn.execute(text(f"CREATE DATABASE {NEON_DB}"))
    await admin.dispose()
    neon_url = TEST_DATABASE_URL.rsplit("/", 1)[0] + f"/{NEON_DB}"

    local, neon = create_async_engine(TEST_DATABASE_URL), create_async_engine(neon_url)
    seed = """
        INSERT INTO users (id, email, hashed_password, created_at) VALUES
            (1, 'a@example.com', 'x', :before), (2, 'b@example.com', 'x', :before);
        INSERT INTO tags (id, user_id, name, sort_order, created_at, updated_at, is_deleted) VALUES
            (1, 1, 'Rain', 0, :before, :before, false);
        INSERT INTO teams (id, user_id, name, sort_order, is_box, tag_ids, created_at, updated_at, is_deleted) VALUES
            (1, 1, 'Old', 0, false, '{1}', :before, :before, false),
            (2, 2, 'Both', 0, false, '{}', :before, :before, false);
        INSERT INTO team_slots (id, team_id, slot, pokemon_id, created_at, updated_at, is_deleted) VALUES
            (1, 1, 1, 25, :before, :before, false);
    """
    for engine in (local, neon):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
            for stmt in filter(str.strip, seed.split(";")):
                await conn.execute(text(stmt), {"before": BEFORE})
            for t in db_reconcile.ID_TABLES:
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('public.{t}', 'id'), "
                    f"COALESCE((SELECT max(id) FROM public.{t}), 1))"))

    monkeypatch.setattr(database, "engine", local)
    monkeypatch.setattr(db_switch, "write_gate", WriteGate())
    cfg = Settings(database_url=neon_url, local_database_url=TEST_DATABASE_URL, secret_key="x",
                   db_state_path=str(tmp_path / "database.json"))
    save_state(cfg.db_state_path, DatabaseState(active="local", stale_since=T.isoformat()))
    try:
        yield cfg, local, neon
    finally:
        await local.dispose()
        await neon.dispose()


class Notes:
    def __init__(self):
        self.sent = []

    async def send(self, title, description="", **kw):
        self.sent.append(title)


@needs_pg
@pytest.mark.asyncio
async def test_a_merge_between_two_real_databases(two_databases):
    from sqlalchemy import text

    cfg, local, neon = two_databases
    async with local.begin() as conn:
        gaps = await db_reconcile.open_id_gap(conn)
    assert gaps["teams"] == 2 + db_reconcile.SEQUENCE_GAP

    async def run(conn, sql, **params):
        return await conn.execute(text(sql), {"after": AFTER, "later": LATER, **params})

    # After T on Neon: a new account with a team and a slot, an edit to an old
    # team, a deleted slot, and an edit to team 2 that the local side beats.
    async with neon.begin() as conn:
        await run(conn, "INSERT INTO users (email, hashed_password, created_at) VALUES ('c@example.com', 'x', :after)")
        await run(conn, "INSERT INTO teams (user_id, name, sort_order, is_box, tag_ids, created_at, updated_at, is_deleted)"
                        " VALUES (3, 'Neon new', 0, false, '{1}', :after, :after, false)")
        await run(conn, "INSERT INTO team_slots (team_id, slot, pokemon_id, created_at, updated_at, is_deleted)"
                        " VALUES (3, 1, 6, :after, :after, false)")
        await run(conn, "UPDATE teams SET name = 'Old (edited on Neon)', updated_at = :after WHERE id = 1")
        await run(conn, "UPDATE team_slots SET is_deleted = true, updated_at = :after WHERE id = 1")
        await run(conn, "UPDATE teams SET name = 'Both (Neon)', updated_at = :after WHERE id = 2")
    # Meanwhile on the stale local copy: a new team (beyond the gap) and a later edit of team 2.
    async with local.begin() as conn:
        await run(conn, "INSERT INTO teams (user_id, name, sort_order, is_box, tag_ids, created_at, updated_at, is_deleted)"
                        " VALUES (1, 'Local new', 0, false, '{}', :later, :later, false)")
        await run(conn, "UPDATE teams SET name = 'Both (local)', updated_at = :later WHERE id = 2")

    preview = await db_reconcile.reconcile(cfg=cfg, notifier=Notes())
    assert preview["applied"] is False
    assert preview["tables"]["teams"] == {"inserted": 1, "updated": 1, "kept_local": 1, "unchanged": 0, "skipped": 0}
    async with local.connect() as conn:
        assert (await conn.scalar(text("SELECT count(*) FROM teams"))) == 3              # nothing written

    notes = Notes()
    done = await db_reconcile.reconcile(apply=True, cfg=cfg, notifier=notes)
    assert done["applied"] and notes.sent == ["Neon's changes merged into the local database"]
    async with local.connect() as conn:
        names = dict((await conn.execute(text("SELECT id, name FROM teams"))).all())
        assert names == {1: "Old (edited on Neon)", 2: "Both (local)", 3: "Neon new",
                         2 + db_reconcile.SEQUENCE_GAP + 1: "Local new"}
        assert await conn.scalar(text("SELECT email FROM users WHERE id = 3")) == "c@example.com"
        assert await conn.scalar(text("SELECT is_deleted FROM team_slots WHERE id = 1")) is True
        assert await conn.scalar(text("SELECT team_id FROM team_slots WHERE id = 2")) == 3
        # Merged rows look new to devices; the new ids stay past the gap.
        assert await conn.scalar(text("SELECT updated_at FROM teams WHERE id = 3")) > LATER
        assert await conn.scalar(text("SELECT nextval(pg_get_serial_sequence('public.teams', 'id'))")) \
            > 2 + db_reconcile.SEQUENCE_GAP
    state = load_state(cfg.db_state_path)
    assert state.stale_since is None and state.active == "local"

    with pytest.raises(ReconcileError, match="isn't stale"):
        await db_reconcile.reconcile(cfg=cfg)


@needs_pg
@pytest.mark.asyncio
async def test_neon_over_quota_is_reported_and_nothing_merges(two_databases, monkeypatch):
    cfg, _, _ = two_databases

    async def over_quota(conn, since):
        raise Exception("Your account or project has exceeded the quota.")

    monkeypatch.setattr(db_reconcile, "read_neon_changes", over_quota)
    with pytest.raises(ReconcileError, match="wait for the reset"):
        await db_reconcile.reconcile(apply=True, cfg=cfg, notifier=Notes())
    assert load_state(cfg.db_state_path).stale_since == T.isoformat()
