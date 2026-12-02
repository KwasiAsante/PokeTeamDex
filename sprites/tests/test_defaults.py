"""Admin UI global defaults and rule editor (#359): a pick goes first with the
old rules as fallbacks, picks don't pile up, Reset restores the seed, and
the pages render the rules they edit."""

from __future__ import annotations

import json
import re

import pytest

from app.index.db import connect, index_path
from app.lookup import prefs as prefs_mod
from app.ui import defaults as d
from tests.test_lookup import RULES_YAML
from tests.test_ui import UI, client, flushes, settings, signed_in  # noqa: F401 (fixtures)


@pytest.fixture(autouse=True)
def seed_is_the_test_rules(monkeypatch):
    """The tests' database holds RULES_YAML; treat it as preferences.yaml."""
    monkeypatch.setattr(d, "seed", lambda: prefs_mod.from_yaml(RULES_YAML))


def _prefs(settings):
    conn = connect(index_path(settings.data_dir))
    try:
        return prefs_mod.load(conn)
    finally:
        conn.close()


def _bodies(signed_in, field, tab) -> list[list[dict]]:
    html = signed_in.get(f"/admin/defaults/options?field={field}&tab={tab}").text
    return [json.loads(b) for b in re.findall(r"data-body='([^']+)'", html)]


# ── the rule a pick writes ───────────────────────────────────────────────────


def test_pick_goes_first_with_the_old_rules_as_fallbacks(settings):
    prefs = _prefs(settings)
    conn = connect(index_path(settings.data_dir))
    try:
        opts = d.options(conn, "home", "none")
    finally:
        conn.close()
    showdown = next(o for o in opts if o.source == "showdown")
    body = d.pick_body(showdown, "home", prefs, "none")
    # The pick, then home.any's list without the pick's duplicate.
    assert body[0] == {"source": "showdown", "game": "", "style": ""}
    assert body[1:] == [{"source": "pokeapi"}, {"source": "showdown"}]


def test_picks_replace_each_other_and_reset_restores(signed_in, settings):
    first, second = _bodies(signed_in, "home", "none")[:2]
    assert signed_in.put("/v1/admin/preferences/rules/home/none", json=second, headers=UI).status_code == 200
    # Picking again starts from the fallbacks, not from the previous pick.
    again = _bodies(signed_in, "home", "none")
    assert all(len(b) == len(second) for b in again)
    prefs = _prefs(settings)
    assert d.has_pick(prefs, "home", "none")
    assert d.reset_body("home", "none") is None  # the seed has no home.none: Reset deletes it
    assert signed_in.delete("/v1/admin/preferences/rules/home/none", headers=UI).status_code == 200
    assert not d.has_pick(_prefs(settings), "home", "none")


def test_reset_of_a_seeded_rule_restores_the_seed(settings):
    assert d.reset_body("icon_shiny", "any") == [{"source": "pokesprite", "style": "gen8"},
                                                 {"use": "game_front_shiny"}]


def test_a_pick_falls_back_for_pokemon_it_lacks(signed_in):
    # Pick Showdown's HOME renders for the Pokédex: Shellos-East has one,
    # Giratina-Origin only has PokéAPI's, so it keeps that.
    showdown = next(b for b in _bodies(signed_in, "home", "none") if b[0]["source"] == "showdown")
    signed_in.put("/v1/admin/preferences/rules/home/none", json=showdown, headers=UI)
    east = signed_in.get("/v1/pokemon/shellos-east/resolved").json()["sprite_urls"]["home"]
    origin = signed_in.get("/v1/pokemon/giratina-origin/resolved").json()["sprite_urls"]["home"]
    assert east.endswith("home/shellos-east.png") and origin.endswith("other/home/10007.png")
    # Only the Pokédex tab changed.
    gen5 = signed_in.get("/v1/pokemon/shellos-east/resolved?gen=5").json()["sprite_urls"]["home"]
    assert gen5.endswith("home/shellos-east.png")  # home.any already had Showdown second; no regression


def test_every_tab_pick_applies_where_a_tab_has_none(signed_in):
    body = [{"source": "showdown", "style": "dex"}, {"source": "pokeapi", "style": "default"}]
    signed_in.put("/v1/admin/preferences/rules/game_front/any", json=body, headers=UI)
    nogen = signed_in.get("/v1/pokemon/giratina-origin/resolved").json()["sprite_urls"]["game_front"]
    gen5 = signed_in.get("/v1/pokemon/giratina-origin/resolved?gen=5").json()["sprite_urls"]["game_front"]
    assert nogen.endswith("dex/giratina-origin.png") and gen5.endswith("dex/giratina-origin.png")
    # A tab's own pick beats it.
    signed_in.put("/v1/admin/preferences/rules/game_front/5", headers=UI,
                  json=[{"source": "showdown", "gen": 5, "style": ""}])
    gen5 = signed_in.get("/v1/pokemon/giratina-origin/resolved?gen=5").json()["sprite_urls"]["game_front"]
    assert gen5.endswith("gen5/giratina-origin.png")


# ── pages ────────────────────────────────────────────────────────────────────


def test_defaults_page_lists_every_field_with_a_preview(signed_in):
    r = signed_in.get("/admin/defaults?tab=5&sample=giratina-origin")
    assert r.status_code == 200
    for field in prefs_mod.FIELDS:
        assert f'id="d-{field}"' in r.text
    assert 'aria-current="page">Gen 5' in r.text
    assert "versions/generation-v/black-white/animated/10007.gif" in r.text  # the gen 5 preview
    assert "battle_front.5" in r.text
    assert "isn't a Pokémon" in signed_in.get("/admin/defaults?sample=missingno").text
    assert signed_in.get("/admin/defaults?tab=bogus").status_code == 200  # unknown tab → Pokédex


def test_defaults_page_marks_picks_and_offers_reset(signed_in):
    signed_in.put("/v1/admin/preferences/rules/icon/none", headers=UI,
                  json=[{"source": "koenig"}, {"source": "pokesprite", "style": "gen8"}])
    html = signed_in.get("/admin/defaults?tab=none").text
    row = html[html.index('id="d-icon"'):html.index('id="d-icon_shiny"')]
    assert "your pick" in row and 'class="small reset-pick" data-field="icon" data-tab="none"' in row
    assert "data-body" not in row.split("reset-pick")[1].split(">")[0]  # no seed rule: Reset deletes
    other = html[html.index('id="d-home"'):html.index('id="d-home_shiny"')]
    assert "your pick" not in other


def test_options_cover_counts_and_gen_filter(signed_in):
    html = signed_in.get("/admin/defaults/options?field=game_front&tab=8").text
    assert "gen5/giratina-origin.png" not in html  # gen 8 offers no gen 5 sprites
    assert "dex/giratina-origin.png" in html or "dex/shellos-east.png" in html
    icon = signed_in.get("/admin/defaults/options?field=icon&tab=none").text
    assert "covers 3" in icon  # PokeSprite gen8: giratina-origin, shellos-east, frillish (frillish-male is its alias, #390)
    assert 'class="thumb pick-option chosen' in icon  # the current first choice
    assert signed_in.get("/admin/defaults/options?field=nope").status_code == 404


def test_rules_page_and_editor(signed_in):
    page = signed_in.get("/admin/rules").text
    assert '<a href="/admin/rules/battle_front/5">Edit</a>' in page
    assert "xerneas" not in page or "/admin/pokemon/xerneas" in page
    editor = signed_in.get("/admin/rules/battle_front/5").text
    data = json.loads(re.search(r'<script type="application/json" id="rule-data">(.*?)</script>', editor, re.S)
                      .group(1))
    assert data["cands"][0] == {"source": "pokeapi", "game": "black-white", "style": "animated"}
    assert data["seeded"] == data["cands"]
    fresh = signed_in.get("/admin/rules/icon_female_shiny/3").text
    assert "doesn't exist yet" in fresh and 'id="delete-rule"' not in fresh
    r = signed_in.get("/admin/rules/_new?target=icon&scope=7")
    assert r.status_code == 303 and r.headers["location"] == "/admin/rules/icon/7"
    assert signed_in.get("/admin/rules/_new?target=bad&scope=7").headers["location"] == "/admin/rules"
    assert signed_in.get("/admin/rules/bad/7").status_code == 404


def test_pages_need_a_session(client):
    for path in ("/admin/defaults", "/admin/rules", "/admin/rules/icon/any"):
        assert client.get(path).status_code == 303
    assert client.get("/admin/defaults/options?field=icon").status_code == 401


def test_options_panel_can_be_closed_and_scripts_are_revalidated(signed_in, client):
    # #391: Change opens the options; Cancel closes them without picking.
    html = signed_in.get("/admin/defaults/options?field=home&tab=none").text
    assert 'class="small close-options">Cancel<' in html
    # The admin's script and styles are checked for a newer copy on every load,
    # so a deploy never leaves a browser running the old script.
    assert signed_in.get("/admin/static/admin.js").headers["cache-control"] == "no-cache"
