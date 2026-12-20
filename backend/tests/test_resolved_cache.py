"""/resolved cache rows (#376): no gen (the Pokédex) and gen 9 share the
gen-9 row but not their sprites. No network: PokéAPI is a mock, the
database a one-table fake that keeps the rows it's given."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.dml import Insert

from app.schemas.pokemon_resolved import PokemonResolvedResponse, SpriteUrlsFull
from app.services.pokemon_resolver import (
    NO_GEN_SPRITES_KEY,
    PokemonResolverService,
    _cache_row_data,
    _cached_response,
)

RAW = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"
ROOT_FRONT = f"{RAW}/3.png"                                            # the Pokédex's sprite
SV_FRONT = f"{RAW}/versions/generation-ix/scarlet-violet/3.png"        # gen 9's

VENUSAUR = {
    "name": "venusaur",
    "types": [{"type": {"name": "grass"}}, {"type": {"name": "poison"}}],
    "stats": [{"stat": {"name": "hp"}, "base_stat": 80}],
    "abilities": [{"slot": 1, "ability": {"name": "overgrow"}, "is_hidden": False}],
    "moves": [],
    "forms": [{"name": "venusaur"}],
    "sprites": {
        "front_default": ROOT_FRONT,
        "front_shiny": f"{RAW}/shiny/3.png",
        "versions": {"generation-ix": {"scarlet-violet": {"front_default": SV_FRONT}}},
    },
}
SPECIES = {"name": "venusaur", "varieties": []}
SPECIES_INFO = {"english_name": "Venusaur", "gen": 1, "species_name": "venusaur"}


class _Row:
    def __init__(self, data: dict, resolved_at: datetime, ttl_days: int = 7):
        self.data, self.resolved_at, self.ttl_days = data, resolved_at, ttl_days


class _Result:
    def __init__(self, row):
        self._row = row

    def scalar_one_or_none(self):
        return self._row


class FakeDB:
    """pokemon_resolved for one Pokémon: selects return the row of the gen
    in the query, upserts replace it."""

    def __init__(self):
        self.rows: dict[int, _Row] = {}

    async def execute(self, stmt):
        params = stmt.compile(dialect=postgresql.dialect()).params
        if isinstance(stmt, Insert):
            self.rows[params["gen"]] = _Row(params["data"], params["resolved_at"])
            return _Result(None)
        gen = next(v for k, v in params.items() if k.startswith("gen"))
        return _Result(self.rows.get(gen))

    async def commit(self):
        pass


@pytest.fixture
def service():
    svc = PokemonResolverService()
    svc._fetch_pokeapi = AsyncMock(return_value=(VENUSAUR, SPECIES, SPECIES_INFO))  # type: ignore[method-assign]
    svc._fetch_varieties = AsyncMock(return_value=[])  # type: ignore[method-assign]
    svc._fetch_forms = AsyncMock(return_value=[])  # type: ignore[method-assign]
    return svc


async def _front(svc, db, gen):
    return (await svc._resolve_data(3, gen, [], db)).sprite_urls.game_front


@pytest.mark.asyncio
@pytest.mark.parametrize("first", [9, None])
async def test_no_gen_and_gen_9_keep_their_own_sprites_in_either_order(service, first):
    db = FakeDB()
    second = None if first == 9 else 9
    expected = {9: SV_FRONT, None: ROOT_FRONT}
    assert await _front(service, db, first) == expected[first]      # cache miss: fetched
    assert await _front(service, db, second) == expected[second]    # cache hit
    assert await _front(service, db, first) == expected[first]      # still right
    assert service._fetch_pokeapi.await_count == 1                  # one fetch, one row
    assert list(db.rows) == [9]


@pytest.mark.asyncio
async def test_a_gen_9_row_from_before_the_fix_is_fetched_again(service):
    db = FakeDB()
    await _front(service, db, None)
    # A pre-#376 row: no no-gen sprites, and sprite_urls from a no-gen request.
    old = dict(db.rows[9].data)
    old.pop(NO_GEN_SPRITES_KEY)
    old["sprite_urls"] = SpriteUrlsFull(game_front=ROOT_FRONT).model_dump(mode="json")
    db.rows[9] = _Row(old, db.rows[9].resolved_at)
    service.forget_cached_rows()        # read it from the table, as a fresh start would
    assert await _front(service, db, 9) == SV_FRONT
    assert service._fetch_pokeapi.await_count == 2
    assert NO_GEN_SPRITES_KEY in db.rows[9].data


@pytest.mark.asyncio
async def test_other_gens_rows_are_unchanged(service):
    db = FakeDB()
    await service._resolve_data(3, 5, [], db)
    assert NO_GEN_SPRITES_KEY not in db.rows[5].data
    await service._resolve_data(3, 5, [], db)
    assert service._fetch_pokeapi.await_count == 1


def _response(gen: int, front: str) -> PokemonResolvedResponse:
    return PokemonResolvedResponse(
        pokemon_id=3, gen=gen, name="venusaur", types=["Grass"], base_stats={}, abilities=[],
        height=20, weight=1000, species_name="venusaur", smogon_analyses=None, varieties=[], forms=[],
        sprite_urls=SpriteUrlsFull(game_front=front), resolved_at=datetime.now(timezone.utc),
    )


def test_cached_response_picks_the_requests_sprites():
    data = _cache_row_data(_response(9, SV_FRONT), SpriteUrlsFull(game_front=ROOT_FRONT))
    at = datetime.now(timezone.utc)
    assert _cached_response(data, at, 9).sprite_urls.game_front == SV_FRONT
    assert _cached_response(data, at, None).sprite_urls.game_front == ROOT_FRONT
    assert NO_GEN_SPRITES_KEY in data  # the row itself is untouched


def test_cached_response_rejects_unparseable_rows():
    at = datetime.now(timezone.utc)
    assert _cached_response({"name": "venusaur"}, at, 9) is None
    data = _cache_row_data(_response(9, SV_FRONT), None)
    data[NO_GEN_SPRITES_KEY] = {"game_front": 42}
    assert _cached_response(data, at, None) is None
