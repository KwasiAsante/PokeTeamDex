"""In-memory pokemon_resolved rows and key-only reads (#553): a detail
screen's several requests for one Pokémon read its row from the database
once, and endpoints that need a field or two read only those JSON keys.
No network or database: PokéAPI is a mock, the database a fake that records
what it's asked."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.dml import Delete, Insert

from app.routers.admin import clear_pokemon_cache
from app.services.pokemon_resolver import PokemonResolverService, _RowMemo, pokemon_resolver_service

VENUSAUR = {
    "name": "venusaur",
    "types": [{"type": {"name": "grass"}}],
    "stats": [{"stat": {"name": "hp"}, "base_stat": 80}],
    "abilities": [{"slot": 1, "ability": {"name": "overgrow"}, "is_hidden": False}],
    "moves": [],
    "forms": [{"name": "venusaur"}],
    "sprites": {"front_default": "https://example.test/3.png"},
}
SPECIES = {"name": "venusaur", "varieties": []}
SPECIES_INFO = {"english_name": "Venusaur", "gen": 1, "species_name": "venusaur"}


class _Row:
    def __init__(self, data: dict, resolved_at: datetime, ttl_days: int = 7):
        self.data, self.resolved_at, self.ttl_days = data, resolved_at, ttl_days


class _Result:
    def __init__(self, row=None, fields=None, rowcount=0):
        self._row, self._fields, self.rowcount = row, fields, rowcount

    def scalar_one_or_none(self):
        return self._row

    def mappings(self):
        return self

    def one_or_none(self):
        return self._fields


class FakeDB:
    """pokemon_resolved by gen for one Pokémon. Records every SELECT's SQL."""

    def __init__(self):
        self.rows: dict[int, _Row] = {}
        self.selects: list[str] = []

    async def execute(self, stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        params = compiled.params
        if isinstance(stmt, Insert):
            self.rows[params["gen"]] = _Row(params["data"], params["resolved_at"])
            return _Result()
        if isinstance(stmt, Delete):
            n = len(self.rows)
            self.rows.clear()
            return _Result(rowcount=n)
        self.selects.append(str(compiled))
        row = self.rows.get(next(v for k, v in params.items() if k.startswith("gen")))
        if row is None:
            return _Result()
        # A key-only read: its labels are the JSON keys it asked for.
        keys = [c.key for c in stmt.selected_columns]
        if keys != ["pokemon_id", "gen", "data", "resolved_at", "ttl_days"]:
            return _Result(fields={k: row.data.get(k) for k in keys})
        return _Result(row=row)

    async def commit(self):
        pass


@pytest.fixture
def service():
    svc = PokemonResolverService()
    svc._fetch_pokeapi = AsyncMock(return_value=(VENUSAUR, SPECIES, SPECIES_INFO))  # type: ignore[method-assign]
    svc._fetch_varieties = AsyncMock(return_value=[])  # type: ignore[method-assign]
    svc._fetch_forms = AsyncMock(return_value=[])  # type: ignore[method-assign]
    svc._resolve_name_or_id = AsyncMock(return_value=3)  # type: ignore[method-assign]
    return svc


@pytest.mark.asyncio
async def test_a_fetched_row_is_served_from_memory(service):
    db = FakeDB()
    await service._resolve_data(3, 9, [], db)          # miss: fetched and stored
    db.selects.clear()
    await service._resolve_data(3, 9, [], db)
    await service.resolve_smogon("3", None, db)
    await service.resolve_flavor_text("3", "en", db)
    assert db.selects == []
    assert service._fetch_pokeapi.await_count == 1


@pytest.mark.asyncio
async def test_a_row_read_from_the_table_is_read_once(service):
    db = FakeDB()
    await service._resolve_data(3, 9, [], db)
    service.forget_cached_rows()                       # as after a restart
    db.selects.clear()
    await service._resolve_data(3, 9, [], db)
    await service._resolve_data(3, 9, [], db)
    assert len(db.selects) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("call, keys", [
    (lambda s, db: s.resolve_smogon("3", None, db), ["name", "smogon_analyses"]),
    (lambda s, db: s.resolve_flavor_text("3", None, db), ["name", "flavor_text_entries"]),
    (lambda s, db: s.resolve_varieties("3", 9, db), ["name", "varieties"]),
    (lambda s, db: s.resolve_forms("3", 9, db), ["name", "forms"]),
])
async def test_endpoints_needing_a_field_read_only_those_keys(service, call, keys):
    db = FakeDB()
    await service._resolve_data(3, 9, [], db)
    service.forget_cached_rows()
    db.selects.clear()
    await call(service, db)
    sql = db.selects[0]
    for key in keys:
        assert f"pokemon_resolved.data -> %(data_" in sql and f"AS {key}" in sql
    assert "pokemon_resolved.data," not in sql and "pokemon_resolved.data \n" not in sql
    assert "SELECT pokemon_resolved.pokemon_id" not in sql


@pytest.mark.asyncio
async def test_admin_eviction_drops_the_shared_resolvers_rows(monkeypatch):
    svc = pokemon_resolver_service
    svc._row_memo.put(3, 9, {"name": "venusaur"}, datetime.now(timezone.utc), 7)
    svc._row_memo.put(6, 9, {"name": "charizard"}, datetime.now(timezone.utc), 7)
    monkeypatch.setattr("app.routers.admin._require_admin_secret", lambda _: None)

    await clear_pokemon_cache(db=FakeDB(), x_admin_secret="x", ids=[3], clear_all=False)
    assert svc._row_memo.get(3, 9) is None
    assert svc._row_memo.get(6, 9) is not None

    await clear_pokemon_cache(db=FakeDB(), x_admin_secret="x", ids=[], clear_all=True)
    assert svc._row_memo.get(6, 9) is None


def test_memo_forgets_expired_rows():
    memo = _RowMemo()
    old = datetime.now(timezone.utc) - timedelta(days=8)
    memo.put(3, 9, {"name": "venusaur"}, old, 7)
    assert memo.get(3, 9) is None


def test_memo_forgets_by_id_across_gens():
    memo = _RowMemo()
    now = datetime.now(timezone.utc)
    for gen in (5, 9):
        memo.put(3, gen, {}, now, 7)
    memo.put(6, 9, {}, now, 7)
    memo.forget([3])
    assert memo.get(3, 5) is None and memo.get(3, 9) is None
    assert memo.get(6, 9) is not None


def test_memo_drops_the_least_recently_used_row():
    memo = _RowMemo(size=2)
    now = datetime.now(timezone.utc)
    memo.put(1, 9, {}, now, 7)
    memo.put(2, 9, {}, now, 7)
    memo.get(1, 9)                                     # 2 is now the oldest
    memo.put(3, 9, {}, now, 7)
    assert memo.get(2, 9) is None
    assert memo.get(1, 9) is not None and memo.get(3, 9) is not None


def test_memo_treats_a_naive_time_as_utc():
    memo = _RowMemo()
    memo.put(3, 9, {}, datetime.now(timezone.utc).replace(tzinfo=None), 7)
    assert memo.get(3, 9) is not None
