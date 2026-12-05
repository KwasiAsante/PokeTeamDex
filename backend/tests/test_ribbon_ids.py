"""Ribbon IDs (#491): pre-#490 IDs mapped to today's and retired ones dropped,
on every incoming ribbon list (sync push, PUT slot, PATCH instance) and by
migration 0012, whose frozen maps must match shared/ribbons.json."""

import importlib.util
import json
import os
import sys
import types
from pathlib import Path
from unittest import mock

import pytest

from app.schemas.team import InstanceUpdate, SlotUpsert, SyncPushRequest
from app.services import ribbon_ids
from app.services.ribbon_ids import normalize_ribbons

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / "shared" / "ribbons.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _shared_dir(monkeypatch):
    """Read the repo's shared/ribbons.json whatever the working directory."""
    monkeypatch.setattr(ribbon_ids, "_SHARED_DIR", str(ROOT / "shared"))
    ribbon_ids._maps.cache_clear()
    yield
    ribbon_ids._maps.cache_clear()


def _migration():
    """The migration module. backend/alembic/ (the migrations folder) shadows
    the alembic package on the test path, so a stub stands in for its `op`."""
    path = ROOT / "backend" / "alembic" / "versions" / "0012_ribbon_ids.py"
    spec = importlib.util.spec_from_file_location("m0012", path)
    mod = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"alembic": types.SimpleNamespace(op=None)}):
        spec.loader.exec_module(mod)
    return mod


def test_maps_are_read_from_shared():
    legacy, retired = ribbon_ids._maps()
    assert legacy["cool-great"] == "cool-ribbon-super-hoenn"
    assert "bt-normal" in retired and len(legacy) == 65 and len(retired) == 17


@pytest.mark.parametrize("stored, expected", [
    ('["champion","effort"]', '["champion-ribbon","effort-ribbon"]'),
    ('["cool-great","bt-normal","count-50"]', '["cool-ribbon-super-hoenn"]'),
    ('["bt-normal"]', "[]"),  # an empty list, not null: null means "no change" in an update
    ('["champion","champion-ribbon"]', '["champion-ribbon"]'),  # no duplicate
    ('["future-ribbon","effort"]', '["future-ribbon","effort-ribbon"]'),  # unknown IDs kept
])
def test_normalize(stored, expected):
    assert normalize_ribbons(stored) == expected


@pytest.mark.parametrize("stored", [None, '["champion-ribbon", "effort-ribbon"]', "[]", "not json", '{"a": 1}', "[1]"])
def test_unchanged_text_is_returned_as_is(stored):
    assert normalize_ribbons(stored) == stored


def test_without_the_file_ids_are_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(ribbon_ids, "_SHARED_DIR", str(tmp_path))
    ribbon_ids._maps.cache_clear()
    assert normalize_ribbons('["champion"]') == '["champion"]'


def test_every_incoming_schema_normalizes():
    req = SyncPushRequest.model_validate({"ops": [
        {"type": "slot_upsert", "client_local_id": 1, "slot": 1, "pokemon_id": 6, "ribbons": '["champion","bt-great"]'},
        {"type": "instance_create", "client_local_id": 2, "pokemon_id": 6, "inherited_ribbons": '["effort"]'},
        {"type": "instance_update", "remote_id": 3, "inherited_ribbons": '["count-100"]'},
    ]})
    slot, created, updated = req.ops
    assert slot.ribbons == '["champion-ribbon"]'
    assert created.inherited_ribbons == '["effort-ribbon"]'
    assert updated.inherited_ribbons == "[]"
    assert SlotUpsert(slot=1, pokemon_id=6, ribbons='["legend"]').ribbons == '["legend-ribbon"]'
    assert InstanceUpdate(inherited_ribbons='["legend"]').inherited_ribbons == '["legend-ribbon"]'
    assert InstanceUpdate().inherited_ribbons is None  # still "no change"


def test_migration_maps_match_shared_ribbons_json():
    m = _migration()
    assert m.LEGACY == CATALOG["legacyIds"]
    assert m.RETIRED == set(CATALOG["retiredIds"])
    assert (m.revision, m.down_revision) == ("0012", "0011")


@pytest.mark.parametrize("stored", ['["champion","bt-normal","cool-great"]', '["champion-ribbon"]', "[]", "x", '["bt-ultra"]'])
def test_migration_fix_matches_the_service(stored):
    assert _migration().fix(stored) == normalize_ribbons(stored)


# ── migration 0012 on PostgreSQL (CI's service; skipped without it) ──────────

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set (needs PostgreSQL)")
async def test_migration_upgrade_rewrites_stored_ids():
    """Drops and recreates the tables, like tests/test_sync_tags.py."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.models  # noqa: F401 — registers every model
    from app.database import Base

    m = _migration()
    engine = create_async_engine(TEST_DATABASE_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("INSERT INTO users (id, email, hashed_password) VALUES (1, 'a@example.com', 'x')"))
            await conn.execute(text("INSERT INTO teams (id, user_id, name) VALUES (1, 1, 'T')"))
            for slot, ribbons in enumerate(['["champion","bt-normal","cool-great"]', '["effort-ribbon"]', None], 1):
                await conn.execute(text("INSERT INTO team_slots (team_id, slot, pokemon_id, ribbons)"
                                        " VALUES (1, :s, 6, :r)"), {"s": slot, "r": ribbons})
            await conn.execute(text("INSERT INTO pokemon_instances (id, user_id, pokemon_id, inherited_ribbons)"
                                    " VALUES (1, 1, 6, '[\"count-50\",\"effort\"]')"))

            def upgrade(sync_conn):
                m.op = types.SimpleNamespace(get_bind=lambda: sync_conn)
                m.upgrade()

            await conn.run_sync(upgrade)
            slots = (await conn.execute(text("SELECT ribbons FROM team_slots ORDER BY slot"))).scalars().all()
            inherited = (await conn.execute(text("SELECT inherited_ribbons FROM pokemon_instances"))).scalar_one()
        assert slots == ['["champion-ribbon","cool-ribbon-super-hoenn"]', '["effort-ribbon"]', None]
        assert inherited == '["effort-ribbon"]'
    finally:
        await engine.dispose()
