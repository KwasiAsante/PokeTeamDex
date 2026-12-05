"""Tag sync tests (#462): push ops, tag_ids on teams/folders, delete cascade, pull.

Needs a real PostgreSQL (tags use INTEGER[] and a partial unique index), so the
module is skipped unless TEST_DATABASE_URL is set. The database's tables are
dropped and recreated, so only use a database whose data can be lost, such as
the local compose one (never production):

    TEST_DATABASE_URL=postgresql+asyncpg://dev:dev@localhost:5432/poketeamdex \
        python -m pytest tests/test_sync_tags.py
"""

import os
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set (needs PostgreSQL)"
)

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import app.models  # noqa: E402,F401 — registers every model
from app.database import Base  # noqa: E402
from app.models.team import Tag, Team, TeamFolder  # noqa: E402
from app.models.user import User  # noqa: E402
from app.routers.sync import pull, push  # noqa: E402
from app.schemas.team import SyncPushRequest  # noqa: E402


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


async def _user(db, email: str = "a@example.com") -> User:
    user = User(email=email, hashed_password="x")
    db.add(user)
    await db.commit()
    return user


async def _push(db, user, *ops):
    return await push(SyncPushRequest.model_validate({"ops": list(ops)}), user, db)


def _created(resp, entity_type: str) -> dict[int, int]:
    return {c.client_local_id: c.remote_id for c in resp.created if c.entity_type == entity_type}


async def _get(db, model, id_):
    # populate_existing refreshes from the database without expiring other
    # objects (an expired User would lazy-load outside the async context).
    q = select(model).where(model.id == id_).execution_options(populate_existing=True)
    return (await db.execute(q)).scalar_one()


@pytest.mark.asyncio
async def test_tag_create_and_assign_in_same_batch(db):
    user = await _user(db)
    # The team op comes first in the batch; tag ops still run before it.
    resp = await _push(
        db, user,
        {"type": "team_create", "client_local_id": 1, "name": "Rain", "tag_client_local_ids": [10, 11]},
        {"type": "tag_create", "client_local_id": 10, "name": "VGC", "color": 0xFFCC0000},
        {"type": "tag_create", "client_local_id": 11, "name": "Ladder"},
        {"type": "folder_create", "client_local_id": 5, "name": "F", "tag_client_local_ids": [11]},
    )
    tags = _created(resp, "tag")
    team = await _get(db, Team, _created(resp, "team")[1])
    folder = await _get(db, TeamFolder, _created(resp, "folder")[5])
    assert team.tag_ids == [tags[10], tags[11]]
    assert folder.tag_ids == [tags[11]]
    vgc = await _get(db, Tag, tags[10])
    assert vgc.color == 0xFFCC0000  # fits: the column is BIGINT


@pytest.mark.asyncio
async def test_tag_create_reuses_existing_name_ignoring_case(db):
    user = await _user(db)
    first = _created(await _push(db, user, {"type": "tag_create", "client_local_id": 1, "name": "VGC"}), "tag")[1]
    second = _created(await _push(db, user, {"type": "tag_create", "client_local_id": 2, "name": "vgc"}), "tag")[2]
    assert first == second
    rows = (await db.execute(select(Tag).where(Tag.user_id == user.id))).scalars().all()
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_tag_ids_of_other_users_or_deleted_tags_are_dropped(db):
    alice = await _user(db, "alice@example.com")
    bob = await _user(db, "bob@example.com")
    bobs_tag = _created(await _push(db, bob, {"type": "tag_create", "client_local_id": 1, "name": "Bob"}), "tag")[1]
    resp = await _push(
        db, alice,
        {"type": "tag_create", "client_local_id": 1, "name": "Mine"},
        {"type": "tag_create", "client_local_id": 2, "name": "Gone"},
    )
    mine, gone = _created(resp, "tag")[1], _created(resp, "tag")[2]
    await _push(db, alice, {"type": "tag_delete", "remote_id": gone})

    resp = await _push(db, alice, {
        "type": "team_create", "client_local_id": 1, "name": "T",
        "tag_ids": [mine, bobs_tag, gone, mine, 999999],
    })
    team = await _get(db, Team, _created(resp, "team")[1])
    assert team.tag_ids == [mine]


@pytest.mark.asyncio
async def test_update_ops_only_touch_tags_when_flagged(db):
    user = await _user(db)
    resp = await _push(
        db, user,
        {"type": "tag_create", "client_local_id": 1, "name": "A"},
        {"type": "tag_create", "client_local_id": 2, "name": "B"},
        {"type": "team_create", "client_local_id": 1, "name": "T", "tag_client_local_ids": [1]},
        {"type": "folder_create", "client_local_id": 1, "name": "F", "tag_client_local_ids": [1]},
    )
    a, b = _created(resp, "tag")[1], _created(resp, "tag")[2]
    team_id, folder_id = _created(resp, "team")[1], _created(resp, "folder")[1]

    # A plain rename (old clients send no tag fields) keeps the tags.
    await _push(
        db, user,
        {"type": "team_update", "remote_id": team_id, "name": "T2"},
        {"type": "folder_update", "remote_id": folder_id, "name": "F2"},
    )
    assert (await _get(db, Team, team_id)).tag_ids == [a]
    assert (await _get(db, TeamFolder, folder_id)).tag_ids == [a]

    await _push(
        db, user,
        {"type": "team_update", "remote_id": team_id, "name": "T2", "update_tag_ids": True, "tag_ids": [b, a]},
        {"type": "folder_update", "remote_id": folder_id, "name": "F2", "update_tag_ids": True},
    )
    assert (await _get(db, Team, team_id)).tag_ids == [b, a]
    assert (await _get(db, TeamFolder, folder_id)).tag_ids == []


@pytest.mark.asyncio
async def test_tag_update_rename_recolour_reorder_and_name_clash(db):
    user = await _user(db)
    resp = await _push(
        db, user,
        {"type": "tag_create", "client_local_id": 1, "name": "A", "color": 1},
        {"type": "tag_create", "client_local_id": 2, "name": "B"},
    )
    a, b = _created(resp, "tag")[1], _created(resp, "tag")[2]

    await _push(db, user, {"type": "tag_update", "remote_id": a, "name": "Alpha", "update_sort_order": True, "sort_order": 3})
    tag = await _get(db, Tag, a)
    assert (tag.name, tag.color, tag.sort_order) == ("Alpha", 1, 3)  # color kept: no update_color

    await _push(db, user, {"type": "tag_update", "remote_id": a, "name": "Alpha", "update_color": True, "color": None})
    assert (await _get(db, Tag, a)).color is None

    # Renaming onto B's name is skipped, but updated_at moves so the client re-pulls.
    before = (await _get(db, Tag, a)).updated_at
    await _push(db, user, {"type": "tag_update", "remote_id": a, "name": "b"})
    tag = await _get(db, Tag, a)
    assert tag.name == "Alpha"
    assert tag.updated_at > before

    # Changing only the case of its own name is fine.
    await _push(db, user, {"type": "tag_update", "remote_id": b, "name": "b"})
    assert (await _get(db, Tag, b)).name == "b"


@pytest.mark.asyncio
async def test_tag_delete_strips_id_and_bumps_updated_at(db):
    user = await _user(db)
    resp = await _push(
        db, user,
        {"type": "tag_create", "client_local_id": 1, "name": "Keep"},
        {"type": "tag_create", "client_local_id": 2, "name": "Drop"},
        {"type": "team_create", "client_local_id": 1, "name": "Tagged", "tag_client_local_ids": [1, 2]},
        {"type": "team_create", "client_local_id": 2, "name": "Untouched", "tag_client_local_ids": [1]},
        {"type": "folder_create", "client_local_id": 1, "name": "F", "tag_client_local_ids": [2]},
    )
    keep, drop = _created(resp, "tag")[1], _created(resp, "tag")[2]
    tagged, untouched = _created(resp, "team")[1], _created(resp, "team")[2]
    folder_id = _created(resp, "folder")[1]
    untouched_before = (await _get(db, Team, untouched)).updated_at
    tagged_before = (await _get(db, Team, tagged)).updated_at

    await _push(db, user, {"type": "tag_delete", "remote_id": drop})

    assert (await _get(db, Tag, drop)).is_deleted
    t = await _get(db, Team, tagged)
    assert t.tag_ids == [keep]
    assert t.updated_at > tagged_before
    assert (await _get(db, TeamFolder, folder_id)).tag_ids == []
    u = await _get(db, Team, untouched)
    assert u.tag_ids == [keep]
    assert u.updated_at == untouched_before

    # The name is free again for a new tag.
    again = _created(await _push(db, user, {"type": "tag_create", "client_local_id": 9, "name": "Drop"}), "tag")[9]
    assert again != drop


@pytest.mark.asyncio
async def test_pull_returns_tags_and_tag_ids_with_since_filter(db):
    user = await _user(db)
    resp = await _push(
        db, user,
        {"type": "tag_create", "client_local_id": 1, "name": "VGC"},
        {"type": "team_create", "client_local_id": 1, "name": "T", "tag_client_local_ids": [1]},
        {"type": "folder_create", "client_local_id": 1, "name": "F", "tag_client_local_ids": [1]},
    )
    tag_id = _created(resp, "tag")[1]

    full = await pull(user, db, since=None)
    assert [t.id for t in full.tags] == [tag_id]
    assert full.tags[0].name == "VGC"
    assert full.teams[0].tag_ids == [tag_id]
    assert full.folders[0].tag_ids == [tag_id]

    later = datetime.now(timezone.utc) + timedelta(minutes=1)
    assert (await pull(user, db, since=later)).tags == []

    other = await _user(db, "other@example.com")
    assert (await pull(other, db, since=None)).tags == []
