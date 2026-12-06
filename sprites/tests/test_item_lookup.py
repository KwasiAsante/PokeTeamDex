"""Item lookup and preferences (#411, #417): ItemChooser, the items section
of preferences.yaml, the /v1/items routes and `resolve --item`.

Uses the item index of tests/test_items.py: PokéAPI and PokeSprite item
files, a custom file for an old name (leek), real item names.
"""

import json
import os

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.index.build import build_index
from app.index.db import connect, index_path
from app.lookup import prefs as prefs_mod
from app.lookup.__main__ import main as lookup_main
from app.lookup.item_chooser import ItemChooser
from app.lookup.prefs import PreferenceError, from_yaml
from app.main import create_app
from tests.test_index import _quiet
from tests.test_items import data  # noqa: F401 (fixture)

SECRET = "test-secret"
AUTH = {"X-Admin-Secret": SECRET}
SEED = from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8"))


@pytest.fixture
def conn(data):  # noqa: F811
    build_index(data, log=_quiet)
    c = connect(index_path(data.data_dir))
    prefs_mod.ensure_seeded(c)
    yield c
    c.close()


def _chooser(conn, prefs=None):
    return ItemChooser(conn, prefs or prefs_mod.load(conn))


def _picked(conn, key, prefs=None):
    choice = _chooser(conn, prefs).choose(key)
    return (choice.asset.source, choice.asset.path, choice.why) if choice else None


# ── the seed ─────────────────────────────────────────────────────────────────


def test_seed_prefers_pokesprite_then_pokeapi(conn):
    assert _picked(conn, "leftovers") == ("pokesprite", "items/hold-item/leftovers.png", "sprite.any[0]")
    # No PokeSprite file here: PokéAPI's plain icon (a Z-Crystal's --held).
    assert _picked(conn, "normalium-z") == ("pokeapi", "sprites/items/normalium-z--held.png", "sprite.any[3]")
    # Machines (#523): PokeSprite's disc in the type of the move (tm01: Normal
    # in every game, so tm01 itself too) ...
    assert _picked(conn, "tm01") == ("pokesprite", "items/tm/normal.png", "sprite.any[0]")
    assert _picked(conn, "tm01@red-blue") == ("pokesprite", "items/tm/normal.png", "sprite.any[0]")
    # ... else PokéAPI's type disc (Charm, Fairy, in Scarlet/Violet) ...
    assert _picked(conn, "tm02@scarlet-violet") == ("pokeapi", "sprites/items/tm-fairy.png", "sprite.any[1]")
    # ... else the generic disc: no Dragon disc here; Curse was ??? in Gen 2.
    assert _picked(conn, "tm02") == ("pokeapi", "sprites/items/tm-normal.png", "sprite.any[2]")
    assert _picked(conn, "tm02@gold-silver") == ("pokeapi", "sprites/items/tm-normal.png", "sprite.any[2]")
    # Variant-only items: the pin, the icon PokéAPI shows.
    assert _picked(conn, "bike") == ("pokeapi", "sprites/items/bike--green.png", "pin")
    # Custom art is never a default.
    assert _picked(conn, "pink-bow") is None


def test_old_names_answer_like_their_item(conn):
    assert _picked(conn, "leek") == _picked(conn, "stick") == ("pokeapi", "sprites/items/stick.png", "sprite.any[3]")
    assert {a.path for a in _chooser(conn).assets("leek")} == {"sprites/items/stick.png", "items/leek/sprite.png"}


def test_own_rules_and_pins(conn):
    prefs = prefs_mod.load(conn)
    prefs.items.own_rules["leftovers"] = {"sprite": {"any": [prefs_mod.Candidate(source="pokeapi")]}}
    assert _picked(conn, "leftovers", prefs) == ("pokeapi", "sprites/items/leftovers.png", "leftovers: sprite.any[0]")
    # A pin wins; one to a file the index doesn't have is skipped.
    prefs.items.pins["leftovers"] = [prefs_mod.Pin("sprite", "custom", "items/leek/sprite.png")]
    assert _picked(conn, "leftovers", prefs)[2] == "pin"
    prefs.items.pins["leftovers"] = [prefs_mod.Pin("sprite", "pokeapi", "sprites/items/gone.png")]
    assert _picked(conn, "leftovers", prefs)[2] == "leftovers: sprite.any[0]"
    # A bike rule for its yellow look.
    prefs.items.pins.pop("bike")
    prefs.items.own_rules["bike"] = {"sprite": {"any": [prefs_mod.Candidate(source="pokeapi", style="yellow")]}}
    assert _picked(conn, "bike", prefs)[1] == "sprites/items/bike--yellow.png"


def test_items_are_seeded_into_an_index_with_pokemon_preferences(data):  # noqa: F811
    build_index(data, log=_quiet)
    c = connect(index_path(data.data_dir))
    prefs_mod.save(c, from_yaml("rules: {icon: {any: [{source: pokesprite}]}}"))
    assert prefs_mod.load(c).items is None
    assert prefs_mod.ensure_seeded(c) is True
    loaded = prefs_mod.load(c)
    assert loaded.items == SEED.items and set(loaded.rules) == {"icon"}  # the Pokémon's untouched
    c.close()


# ── YAML ─────────────────────────────────────────────────────────────────────


def test_items_and_misc_sections_round_trip(conn):
    text = """
items:
  rules:
    sprite:
      any:
      - {source: pokesprite, style: ''}
  keys:
    leek:
      pins:
      - {source: custom, path: items/leek/sprite.png, note: fan art}
    bike:
      rules:
        sprite:
          any:
          - {source: pokeapi, style: yellow}
misc:
  rules:
    ribbon:
      any:
      - {source: pokesprite, style: gen-8}
    origin-mark:
      any:
      - {source: pokesprite, style: home}
  keys:
    ribbon/champion-ribbon:
      pins:
      - {source: custom, path: misc/ribbon/champion-ribbon/sprite--fan.png}
"""
    prefs = from_yaml(text)
    assert from_yaml(prefs_mod.to_yaml(prefs)) == prefs
    prefs_mod.save(conn, prefs)
    loaded = prefs_mod.load(conn)
    # The pin sent for the old name is stored on its item.
    assert "leek" not in loaded.items.pins and loaded.items.pins["stick"][0].note == "fan art"
    assert loaded.misc == prefs.misc
    assert loaded.items.own_rules["bike"] == prefs.items.own_rules["bike"]


@pytest.mark.parametrize("text, message", [
    ("items: {rules: {icon: {any: []}}}", "unknown target"),
    ("items: {rules: {sprite: {5: []}}}", "the only scope"),
    ("items: {rules: {sprite: {any: [{use: home}]}}}", "unknown key"),
    ("items: {rules: {sprite: {any: [{style: ''}]}}}", "needs 'source'"),
    ("items: {keys: {bike: {pins: [{field: home, source: a, path: b}]}}}", "the only field"),
    ("items: {keys: {bike: {pins: [{source: a, path: b}, {source: a, path: c}]}}}", "one pin per key"),
    ("items: {pins: {}}", "expected 'rules' and/or 'keys'"),
    ("misc: {rules: {sprite: {any: []}}}", "unknown target"),
])
def test_invalid_item_and_misc_preferences(text, message):
    with pytest.raises(PreferenceError, match=message):
        from_yaml(text)


def test_seed_pins_point_at_files_pokeapi_has():
    # Each pinned item has no plain icon anywhere: checked on the real index (#417).
    assert set(SEED.items.pins) == {"bike", "contest-costume", "leaf-letter"}
    assert all(p.source == "pokeapi" and p.path.startswith("sprites/items/") for ps in SEED.items.pins.values()
               for p in ps)


# ── API ──────────────────────────────────────────────────────────────────────


@pytest.fixture
def client(data):  # noqa: F811
    build_index(data, log=_quiet)
    settings = Settings(data_dir=data.data_dir, shared_dir=data.shared_dir,
                        public_base_url="https://sprites.example.test", admin_secret=SECRET)
    app = create_app(settings)
    app.state.flush_cache = lambda ids: "ok (test)"
    return TestClient(app)


def test_item_resolved(client):
    r = client.get("/v1/items/Leftovers/resolved?explain=true")
    assert r.status_code == 200
    body = r.json()
    assert body["key"] == "leftovers" and body["why"] == "sprite.any[0]"
    assert body["sprite"].endswith("/items/hold-item/leftovers.png") and body["sprite"].startswith("https://")
    assert client.get("/v1/items/leftovers/resolved").json()["why"] is None
    assert client.get("/v1/items/pink-bow/resolved").json()["sprite"] is None
    assert client.get("/v1/items/not-an-item/resolved").status_code == 404
    assert client.get("/v1/items/pikachu/resolved").status_code == 404  # a Pokémon, not an item


def test_items_resolve_batch(client):
    r = client.post("/v1/items/resolve", json={"keys": ["leftovers", "LEEK", "nope", "leftovers"]})
    results = r.json()["results"]
    assert list(results) == ["leftovers", "LEEK", "nope"]
    assert results["LEEK"]["sprite"].endswith("/sprites/items/stick.png") and results["nope"] is None
    assert client.post("/v1/items/resolve", json={"keys": []}).status_code == 422
    assert client.post("/v1/items/resolve", json={"keys": ["x"] * 501}).status_code == 422


def test_item_assets(client):
    body = client.get("/v1/items/leftovers/assets").json()
    assert body["count"] == 2 and set(body["sources"]) == {"pokeapi", "pokesprite"}
    assert body["sources"]["pokesprite"]["item"][0]["path"] == "items/hold-item/leftovers.png"
    assert client.get("/v1/items/nope/assets").status_code == 404


def test_pokemon_lookup_ignores_item_preferences(client):
    assert client.get("/v1/pokemon/giratina-origin/resolved").status_code == 200
    assert client.get("/v1/pokemon/leftovers/resolved").status_code == 404


def test_admin_export_and_import_items(client):
    doc = client.get("/v1/admin/preferences", headers=AUTH).json()
    assert doc["items"]["rules"]["sprite"]["any"][0] == {"source": "pokesprite", "style": ""}
    assert doc["items"]["keys"]["bike"]["pins"][0]["path"] == "sprites/items/bike--green.png"
    text = client.get("/v1/admin/preferences/export", headers=AUTH).text
    assert "items:" in text
    r = client.put("/v1/admin/preferences/export", headers=AUTH, content=(
        "rules: {}\nitems:\n  keys:\n    not-an-item: {pins: [{source: pokeapi, path: sprites/items/stick.png}]}\n"
        "    stick: {pins: [{source: pokeapi, path: sprites/items/gone.png}]}\n"))
    warnings = r.json()["warnings"]
    assert any("not-an-item: not an item name" in w for w in warnings)
    assert any("stick: pins pokeapi/sprites/items/gone.png" in w for w in warnings)
    # A document without items keeps them.
    client.put("/v1/admin/preferences/export", headers=AUTH, content="rules: {}\n")
    assert "not-an-item" in client.get("/v1/admin/preferences", headers=AUTH).json()["items"]["keys"]


def test_cli_resolve_item(data, capsys):  # noqa: F811
    build_index(data, log=_quiet)
    assert lookup_main(["resolve", "--item", "leftovers", "--explain"], data) == 0
    out = capsys.readouterr().out
    assert "items/hold-item/leftovers.png" in out and "[sprite.any[0]]" in out
    assert lookup_main(["resolve", "--item", "pikachu"], data) == 1


def test_a_lookup_request_reads_one_snapshot(client, monkeypatch):
    """Every query of a request runs in one read transaction, then the
    connection is closed. Outside a transaction each SELECT rechecks the WAL
    index: on a Docker bind mount a 500-key batch took 1.3 s, not 0.03 s, and
    timed out in the backend."""
    import sqlite3

    from app.lookup import api

    seen: list[tuple[sqlite3.Connection, bool]] = []

    class Spy(ItemChooser):
        def choose(self, key, assets=None):
            seen.append((self.conn, self.conn.in_transaction))
            return super().choose(key, assets)

    monkeypatch.setattr(api, "ItemChooser", Spy)
    r = client.post("/v1/items/resolve", json={"keys": ["leftovers", "leek", "normalium-z"]})
    assert r.status_code == 200 and r.json()["results"]["leftovers"]["sprite"]
    assert len(seen) == 3 and all(in_tx for _, in_tx in seen)
    assert len({id(c) for c, _ in seen}) == 1
    with pytest.raises(sqlite3.ProgrammingError):  # closed after the request
        seen[0][0].execute("SELECT 1")


# ── item change report (#422) ────────────────────────────────────────────────


def test_item_snapshot_outcomes(conn, tmp_path):
    from app.lookup.item_snapshot import compare_items

    up = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/"
    snap = tmp_path / "items.json"
    snap.write_text(json.dumps({"items": {
        "leftovers": up + "leftovers.png",             # pokesprite
        "stick": up + "stick.png",                     # same
        "leek": None,                                  # filled (stick's icon)
        "bike": up + "bike--green.png",                # changed: pinned to custom art
        "normalium-z": up + "normalium-z--held.png",   # lost: its own rule finds nothing
        "made-up-item": up + "made-up-item.png",       # unknown
    }}), encoding="utf-8")
    prefs = prefs_mod.load(conn)
    prefs.items.pins["bike"] = [prefs_mod.Pin("sprite", "custom", "items/leek/sprite.png")]
    prefs.items.own_rules["normalium-z"] = {"sprite": {"any": [prefs_mod.Candidate(source="pokesprite")]}}
    report = compare_items(_chooser(conn, prefs), snap)
    assert {r.key: r.outcome for r in report.rows} == {
        "leftovers": "pokesprite", "stick": "same", "leek": "filled",
        "bike": "changed", "normalium-z": "lost", "made-up-item": "unknown"}
    assert not report.ok  # a lost item fails the report


@pytest.mark.skipif(not os.environ.get("SPRITES_SNAPSHOT_DATA_DIR"),
                    reason="needs a real data folder: SPRITES_SNAPSHOT_DATA_DIR=<dir with index.sqlite>")
def test_real_item_snapshot():
    """Acceptance (#422): with the seed preferences no catalog item loses its
    sprite, and every catalog name is an item key."""
    from pathlib import Path

    from app.lookup.item_snapshot import compare_items

    c = connect(index_path(Path(os.environ["SPRITES_SNAPSHOT_DATA_DIR"])))
    report = compare_items(ItemChooser(c, SEED))
    assert report.ok and not report.counts["unknown"], "\n".join(
        r.line() for r in report.rows if r.outcome in ("lost", "unknown"))
