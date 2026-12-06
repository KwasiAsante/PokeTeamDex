"""Item and misc keys, matchers and index (#411, #416).

Item names come from a trimmed copy of PokéAPI's item CSVs
(tests/fixtures/pokeapi_csv/items.csv and friends: 23 real items, real ids
and Gen 8 game indices) plus the repo's real shared/ps_data/items.json. No
network.
"""

import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest

from app.config import Settings
from app.index.__main__ import main as index_main
from app.index.build import build_index, other_coverage, queue_rows
from app.index.db import SCHEMA_VERSION, connect, index_path
from app.index.item_matchers import (
    PokeApiItemMatcher,
    PokeSpriteItemMatcher,
    PokeSpriteMiscMatcher,
    match_custom,
    parse_custom_name,
)
from app.index.items import ALIASES, catalog_name, load_items, load_misc, ps_slug
from app.lookup import prefs as prefs_mod
from tests.test_index import FIXTURE_CSV, _publish, _quiet, png

REPO_SHARED = Path(__file__).resolve().parents[2] / "shared"
MACHINES_FIXTURE = Path(__file__).with_name("fixtures") / "machines.json"


def _shared_fixture() -> Path:
    """shared/ for the tests: the repo's real Showdown items, and a small
    machines.json (tests/fixtures/machines.json: tm01, tm02, hm01, and tm99,
    which the item CSVs don't have)."""
    root = Path(tempfile.mkdtemp(prefix="sprites-shared-"))
    (root / "ps_data").mkdir()
    shutil.copy(REPO_SHARED / "ps_data" / "items.json", root / "ps_data" / "items.json")
    shutil.copy(MACHINES_FIXTURE, root / "machines.json")
    return root


SHARED = _shared_fixture()

# Real data/item-map.json entries: PokeSprite file → Gen 8 game index. 894
# and 895 are swapped against PokéAPI upstream (the Eevee file is 894, which
# PokéAPI gives the Pikachu letter): the file name wins.
ITEM_MAP = {
    "item_0001": "ball/master",
    "item_0234": "hold-item/leftovers",
    "item_0221": "evo-item/kings-rock",
    "item_0776": "z-crystals/normalium-z--held",
    "item_0807": "z-crystals/normalium-z--bag",
    "item_0894": "partner-gift/leaf-letter-eevee",
    "item_0895": "partner-gift/leaf-letter-pikachu",
    "item_1231": "mint/attack",
    "item_1232": "mint/attack",
    "item_0328": "tm/normal",
}

MISC_JSON = {
    "ribbon": [{"name": {"eng": "Champion Ribbon"}, "origin_gen": 3,
                "description": {"eng": "A Ribbon for clearing the Pokémon League.", "from_gen": 3},
                "files": {"gen-3": "ribbon/champion-ribbon.png", "gen-8": "ribbon/gen8/champion-ribbon.png"}}],
    "origin-marks": [{"name": {"eng": "Galar Mark"}, "origin_gen": 8,
                      "files": {"legends-arceus": "origin-marks/legends-arceus/galar.png",
                                "home": "origin-marks/home/galar.png"}}],
    "special-attribute": [{"name": {"eng": "Shiny Leaf"}, "origin_gen": 4,
                           "files": {"gen-4": ["special-attribute/shiny-leaf.png",
                                               "special-attribute/shiny-leaf--shadow.png"]}}],
    "types": [{"name": {"eng": "fire"}, "files": {"go": "types/go/fire.png", "gen-8": "types/gen8/fire.png"}}],
    "body-style": [{"name": {"eng": "Pokémon consisting of only a head"},
                    "files": {"gen-6": "body-style/head-gen6.png", "gen-8": "body-style/head-gen8.png"}}],
}


@pytest.fixture(scope="module")
def items():
    return load_items(FIXTURE_CSV, SHARED)


@pytest.fixture(scope="module")
def misc(tmp_path_factory):
    path = tmp_path_factory.mktemp("misc") / "misc.json"
    path.write_text(json.dumps(MISC_JSON), encoding="utf-8")
    return load_misc(path)


@pytest.fixture(scope="module")
def pa_items(items):
    return PokeApiItemMatcher(items)


@pytest.fixture(scope="module")
def ps_items(items, tmp_path_factory):
    root = tmp_path_factory.mktemp("ps")
    (root / "data").mkdir()
    (root / "data" / "item-map.json").write_text(json.dumps(ITEM_MAP), encoding="utf-8")
    return PokeSpriteItemMatcher(items, root)


def _pa(m, path):
    parts = path.removesuffix(".png").split("/")
    return m.match(parts[:-1], parts[-1])


def _ps(m, path):
    parts = path.removesuffix(".png").split("/")
    return m.match(parts[:-1], parts[-1])


# ── keys ────────────────────────────────────────────────────────────────────


def test_item_keys_are_the_backend_catalogs_names(items):
    # The catalog cuts a one-word --suffix off PokéAPI's names; a suffix
    # with a hyphen stays (`--\w+$`), exactly like the backend.
    assert catalog_name("normalium-z--held") == "normalium-z"
    assert catalog_name("bike--green") == "bike"
    assert catalog_name("storage-key--galactic-warehouse") == "storage-key--galactic-warehouse"
    assert ps_slug("PRZ Cure Berry") == "prz-cure-berry"
    assert ps_slug("King's Rock") == "kings-rock"
    assert {"normalium-z", "bike", "storage-key--galactic-warehouse", "leftovers"} <= set(items.items)
    assert "normalium-z--held" not in items.items and "bike--green" not in items.items
    assert items.items["leftovers"].item_id == 211
    assert items.items["leftovers"].category == "held-items"
    assert items.machines("tm") == (
        "tm01", "tm01@red-blue", "tm01@scarlet-violet",
        "tm02", "tm02@gold-silver", "tm02@legends-za", "tm02@scarlet-violet")
    assert items.machines("hm") == ("hm01", "hm01@red-blue")


def test_each_games_machine_is_a_key_like_its_item(items):
    # tm02 teaches Charm (Fairy) in Scarlet/Violet, Dragon Claw (Dragon) in Legends Z-A (#523).
    sv = items.items["tm02@scarlet-violet"]
    assert (sv.item_id, sv.category, sv.alias_of) == (306, "all-machines", None)
    # tm99 isn't in the item CSVs: no keys for it.
    assert not any(k.startswith("tm99") for k in items.items)


def test_disc_keys_by_kind_and_type(items):
    # A disc stands for each game's machine of its kind and type, and for the
    # item whose newest game's machine it matches (tm02: Legends Z-A, Dragon).
    assert items.disc_keys("tm", "fairy") == ("tm02@scarlet-violet",)
    assert items.disc_keys("tm", "dragon") == ("tm02", "tm02@legends-za")
    assert items.disc_keys("tm", "normal") == ("tm01", "tm01@red-blue", "tm01@scarlet-violet")
    assert items.disc_keys("hm", "normal") == ("hm01", "hm01@red-blue")
    assert items.disc_keys("tm", "unknown") == ("tm02@gold-silver",)  # Curse, ???: no disc has it
    assert items.disc_keys("tr", "fire") == ()


def test_machine_key_helpers():
    from app.index.items import machine_key, split_machine_key
    assert machine_key("tm02", "scarlet-violet") == "tm02@scarlet-violet"
    assert split_machine_key("tm02@scarlet-violet") == ("tm02", "scarlet-violet")
    assert split_machine_key("tm02") is None and split_machine_key("@x") is None


def test_no_machines_file_means_no_machine_keys(tmp_path):
    shared = tmp_path / "shared"
    (shared / "ps_data").mkdir(parents=True)
    (shared / "ps_data" / "items.json").write_text("{}", encoding="utf-8")
    items = load_items(FIXTURE_CSV, shared)
    assert items.machines("tm") == ("tm01", "tm02") and items.discs == {}


def test_showdown_only_items_are_keys_and_old_names_alias_their_item(items):
    # Showdown items PokéAPI doesn't have, named like the catalog names them.
    assert items.is_key("pink-bow") and items.items["pink-bow"].item_id is None
    assert items.items["pink-bow"].alias_of is None
    # Renames of items with art answer like those items.
    assert items.canonical("leek") == "stick"
    assert items.canonical("pretty-feather") == "pretty-wing"
    assert items.canonical("berry") == "oran-berry"
    assert items.canonical("miracle-berry") == "lum-berry"
    # By effect: Burnt Berry cured freeze (Aspear), Ice Berry cured a burn (Rawst).
    assert ALIASES["burnt-berry"] == "aspear-berry" and ALIASES["ice-berry"] == "rawst-berry"
    # Aspear isn't in this trimmed CSV, but Showdown has it: still a target.
    assert items.items["aspear-berry"].item_id is None and items.canonical("burnt-berry") == "aspear-berry"
    # Showdown items PokéAPI has are not repeated.
    assert items.items["leftovers"].item_id == 211


def test_no_item_names_without_items_csv(tmp_path):
    assert load_items(tmp_path, SHARED) is None


def test_misc_keys_come_from_misc_json(misc):
    assert set(misc.entries) - EXTRA_KEYS == {"ribbon/champion-ribbon", "origin-mark/galar",
                                              "special-attribute/shiny-leaf", "type/fire", "body-style/head"}
    entry = misc.entries["ribbon/champion-ribbon"]
    assert entry.category == "ribbon" and entry.name == "Champion Ribbon"
    assert entry.data["origin_gen"] == 3


EXTRA_KEYS = {"ribbon/hisui-ribbon", "ribbon/twinkling-star-ribbon", "ribbon/paldea-champion-ribbon",
              "ribbon/once-in-a-lifetime-ribbon", "ribbon/partner-ribbon"}


def test_misc_extra_adds_the_newer_ribbons(misc):
    """misc_extra.json (#490): keys PokeSprite lacks, with no files, for custom art."""
    assert EXTRA_KEYS <= set(misc.entries)
    star = misc.entries["ribbon/twinkling-star-ribbon"]
    assert (star.category, star.name, star.data["origin_gen"]) == ("ribbon", "Twinkling Star Ribbon", 8)
    assert "key" not in star.data
    assert not any(f.key in EXTRA_KEYS for f in misc.files.values())


def test_misc_json_wins_over_misc_extra(tmp_path):
    misc_path, extra = tmp_path / "misc.json", tmp_path / "extra.json"
    misc_path.write_text(json.dumps(MISC_JSON), encoding="utf-8")
    extra.write_text(json.dumps({"_comment": "x", "ribbon": [
        {"key": "champion-ribbon", "name": {"eng": "Other"}, "origin_gen": 9},
        {"key": "new-ribbon", "name": {"eng": "New Ribbon"}}]}), encoding="utf-8")
    m = load_misc(misc_path, extra)
    assert m.entries["ribbon/champion-ribbon"].name == "Champion Ribbon"
    assert m.entries["ribbon/new-ribbon"].name == "New Ribbon"
    assert set(m.entries) & EXTRA_KEYS == set()  # only the given supplement


# ── matchers ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path, keys, style, gen", [
    ("leftovers", ("leftovers",), "", None),
    # A Z-Crystal's held icon is its icon; the bag one is a variant.
    ("normalium-z--held", ("normalium-z",), "", None),
    ("normalium-z--bag", ("normalium-z",), "bag", None),
    ("bike--green", ("bike",), "green", None),
    ("storage-key--galactic-warehouse", ("storage-key--galactic-warehouse",), "", None),
    # <key>-<variant>, a spelling without separators, a typo upstream.
    ("bicycle-yellow", ("bicycle",), "yellow", None),
    ("dropped-item-red", ("dropped-item",), "red", None),
    ("underground/thunderstone", ("thunder-stone",), "underground", None),
    # A gen folder is a style, so it never passes for the plain icon.
    ("gen5/leftovers", ("leftovers",), "gen5", 5),
    ("dream-world/oran-berry", ("oran-berry",), "dream-world", None),
])
def test_pokeapi_item_files(pa_items, path, keys, style, gen):
    m = _pa(pa_items, path)
    assert (m.keys, m.style, m.gen, m.kind, m.domain) == (keys, style, gen, "item", "item")


def test_pokeapi_machine_discs(pa_items):
    # PokéAPI's API shows the generic disc for every TM and HM, and each game's.
    tm = _pa(pa_items, "tm-normal")
    assert tm.keys == (
        "tm01", "tm01@red-blue", "tm01@scarlet-violet",
        "tm02", "tm02@gold-silver", "tm02@legends-za", "tm02@scarlet-violet") and tm.style == "generic"
    assert _pa(pa_items, "hm-normal").keys == ("hm01", "hm01@red-blue")
    # Its type discs are style disc (disc/gen5 in gen5/), for the keys of that type (#523).
    fairy = _pa(pa_items, "tm-fairy")
    assert (fairy.keys, fairy.style) == (("tm02@scarlet-violet",), "disc")
    gen5 = _pa(pa_items, "gen5/tm-normal")
    assert (gen5.keys, gen5.style, gen5.gen) == (("tm01", "tm01@red-blue", "tm01@scarlet-violet"), "disc/gen5", 5)
    # A type no TM of these has, and the TM Case key item (not a disc).
    for extra in ("tm-fire", "hm-water", "unknown", "data-card", "underground/claw-fossil-90",
                  "underground/blue-sphere-big"):
        m = _pa(pa_items, extra)
        assert not m.keys and m.known, extra
    m = _pa(pa_items, "not-an-item")
    assert not m.keys and not m.known and "no item named" in m.reason
    m = _pa(pa_items, "tm-case")
    assert not m.known and "tm-case" in m.reason  # an item, not a disc: no longer an expected extra


@pytest.mark.parametrize("path, keys, style, gen", [
    ("items/hold-item/leftovers", ("leftovers",), "", None),
    ("items-outline/hold-item/leftovers", ("leftovers",), "outline", None),
    ("items/ball/master", ("master-ball",), "", None),
    # Not in the map: <name>-<category word>, then the name itself.
    ("items/berry/oran", ("oran-berry",), "", None),
    ("items/berry/oran-gen7", ("oran-berry",), "gen7", 7),
    ("items/key-item/secret-key-kanto", ("secret-key",), "kanto", None),
    ("items/z-crystals/normalium-z--held", ("normalium-z",), "", None),
    ("items/z-crystals/normalium-z--bag", ("normalium-z",), "bag", None),
    # One icon per stat stands for four natures' mints.
    ("items/mint/attack", ("lonely-mint", "adamant-mint"), "", None),
    # The file name beats the map's (swapped) game index.
    ("items/partner-gift/leaf-letter-eevee", ("leaf-letter",), "eevee", None),
    ("items/partner-gift/leaf-letter-pikachu", ("leaf-letter",), "pikachu", None),
    # The map names evo-item/kings-rock; the hold-item copy is an alternate.
    ("items/evo-item/kings-rock", ("kings-rock",), "", None),
    ("items/hold-item/kings-rock", ("kings-rock",), "alt", None),
    ("items/wonder-launcher/leftovers", ("leftovers",), "wonder-launcher", None),
])
def test_pokesprite_item_files(ps_items, path, keys, style, gen):
    m = _ps(ps_items, path)
    assert (set(m.keys), m.style, m.gen, m.domain) == (set(keys), style, gen, "item")


def test_pokesprite_machine_discs(ps_items):
    # The plain icon of every key of its kind and type (#523).
    assert _ps(ps_items, "items/tm/normal").keys == ("tm01", "tm01@red-blue", "tm01@scarlet-violet")
    dragon = _ps(ps_items, "items-outline/tm/dragon")
    assert (dragon.keys, dragon.style) == (("tm02", "tm02@legends-za"), "outline")
    assert _ps(ps_items, "items/hm/normal").keys == ("hm01", "hm01@red-blue")
    # A type none of them has, and a placeholder.
    for path in ("items/tr/fire", "items/hm/water", "items/etc/unknown-item"):
        m = _ps(ps_items, path)
        assert not m.keys and m.known, path
    m = _ps(ps_items, "items/hold-item/nothing-like-it")
    assert not m.keys and not m.known


@pytest.mark.parametrize("rel, key, style, gen", [
    ("ribbon/champion-ribbon.png", "ribbon/champion-ribbon", "gen-3", 3),
    ("ribbon/gen8/champion-ribbon.png", "ribbon/champion-ribbon", "gen-8", 8),
    ("origin-marks/home/galar.png", "origin-mark/galar", "home", None),
    ("special-attribute/shiny-leaf--shadow.png", "special-attribute/shiny-leaf", "gen-4/shadow", 4),
    ("types/go/fire.png", "type/fire", "go", None),
    ("body-style/head-gen6.png", "body-style/head", "gen-6", 6),
])
def test_misc_files(misc, rel, key, style, gen):
    m = PokeSpriteMiscMatcher(misc).match(rel)
    assert (m.keys, m.style, m.gen, m.kind, m.domain) == ((key,), style, gen, "misc", "misc")


def test_misc_file_not_in_misc_json(misc):
    m = PokeSpriteMiscMatcher(misc).match("ribbon/made-up-ribbon.png")
    assert not m.keys and "isn't in data/misc.json" in m.reason


def test_custom_item_and_misc_names(items, misc):
    assert parse_custom_name("sprite.png") == "" and parse_custom_name("sprite--fanart.webp") == "fanart"
    assert parse_custom_name("icon.png") is None
    m = match_custom("items/leek/sprite.png", items, misc)
    assert m.keys == ("stick",) and m.domain == "item"  # an alias is its item
    m = match_custom("misc/ribbon/champion-ribbon/sprite--fan.png", items, misc)
    assert (m.keys, m.style, m.domain) == (("ribbon/champion-ribbon",), "fan", "misc")
    m = match_custom("misc/ribbon/twinkling-star-ribbon/sprite.png", items, misc)
    assert m.keys == ("ribbon/twinkling-star-ribbon",)  # a misc_extra.json key takes custom art (#490)
    assert "not an item name" in match_custom("items/nope/sprite.png", items, misc).reason
    assert "can't read" in match_custom("items/leftovers/icon.png", items, misc).reason
    assert match_custom("pikachu/artwork.png", items, misc) is None  # a Pokémon's


# ── the index ────────────────────────────────────────────────────────────────


@pytest.fixture
def data(tmp_path) -> Settings:
    s = Settings(data_dir=tmp_path / "data", shared_dir=SHARED)
    _publish(s, "pokeapi-data", {f"data/v2/csv/{p.name}": p.read_bytes() for p in FIXTURE_CSV.glob("*.csv")})
    _publish(s, "pokeapi", {
        "sprites/pokemon/487.png": png(96, 96, b"a"),
        "sprites/items/leftovers.png": png(30, 30, b"i1"),
        "sprites/items/normalium-z--held.png": png(30, 30, b"i2"),
        "sprites/items/tm-normal.png": png(30, 30, b"i3"),
        "sprites/items/tm-fairy.png": png(30, 30, b"i8"),
        "sprites/items/xyz-thing.png": png(30, 30, b"i4"),
        "sprites/items/stick.png": png(30, 30, b"i5"),
        "sprites/items/bike--green.png": png(30, 30, b"i6"),
        "sprites/items/bike--yellow.png": png(30, 30, b"i7"),
    })
    _publish(s, "pokesprite", {
        "data/item-map.json": json.dumps(ITEM_MAP).encode(),
        "data/misc.json": json.dumps(MISC_JSON).encode(),
        "items/hold-item/leftovers.png": png(32, 32, b"p1"),
        "items/tm/normal.png": png(32, 32, b"p2"),
        "misc/ribbon/champion-ribbon.png": png(40, 40, b"m1"),
        "misc/types/go/fire.png": png(40, 40, b"m2"),
    })
    _publish(s, "custom", {
        "items/leek/sprite.png": png(32, 32, b"c1"),
        "misc/ribbon/champion-ribbon/sprite--fan.png": png(40, 40, b"c2"),
    }, revision="2026-12-04T000000")
    return s


def test_build_indexes_item_and_misc_files(data):
    build_index(data, log=_quiet)
    conn = connect(index_path(data.data_dir))
    rows = {(r["source_id"], r["path"]): (r["pokemon_key"], r["domain"], r["kind"], r["style"])
            for r in conn.execute("SELECT a.source_id, a.path, a.kind, a.style, ak.pokemon_key, ak.domain"
                                  " FROM asset a JOIN asset_key ak ON ak.asset_id = a.id")}
    assert rows[("pokeapi", "sprites/items/leftovers.png")] == ("leftovers", "item", "item", "")
    assert rows[("pokeapi", "sprites/items/normalium-z--held.png")] == ("normalium-z", "item", "item", "")
    assert rows[("pokesprite", "items/hold-item/leftovers.png")] == ("leftovers", "item", "item", "")
    assert rows[("pokesprite", "misc/types/go/fire.png")] == ("type/fire", "misc", "misc", "go")
    # A custom file for an alias is filed under its item.
    assert rows[("custom", "items/leek/sprite.png")] == ("stick", "item", "item", "")
    assert rows[("custom", "misc/ribbon/champion-ribbon/sprite--fan.png")][:2] == ("ribbon/champion-ribbon", "misc")
    assert rows[("pokeapi", "sprites/pokemon/487.png")][1] == "pokemon"
    machines = {r[0] for r in conn.execute(
        "SELECT ak.pokemon_key FROM asset_key ak JOIN asset a ON a.id = ak.asset_id"
        " WHERE a.path = 'sprites/items/tm-normal.png'")}
    assert machines == {"tm01", "tm01@red-blue", "tm01@scarlet-violet",
                        "tm02", "tm02@gold-silver", "tm02@legends-za", "tm02@scarlet-violet"}
    disc = {r[0] for r in conn.execute(
        "SELECT ak.pokemon_key FROM asset_key ak JOIN asset a ON a.id = ak.asset_id"
        " WHERE a.path = 'items/tm/normal.png'")}
    assert disc == {"tm01", "tm01@red-blue", "tm01@scarlet-violet"}
    assert conn.execute("SELECT item_id FROM item_key WHERE key = 'tm02@legends-za'").fetchone()[0] == 306

    assert conn.execute("SELECT alias_of FROM item_key WHERE key = 'leek'").fetchone()[0] == "stick"
    assert tuple(conn.execute("SELECT item_id, category FROM item_key WHERE key = 'leftovers'").fetchone()) == (211, "held-items")
    misc_row = conn.execute("SELECT category, name, data FROM misc_key WHERE key = 'ribbon/champion-ribbon'").fetchone()
    assert misc_row[:2] == ("ribbon", "Champion Ribbon") and json.loads(misc_row[2])["origin_gen"] == 3

    # The queue says what each file is; the TM disc is matched now (#523).
    todo = {r["path"]: r["domain"] for r in queue_rows(conn, "todo")}
    assert todo == {"sprites/items/xyz-thing.png": "item"}
    assert queue_rows(conn, "todo", domain="pokemon") == []
    assert queue_rows(conn, "expected", domain="item") == []

    assert "pink-bow" in other_coverage(conn, "item") and "leftovers" not in other_coverage(conn, "item")
    assert "leek" not in other_coverage(conn, "item")  # an alias has no files of its own
    assert other_coverage(conn, "misc") == sorted(
        {"body-style/head", "origin-mark/galar", "special-attribute/shiny-leaf"} | EXTRA_KEYS)
    # misc_extra.json's keys are listed, with no image (#490).
    star = conn.execute("SELECT name, data FROM misc_key WHERE key = 'ribbon/twinkling-star-ribbon'").fetchone()
    assert star[0] == "Twinkling Star Ribbon" and json.loads(star[1])["origin_gen"] == 8


def test_item_assignments_by_hand_survive_rebuilds(data):
    build_index(data, log=_quiet)
    conn = connect(index_path(data.data_dir))
    conn.execute("INSERT INTO manual_key (source_id, path, pokemon_key, domain)"
                 " VALUES ('pokeapi', 'sprites/items/xyz-thing.png', 'leek', 'item')")
    conn.close()
    build_index(data, log=_quiet)
    conn = connect(index_path(data.data_dir))
    row = conn.execute("SELECT ak.pokemon_key, ak.domain, ak.match FROM asset_key ak JOIN asset a ON a.id = ak.asset_id"
                       " WHERE a.path = 'sprites/items/xyz-thing.png'").fetchone()
    assert tuple(row) == ("stick", "item", "manual")  # the alias's item
    assert queue_rows(conn, "todo", domain="item") == []


def test_build_without_item_or_misc_names_leaves_their_files_unmatched(tmp_path):
    s = Settings(data_dir=tmp_path / "data", shared_dir=SHARED)
    _publish(s, "pokeapi-data", {f"data/v2/csv/{p.name}": p.read_bytes() for p in FIXTURE_CSV.glob("*.csv")
                                 if not p.name.startswith("item")})
    _publish(s, "pokeapi", {"sprites/items/leftovers.png": png(30, 30, b"i1")})
    _publish(s, "pokesprite", {"misc/types/go/fire.png": png(40, 40, b"m2")})
    lines = []
    build_index(s, log=lines.append)
    assert any("no item names yet" in line for line in lines)
    assert any("no misc names yet" in line for line in lines)
    conn = connect(index_path(s.data_dir))
    assert {r["domain"] for r in queue_rows(conn, "todo")} == {"item", "misc"}


def test_index_cli_coverage_and_unmatched_by_domain(data, capsys):
    build_index(data, log=_quiet)
    assert index_main(["unmatched", "--domain", "misc"], data) == 0
    assert "0 unmatched" in capsys.readouterr().out
    assert index_main(["unmatched", "--domain", "item"], data) == 1
    assert "xyz-thing.png" in capsys.readouterr().out
    index_main(["coverage", "--items", "--misc"], data)
    out = capsys.readouterr().out
    assert "item  pink-bow: no file" in out and "misc  body-style/head: no file" in out
    assert "misc keys have a file" in out
    assert index_main(["show", "type/fire"], data) == 0
    assert "misc/types/go/fire.png" in capsys.readouterr().out


# ── schema 6 ─────────────────────────────────────────────────────────────────


def _schema_5_index(path: Path) -> None:
    """The four tables as schema 5 had them, with a Pokémon pin, rule and
    hand-made match."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta VALUES ('schema_version', '5');
        CREATE TABLE asset_key (asset_id INTEGER NOT NULL, pokemon_key TEXT NOT NULL,
            match TEXT NOT NULL CHECK (match IN ('auto', 'manual')), PRIMARY KEY (asset_id, pokemon_key));
        CREATE TABLE manual_key (source_id TEXT NOT NULL, path TEXT NOT NULL, pokemon_key TEXT NOT NULL,
            PRIMARY KEY (source_id, path, pokemon_key));
        CREATE TABLE pref_rule (pokemon_key TEXT NOT NULL, slot TEXT NOT NULL, scope TEXT NOT NULL,
            rank INTEGER NOT NULL, source_id TEXT, kind TEXT, gen INTEGER, game TEXT, style TEXT,
            use_field TEXT, applies_to TEXT, of_key TEXT, same_as TEXT,
            distinct_only INTEGER NOT NULL DEFAULT 0, authoritative INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (pokemon_key, slot, scope, rank));
        CREATE TABLE pref_pin (pokemon_key TEXT NOT NULL, field TEXT NOT NULL, gen INTEGER NOT NULL,
            source_id TEXT NOT NULL, path TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (pokemon_key, field, gen));
        INSERT INTO asset_key VALUES (1, 'unown', 'auto');
        INSERT INTO manual_key VALUES ('pokeapi', 'sprites/pokemon/201-zzz.png', 'unown');
        INSERT INTO pref_rule VALUES ('', 'icon', 'any', 0, 'pokesprite', NULL, NULL, NULL, NULL,
            NULL, NULL, NULL, NULL, 0, 0);
        INSERT INTO pref_pin VALUES ('unown', 'home', 0, 'pokeapi', 'home/201-a.png', 'form A');
    """)
    conn.commit()
    conn.close()


def test_schema_5_index_gets_domains_and_keeps_its_preferences(tmp_path):
    path = index_path(tmp_path)
    _schema_5_index(path)
    conn = connect(path)
    assert conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == str(SCHEMA_VERSION)
    for table in ("asset_key", "manual_key", "pref_rule", "pref_pin"):
        assert {r[0] for r in conn.execute(f"SELECT domain FROM {table}")} == {"pokemon"}, table
    assert conn.execute("SELECT note FROM pref_pin WHERE pokemon_key = 'unown'").fetchone()[0] == "form A"
    assert prefs_mod.load(conn).rules["icon"]["any"][0].source == "pokesprite"
    # The domain is part of the key: an item's global rule for the same
    # target and scope doesn't clash with the Pokémon's.
    conn.execute("INSERT INTO pref_rule (pokemon_key, slot, scope, rank, source_id, domain)"
                 " VALUES ('', 'icon', 'any', 0, 'pokeapi', 'item')")
    assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE name LIKE '%_v5'")} == set()


def test_saving_pokemon_preferences_keeps_item_and_misc_ones(tmp_path):
    conn = connect(index_path(tmp_path))
    conn.execute("INSERT INTO pref_rule (pokemon_key, slot, scope, rank, source_id, domain)"
                 " VALUES ('', 'sprite', 'any', 0, 'pokesprite', 'item')")
    conn.execute("INSERT INTO pref_pin (pokemon_key, field, gen, source_id, path, domain)"
                 " VALUES ('bike', 'sprite', 0, 'pokeapi', 'sprites/items/bike--green.png', 'item')")
    prefs_mod.save(conn, prefs_mod.from_yaml("rules:\n  icon:\n    any:\n      - {source: pokesprite}\n"))
    assert conn.execute("SELECT COUNT(*) FROM pref_rule WHERE domain = 'item'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM pref_pin WHERE domain = 'item'").fetchone()[0] == 1
    loaded = prefs_mod.load(conn)
    assert set(loaded.rules) == {"icon"} and loaded.pins == {}  # Pokémon preferences only
