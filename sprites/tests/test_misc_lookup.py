"""Misc lookup (#411, #423): MiscChooser with the misc section of
preferences.yaml, the /v1/misc routes and `resolve --misc`.

Uses the index of tests/test_items.py: PokeSprite's champion ribbon (gen-3
only) and GO fire type icon, a custom champion ribbon (style fan), and misc
entries with no files (Galar Mark, Shiny Leaf, the head body style).
"""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.index.build import build_index
from app.index.db import connect, index_path
from app.lookup import prefs as prefs_mod
from app.lookup.__main__ import main as lookup_main
from app.lookup.item_chooser import MiscChooser
from app.lookup.prefs import from_yaml
from app.main import create_app
from tests.test_index import _quiet
from tests.test_items import data  # noqa: F401 (fixture)

SEED = from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8"))
BASE = "https://sprites.example.test"


@pytest.fixture
def conn(data):  # noqa: F811
    build_index(data, log=_quiet)
    c = connect(index_path(data.data_dir))
    prefs_mod.ensure_seeded(c)
    yield c
    c.close()


@pytest.fixture
def client(data):  # noqa: F811
    build_index(data, log=_quiet)
    settings = Settings(data_dir=data.data_dir, shared_dir=data.shared_dir, public_base_url=BASE)
    return TestClient(create_app(settings))


def _picked(conn, key):
    choice = MiscChooser(conn, prefs_mod.load(conn)).choose(key)
    return (choice.asset.source, choice.asset.path, choice.why) if choice else None


# ── the seed ─────────────────────────────────────────────────────────────────


def test_seed_has_a_rule_per_category():
    assert set(SEED.misc.rules) == {"ribbon", "mark", "origin-mark", "special-attribute", "type", "type-logo",
                                    "body-style", "seal"}
    assert all(set(r) == {"any"} for r in SEED.misc.rules.values())
    ribbon = [c.style for c in SEED.misc.rules["ribbon"]["any"]]
    assert ribbon == ["gen-8", "gen-7", "gen-6", "gen-5", "gen-4", "gen-3"]
    # Shadow copies are never a default.
    assert not any("shadow" in (c.style or "") for r in SEED.misc.rules.values() for c in r["any"])


def test_category_rules_choose_the_newest_variant_with_a_file(conn):
    # No gen-8 copy here: the next variant down with a file. The custom
    # ribbon is there too, but custom art is never a default.
    assert _picked(conn, "ribbon/champion-ribbon") == (
        "pokesprite", "misc/ribbon/champion-ribbon.png", "ribbon.any[5]")
    assert _picked(conn, "type/fire") == ("pokesprite", "misc/types/go/fire.png", "type.any[2]")
    assert _picked(conn, "origin-mark/galar") is None  # no file at all


def test_a_keys_own_rule_and_pin_beat_its_category(conn):
    prefs = prefs_mod.load(conn)
    own = from_yaml("misc: {keys: {ribbon/champion-ribbon: {rules: {sprite: {any: "
                    "[{source: custom, style: fan}]}}}}}").misc
    prefs.misc.own_rules.update(own.own_rules)
    prefs_mod.save(conn, prefs, ("misc",))
    assert _picked(conn, "ribbon/champion-ribbon") == (
        "custom", "misc/ribbon/champion-ribbon/sprite--fan.png", "ribbon/champion-ribbon: sprite.any[0]")
    pin = from_yaml("misc: {keys: {type/fire: {pins: [{source: pokesprite, path: misc/types/go/fire.png}]}}}").misc
    prefs.misc.pins.update(pin.pins)
    prefs_mod.save(conn, prefs, ("misc",))
    assert _picked(conn, "type/fire")[2] == "pin"


def test_categories_in_order(conn):
    assert MiscChooser(conn, prefs_mod.load(conn)).categories() == {
        "ribbon": 6, "origin-mark": 1, "special-attribute": 1, "type": 1, "body-style": 1}


# ── routes ───────────────────────────────────────────────────────────────────


def test_list_categories(client):
    r = client.get("/v1/misc")
    assert r.status_code == 200
    assert r.json()["categories"][:2] == [{"category": "ribbon", "count": 6}, {"category": "origin-mark", "count": 1}]


def test_category_entries(client):
    r = client.get("/v1/misc/ribbon")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["category"], body["count"]) == ("ribbon", 6)  # 5 from misc_extra.json (#490)
    by_key = {e["key"]: e for e in body["entries"]}
    star = by_key["ribbon/twinkling-star-ribbon"]
    assert (star["name"], star["origin_gen"], star["sprite"], star["variants"]) == (
        "Twinkling Star Ribbon", 8, None, {})
    entry = by_key["ribbon/champion-ribbon"]
    assert entry["key"] == "ribbon/champion-ribbon" and entry["name"] == "Champion Ribbon"
    assert entry["names"] == {"eng": "Champion Ribbon"}
    assert entry["description"] == "A Ribbon for clearing the Pokémon League." and entry["origin_gen"] == 3
    assert entry["extra"] == {} and entry["why"] is None
    assert entry["sprite"].startswith(BASE) and entry["sprite"].endswith("/misc/ribbon/champion-ribbon.png")
    # Every file, the custom one under its source and label.
    assert set(entry["variants"]) == {"gen-3", "custom/fan"}
    assert entry["variants"]["gen-3"] == entry["sprite"]
    assert entry["variants"]["custom/fan"].endswith("/misc/ribbon/champion-ribbon/sprite--fan.png")


def test_entry_without_files_has_no_sprite(client):
    (entry,) = client.get("/v1/misc/origin-mark").json()["entries"]
    assert entry["key"] == "origin-mark/galar" and entry["sprite"] is None and entry["variants"] == {}


def test_one_entry_with_explain(client):
    r = client.get("/v1/misc/ribbon/champion-ribbon", params={"explain": "true"})
    assert r.status_code == 200
    assert r.json()["why"] == "ribbon.any[5]"
    assert client.get("/v1/misc/ribbon/champion-ribbon").json()["why"] is None
    # Not case-sensitive, like the other lookups.
    assert client.get("/v1/misc/Ribbon/Champion-Ribbon").json()["key"] == "ribbon/champion-ribbon"


def test_unknown_category_or_entry_is_404(client):
    assert client.get("/v1/misc/ribbons").status_code == 404
    assert client.get("/v1/misc/mark").status_code == 404  # no marks in this index
    assert client.get("/v1/misc/ribbon/nope").status_code == 404
    assert client.get("/v1/misc/ribbons/champion-ribbon/assets").status_code == 404


def test_entry_assets(client):
    body = client.get("/v1/misc/ribbon/champion-ribbon/assets").json()
    assert body["key"] == "ribbon/champion-ribbon" and body["count"] == 2
    assert set(body["sources"]) == {"pokesprite", "custom"}
    (ps,) = body["sources"]["pokesprite"]["misc"]
    assert (ps["style"], ps["gen"]) == ("gen-3", 3)


def test_no_index_is_503(tmp_path):
    client = TestClient(create_app(Settings(data_dir=tmp_path, public_base_url=BASE)))
    assert client.get("/v1/misc").status_code == 503


def test_openapi_documents_the_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/v1/misc", "/v1/misc/{category}", "/v1/misc/{category}/{name}",
                 "/v1/misc/{category}/{name}/assets"):
        assert "get" in paths[path], path
    # A dropdown of the categories in the docs; an unknown one is still a 404.
    (param,) = [p for p in paths["/v1/misc/{category}"]["get"]["parameters"] if p["name"] == "category"]
    assert param["schema"]["enum"][:2] == ["ribbon", "mark"] and len(param["schema"]["enum"]) == 8


# ── command line ─────────────────────────────────────────────────────────────


def test_cli_resolve_misc(data, capsys):  # noqa: F811
    build_index(data, log=_quiet)
    assert lookup_main(["resolve", "--misc", "ribbon/champion-ribbon", "--explain"], data) == 0
    out = capsys.readouterr().out
    assert "misc/ribbon/champion-ribbon.png" in out and "[ribbon.any[5]]" in out
    assert lookup_main(["resolve", "--misc", "champion-ribbon"], data) == 1
    assert "not a misc key" in capsys.readouterr().err
