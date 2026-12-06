"""Item gen/display_name fallbacks and machine data in the catalog (#522).

No network: PokéAPI responses are dicts, Showdown data is set on the service,
and machine data is a small in-memory shared/machines.json.
"""

from datetime import datetime, timezone

import pytest
from sqlalchemy.dialects import postgresql

from app.services.catalog_service import (
    CATALOG_VERSION,
    CatalogService,
    _game_indices_gen,
)
from app.services.machine_data import MachineData

MACHINES = {
    "source": {"repo": "PokeAPI/pokeapi", "sha": "abc"},
    "version_groups": {
        "red-blue": {"gen": 1, "order": 3},
        "diamond-pearl": {"gen": 4, "order": 8},
        "sword-shield": {"gen": 8, "order": 21},
        "scarlet-violet": {"gen": 9, "order": 27},
        "legends-za": {"gen": 9, "order": 30},
    },
    "items": {
        "tm02": {"label": "TM02", "kind": "tm", "first_gen": 1, "default": "legends-za", "machines": [
            {"version_group": "red-blue", "move": "razor-wind", "type": "normal"},
            {"version_group": "scarlet-violet", "move": "charm", "type": "fairy"},
            {"version_group": "legends-za", "move": "dragon-claw", "type": "dragon"},
        ]},
        "tm51": {"label": "TM51", "kind": "tm", "first_gen": 4, "default": "diamond-pearl", "machines": [
            {"version_group": "diamond-pearl", "move": "roost", "type": "flying"},
        ]},
        "tr01": {"label": "TR01", "kind": "tr", "first_gen": 8, "default": "sword-shield", "machines": [
            {"version_group": "sword-shield", "move": "body-slam", "type": "normal"},
        ]},
    },
    "moves": {
        "charm": [{"version_group": "scarlet-violet", "item": "tm02"}],
        "dragon-claw": [{"version_group": "legends-za", "item": "tm02"}],
        "razor-wind": [{"version_group": "red-blue", "item": "tm02"}],
    },
}


def _gens(*roman: str) -> list[dict]:
    return [{"game_index": 1, "generation": {"name": f"generation-{r}"}} for r in roman]


def _pokeapi_item(name: str, en: str, *gens: str, category: str = "all-machines") -> dict:
    return {
        "id": 1, "name": name, "category": {"name": category},
        "names": [{"name": f"{en} (fr)", "language": {"name": "fr"}}, {"name": en, "language": {"name": "en"}}],
        "game_indices": _gens(*gens),
        "sprites": {"default": f"https://pokeapi.example/{name}.png"},
        "effect_entries": [],
    }


@pytest.fixture
def service() -> CatalogService:
    svc = CatalogService()
    svc._items_ps = {
        "leftovers": {"name": "Leftovers", "gen": 2},
        "tr01": {"name": "TR01", "gen": 8},
        "helixfossil": {"name": "Helix Fossil", "gen": 3},
    }
    machines = MachineData()
    machines.load_data(MACHINES)
    svc._machines = machines
    return svc


def _merge(svc: CatalogService, pokeapi: dict | None, ps_id: str, raw: dict | None = None):
    raw = raw or svc._items_ps.get(ps_id) or {"name": ps_id.title(), "gen": 1}
    return svc._merge_item(ps_id, raw, pokeapi)


def test_game_indices_gen_is_the_lowest():
    assert _game_indices_gen({"game_indices": _gens("ix", "viii")}) == 8
    assert _game_indices_gen({"game_indices": []}) is None


def test_showdown_item_keeps_showdown_gen_and_name(service):
    entry = _merge(service, _pokeapi_item("leftovers", "Leftovers", "ii", "iii"), "leftovers")
    assert (entry.display_name, entry.gen, entry.is_battle_relevant) == ("Leftovers", 2, True)
    assert entry.machine_kind is None and entry.machines == []


def test_showdown_gen_wins_over_game_indices(service):
    # A gen 1 key item, but Showdown counts from gen 3 (holdable): Showdown wins.
    entry = _merge(service, _pokeapi_item("helix-fossil", "Helix Fossil", "i", "ii"), "helixfossil")
    assert entry.gen == 3


def test_pokeapi_only_item_gets_game_indices_gen_and_english_name(service):
    pokeapi = _pokeapi_item("ability-patch", "Ability Patch", "viii", "ix", category="vitamins")
    entry = _merge(service, pokeapi, "abilitypatch", {"name": "Ability Patch", "gen": 1})
    assert (entry.display_name, entry.gen, entry.is_battle_relevant) == ("Ability Patch", 8, False)


def test_pokeapi_only_item_without_game_indices_is_gen_1(service):
    entry = _merge(service, _pokeapi_item("mystery", "Mystery"), "mystery")
    assert entry.gen == 1


def test_tm_gets_label_name_and_first_machine_gen(service):
    entry = _merge(service, _pokeapi_item("tm02", "TM02", "i", "ii", "ix"), "tm02", {"name": "Tm02", "gen": 1})
    assert (entry.display_name, entry.gen, entry.machine_kind) == ("TM02", 1, "tm")
    assert [(m.version_group, m.gen, m.move, m.type, m.label) for m in entry.machines] == [
        ("red-blue", 1, "razor-wind", "normal", "TM02"),
        ("scarlet-violet", 9, "charm", "fairy", "TM02"),
        ("legends-za", 9, "dragon-claw", "dragon", "TM02"),
    ]
    assert all(m.sprite is None for m in entry.machines)


def test_machine_gen_beats_glitch_game_indices(service):
    # PokéAPI lists TM51 in gen 1 (a glitch item); the machine data says gen 4.
    entry = _merge(service, _pokeapi_item("tm51", "TM51", "i", "iv"), "tm51", {"name": "Tm51", "gen": 1})
    assert entry.gen == 4


def test_tr_keeps_showdown_gen_and_gets_machines(service):
    entry = _merge(service, _pokeapi_item("tr01", "TR01", "viii", "ix"), "tr01")
    assert (entry.display_name, entry.gen, entry.machine_kind, entry.is_battle_relevant) == ("TR01", 8, "tr", True)
    assert [m.move for m in entry.machines] == ["body-slam"]


def test_move_gets_its_machines(service):
    pokeapi_move = {"id": 204, "name": "charm", "type": {"name": "fairy"}, "damage_class": {"name": "status"},
                    "generation": {"name": "generation-ii"}, "effect_entries": []}
    entry = service._merge_move("charm", {"name": "Charm", "type": "fairy", "category": "Status"}, pokeapi_move)
    assert [(m.version_group, m.gen, m.item, m.label) for m in entry.machines] == [
        ("scarlet-violet", 9, "tm02", "TM02")]
    other = service._merge_move("tackle", {"name": "Tackle", "type": "normal", "category": "Physical"}, None)
    assert other.machines == []


# ---------------------------------------------------------------------------
# catalog_cache: version stamp and machine refresh on load
# ---------------------------------------------------------------------------

class _Row:
    def __init__(self, kind: str, name: str, data: dict):
        self.kind, self.name, self.data, self.pokeapi_id = kind, name, data, None
        self.fetched_at = datetime.now(timezone.utc)


class _DB:
    def __init__(self, rows: list[_Row]):
        self._rows = rows

    async def execute(self, _stmt):
        rows = self._rows

        class _Result:
            def scalars(self):
                class _S:
                    def all(self_inner):
                        return rows
                return _S()
        return _Result()


def _rows(service: CatalogService, version: int | None) -> list[_Row]:
    stamp = {} if version is None else {"_catalog_version": version}
    tm02 = _merge(service, _pokeapi_item("tm02", "TM02", "i"), "tm02", {"name": "Tm02", "gen": 1})
    tm02 = tm02.model_copy(update={"machines": []})  # as if machines.json was older
    move = service._merge_move("charm", {"name": "Charm", "type": "fairy", "category": "Status"}, None)
    ability = {"name": "blaze", "display_name": "Blaze", "gen": 3}
    return [
        _Row("item", "tm02", {**tm02.model_dump(mode="json"), **stamp}),
        _Row("move", "charm", {**move.model_dump(mode="json"), **stamp}),
        _Row("ability", "blaze", {**ability, **stamp}),
    ]


@pytest.mark.asyncio
async def test_rows_from_an_older_catalog_version_are_rebuilt(service):
    assert await service.load_from_db(_DB(_rows(service, None))) is False
    assert await service.load_from_db(_DB(_rows(service, CATALOG_VERSION - 1))) is False
    assert not service._loaded


@pytest.mark.asyncio
async def test_misc_rows_without_a_version_do_not_force_a_rebuild(service):
    # MiscService stores its rows (kind "misc") in the same table, unstamped.
    rows = _rows(service, CATALOG_VERSION) + [_Row("misc", "_categories", {"categories": []})]
    assert await service.load_from_db(_DB(rows)) is True


@pytest.mark.asyncio
async def test_current_rows_load_with_machines_from_the_file(service):
    assert await service.load_from_db(_DB(_rows(service, CATALOG_VERSION))) is True
    assert [m.move for m in service._items["tm02"].machines] == ["razor-wind", "charm", "dragon-claw"]
    assert [m.item for m in service._moves["charm"].machines] == ["tm02"]


@pytest.mark.asyncio
async def test_persisted_rows_carry_the_version(service):
    service._items["tm02"] = _merge(service, _pokeapi_item("tm02", "TM02", "i"), "tm02")
    statements = []

    class _Capture:
        async def execute(self, stmt):
            statements.append(stmt)

        async def commit(self):
            pass

    await service._persist_to_db(_Capture())
    params = statements[0].compile(dialect=postgresql.dialect()).params
    data = next(v for k, v in params.items() if k.startswith("data"))
    assert data["_catalog_version"] == CATALOG_VERSION
    assert data["machine_kind"] == "tm"
