"""Admin UI for items and misc (#411, #419): the item list and pages, the
misc tabs and pages, their rule editors, the Defaults tabs, and the item
and misc sections of Pins, Overrides, Advanced rules, Custom art and
Unmatched.

Uses the index of tests/test_items.py (real item names, PokéAPI and
PokeSprite item files, a custom file for an old name, PokeSprite misc
files) and signs in like tests/test_ui.py.
"""

from __future__ import annotations

import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from app.index.build import build_index
from app.main import create_app
from tests.test_index import _quiet, png
from tests.test_items import data  # noqa: F401 (fixture)
from tests.test_ui import PASSWORD, UI, backend


@pytest.fixture
def ui(data):  # noqa: F811
    build_index(data, log=_quiet)
    settings = data.model_copy(update={
        "public_base_url": "https://sprites.example.test", "backend_url": "http://api:8000",
        "admin_emails": "ash@example.test", "session_secret": "test-session-key"})
    app = create_app(settings)
    app.state.auth_transport = httpx.MockTransport(backend)
    app.state.flush_cache = lambda ids: "ok (test)"
    app.state.flush_misc = lambda: "ok (misc test)"
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)
    assert client.post("/admin/login", data={"email": "ash@example.test", "password": PASSWORD}).status_code == 303
    return client


def _attr(html: str, name: str) -> list[str]:
    """Every value of an attribute, quoted either way (JSON goes in '…')."""
    pattern = name + r"""=(?:"([^"]*)"|'([^']*)')"""
    return [a or b for a, b in re.findall(pattern, html)]


PAGES = ["/admin/items", "/admin/items/leftovers", "/admin/misc", "/admin/misc/ribbon/champion-ribbon",
         "/admin/rules/items/sprite/any", "/admin/rules/misc/ribbon/any", "/admin/items/leftovers/rules/sprite/any",
         "/admin/misc/ribbon/champion-ribbon/rules/sprite/any", "/admin/defaults/items", "/admin/defaults/misc"]


@pytest.mark.parametrize("path", PAGES)
def test_pages_need_a_session(data, path):  # noqa: F811
    build_index(data, log=_quiet)
    client = TestClient(create_app(data), base_url="https://testserver", follow_redirects=False)
    r = client.get(path)
    assert r.status_code == 303 and r.headers["location"].startswith("/admin/login")


def test_nav_links_items_and_misc(ui):
    html = ui.get("/admin/items").text
    assert 'href="/admin/items"' in html and 'href="/admin/misc"' in html


# ── items ────────────────────────────────────────────────────────────────────


def test_item_list_with_icons_and_filters(ui):
    r = ui.get("/admin/items")
    assert r.status_code == 200
    html = r.text
    assert 'href="/admin/items/leftovers"' in html and "Leftovers" in html
    assert "/items/hold-item/leftovers.png" in html  # PokeSprite's icon, the seed's first choice
    assert 'href="/admin/items/leek"' not in html  # old names aren't listed
    # Search finds an item by its old name too.
    assert 'href="/admin/items/stick"' in ui.get("/admin/items", params={"q": "leek"}).text
    # No image: items no source has a file for.
    missing = ui.get("/admin/items", params={"missing": "true"}).text
    assert 'href="/admin/items/leftovers"' not in missing and 'href="/admin/items/pink-bow"' in missing
    held = ui.get("/admin/items", params={"category": "held-items"}).text
    assert 'href="/admin/items/leftovers"' in held and 'href="/admin/items/tm01"' not in held
    # htmx gets the results only.
    assert "<html" not in ui.get("/admin/items", params={"q": "left"}, headers={"HX-Request": "true"}).text


def test_item_page(ui):
    r = ui.get("/admin/items/leftovers")
    assert r.status_code == 200
    html = r.text
    assert 'data-pins-api="/v1/admin/items/leftovers/pins"' in html
    # Every file, the chosen one marked; each is a pin button.
    assert 'data-path="items/hold-item/leftovers.png"' in html and 'data-path="sprites/items/leftovers.png"' in html
    assert "thumb chosen" in html and "sprite.any[0]" in html
    assert 'data-domain="item"' in html  # Upload your own…
    assert 'name="domain" value="item"' in html
    assert 'href="/admin/items/leftovers/rules/sprite/any"' in html


def test_machine_games_are_on_their_items_page(ui):
    # Not in the list: each game's machine is on its item's page (#523).
    listing = ui.get("/admin/items", params={"q": "tm0"}).text
    assert 'href="/admin/items/tm02"' in listing and "tm02@" not in listing
    html = ui.get("/admin/items/tm02").text
    assert '<section class="card" id="games">' in html
    rows = re.findall(r'href="/admin/items/(tm02%40[a-z-]+)">([^<]+)</a></td>', html)
    assert rows == [("tm02%40legends-za", "Legends Za"), ("tm02%40scarlet-violet", "Scarlet Violet"),
                    ("tm02%40gold-silver", "Gold Silver")]  # newest first
    assert "Charm" in html and "fairy" in html and "Default game" in html
    assert ">TM02<" in html or "<h1>TM02" in html


def test_one_games_machine_page(ui):
    r = ui.get("/admin/items/tm02@scarlet-violet")
    assert r.status_code == 200
    html = r.text
    # Back to its item; what it teaches; its own pins and rule.
    assert '<a href="/admin/items/tm02">TM02</a>' in html
    assert "<th>Game</th><td>Scarlet Violet</td>" in html and "<th>Move</th><td>Charm</td>" in html
    assert "<th>Type</th><td>fairy</td>" in html
    assert 'data-pins-api="/v1/admin/items/tm02%40scarlet-violet/pins"' in html
    assert 'data-path="sprites/items/tm-fairy.png"' in html and 'id="games"' not in html


def test_machine_game_pins_through_the_api(ui):
    pin = {"source": "pokeapi", "path": "sprites/items/tm-normal.png", "note": "test"}
    assert ui.put("/v1/admin/items/tm02@scarlet-violet/pins/sprite", headers=UI, json=pin).status_code == 200
    resolved = ui.get("/v1/items/tm02@scarlet-violet/resolved", params={"explain": "true"}).json()
    assert resolved["why"] == "pin" and resolved["sprite"].endswith("tm-normal.png")
    # The item and its other games keep their own choice.
    assert ui.get("/v1/items/tm02@legends-za/resolved", params={"explain": "true"}).json()["why"] != "pin"


def test_old_names_and_unknown_items(ui):
    r = ui.get("/admin/items/leek")
    assert r.status_code == 303 and r.headers["location"] == "/admin/items/stick"
    assert ui.get("/admin/items/leek/rules/sprite/any").headers["location"] == "/admin/items/stick/rules/sprite/any"
    assert ui.get("/admin/items/nope").status_code == 404


def test_pin_shows_on_the_item_pins_and_overrides(ui):
    r = ui.put("/v1/admin/items/leftovers/pins/sprite", headers=UI,
               json={"source": "pokeapi", "path": "sprites/items/leftovers.png", "note": "test"})
    assert r.status_code == 200, r.text
    html = ui.get("/admin/items/leftovers").text
    assert "badge pin" in html and 'data-api="/v1/admin/items/leftovers/pins/sprite"' in html
    pins = ui.get("/admin/pins").text
    assert 'id="pins-item"' in pins and 'href="/admin/items/leftovers"' in pins
    assert 'data-api="/v1/admin/items/leftovers/pins/sprite"' in pins
    overrides = ui.get("/admin/preferences/overrides").text
    assert 'id="o-item"' in overrides and "/sprites/items/leftovers.png" in overrides
    # The seed's pins (bike…) are listed too.
    assert 'href="/admin/items/bike"' in pins


# ── misc ─────────────────────────────────────────────────────────────────────


def test_misc_tabs_and_grid(ui):
    html = ui.get("/admin/misc").text
    # One tab per category, the first open.
    assert 'href="/admin/misc?category=ribbon" aria-current="page"' in html
    assert 'href="/admin/misc?category=origin-mark"' in html
    assert 'href="/admin/misc/ribbon/champion-ribbon"' in html and "Champion Ribbon" in html
    origin = ui.get("/admin/misc", params={"category": "origin-mark"}).text
    assert 'href="/admin/misc/origin-mark/galar"' in origin and '<span class="none">none</span>' in origin
    assert 'href="/admin/misc/ribbon/champion-ribbon"' not in ui.get(
        "/admin/misc", params={"category": "ribbon", "missing": "true"}).text


def test_misc_page_shows_its_data(ui):
    html = ui.get("/admin/misc/ribbon/champion-ribbon").text
    assert "A Ribbon for clearing the Pokémon League." in html and "gen 3" in html
    assert 'data-pins-api="/v1/admin/misc/ribbon/champion-ribbon/pins"' in html
    assert 'data-path="misc/ribbon/champion-ribbon.png"' in html
    assert 'data-path="misc/ribbon/champion-ribbon/sprite--fan.png"' in html  # custom art, pinnable
    assert 'href="/admin/rules/misc/ribbon/any"' in html
    assert ui.get("/admin/misc/ribbon/nope").status_code == 404


# ── rule editors ─────────────────────────────────────────────────────────────


def _editor(html: str) -> dict:
    root = re.search(r'<div id="rule-editor"([^>]*)>', html).group(1)
    return dict(re.findall(r'data-([a-z]+)="([^"]*)"', root))


def _rule_data(html: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="rule-data">(.*?)</script>', html, re.S).group(1))


def test_global_item_and_misc_rule_editors(ui):
    html = ui.get("/admin/rules/items/sprite/any").text
    assert _editor(html) == {"key": "", "target": "sprite", "scope": "any", "exists": "true", "domain": "item",
                             "api": "/v1/admin/preferences/item-rules/sprite/any", "back": "/admin/rules"}
    assert _rule_data(html)["cands"][0] == {"source": "pokesprite", "style": ""}
    # Item candidates only take a source, gen and style.
    assert 'data-k="use"' not in html and 'data-k="distinct"' not in html and 'data-k="style"' in html
    misc = ui.get("/admin/rules/misc/ribbon/any").text
    assert _editor(misc)["api"] == "/v1/admin/preferences/misc-rules/ribbon/any"
    assert _rule_data(misc)["cands"][0] == {"source": "pokesprite", "style": "gen-8"}
    assert ui.get("/admin/rules/misc/ribbons/any").status_code == 404


def test_own_rule_editors(ui):
    html = ui.get("/admin/items/leftovers/rules/sprite/any").text
    assert _editor(html) == {"key": "leftovers", "target": "sprite", "scope": "any", "exists": "false",
                             "domain": "item", "api": "/v1/admin/items/leftovers/rules/sprite/any",
                             "back": "/admin/items/leftovers#rules"}
    misc = ui.get("/admin/misc/ribbon/champion-ribbon/rules/sprite/any").text
    assert _editor(misc)["api"] == "/v1/admin/misc/ribbon/champion-ribbon/rules/sprite/any"
    assert 'href="/admin/rules/misc/ribbon/any"' in misc  # the default it replaces
    ui.put("/v1/admin/misc/ribbon/champion-ribbon/rules/sprite/any", headers=UI,
           json=[{"source": "custom", "style": "fan"}])
    page = ui.get("/admin/misc/ribbon/champion-ribbon").text
    assert "custom · fan" in page and "Edit its rule" in page
    rules = ui.get("/admin/rules").text
    assert 'id="rules-misc"' in rules and 'href="/admin/misc/ribbon/champion-ribbon#rules"' in rules


def test_advanced_rules_lists_items_and_misc(ui):
    html = ui.get("/admin/rules").text
    assert 'id="rules-item"' in html and 'href="/admin/rules/items/sprite/any"' in html
    assert 'href="/admin/rules/misc/origin-mark/any"' in html


# ── Defaults ─────────────────────────────────────────────────────────────────


def test_defaults_tabs(ui):
    html = ui.get("/admin/defaults").text
    assert 'href="/admin/defaults/items"' in html and 'href="/admin/defaults/misc"' in html
    items = ui.get("/admin/defaults/items").text
    assert 'id="d-sprite"' in items and "/items/hold-item/leftovers.png" in items  # the sample
    assert 'hx-get="/admin/defaults/domain-options?domain=item&target=sprite"' in items
    assert "isn't an item name" in ui.get("/admin/defaults/items", params={"sample": "nope"}).text
    misc = ui.get("/admin/defaults/misc").text
    assert 'id="d-ribbon"' in misc and 'id="d-type"' in misc


def test_defaults_options_and_reset(ui):
    html = ui.get("/admin/defaults/domain-options", params={"domain": "item", "target": "sprite"}).text
    bodies = [json.loads(b) for b in _attr(html, "data-body")]
    # Each pick puts its option first and keeps the rest of the list.
    assert {"source": "pokeapi", "style": "outline"} not in [b[0] for b in bodies]
    pokeapi_plain = next(b for b in bodies if b[0] == {"source": "pokeapi", "style": ""})
    assert pokeapi_plain[1] == {"source": "pokesprite", "style": ""} and len(pokeapi_plain) == 5
    assert set(_attr(html, "data-api")) == {"/v1/admin/preferences/item-rules/sprite/any"}
    assert "thumb pick-option chosen" in html  # the current first candidate
    assert ui.get("/admin/defaults/domain-options", params={"domain": "misc", "target": "nope"}).status_code == 404
    # A pick shows Reset, which restores the seed's list.
    ui.put("/v1/admin/preferences/item-rules/sprite/any", headers=UI, json=pokeapi_plain)
    items = ui.get("/admin/defaults/items").text
    assert "your pick" in items and 'class="small reset-pick"' in items


# ── Custom art, Unmatched ────────────────────────────────────────────────────


def _upload(client, **form):
    return client.post("/v1/admin/custom", headers=UI, data={"artist": "Someone", **form},
                       files={"file": ("x.png", png(32, 32, b"u"), "image/png")})


def test_custom_art_lists_item_and_misc_files(ui):
    assert 'class="upload-domain"' in ui.get("/admin/preferences/custom").text
    assert _upload(ui, domain="item", key="leek", style="fan", pin_field="sprite").status_code == 200
    assert _upload(ui, domain="misc", key="ribbon/champion-ribbon").status_code == 200
    html = ui.get("/admin/preferences/custom").text
    # Leek's art is stored on its item, stick.
    assert '<span class="tag">item</span> <a href="/admin/items/stick">' in html
    assert 'href="/admin/items/stick#f-sprite">stick sprite' in html  # where it's pinned
    assert '<a href="/admin/misc/ribbon/champion-ribbon">Champion Ribbon</a>' in html
    assert "Not pinned anywhere." in html


def test_unmatched_domain_filter(ui):
    everything = ui.get("/admin/unmatched").text
    items = ui.get("/admin/unmatched", params={"domain": "item"}).text
    assert 'value="item" selected' in items
    assert "sprites/items/xyz-thing.png" in items and "sprites/items/xyz-thing.png" in everything
    assert 'list="keys-item"' in items and '<datalist id="keys-item">' in items
    assert "sprites/items/xyz-thing.png" not in ui.get("/admin/unmatched", params={"domain": "misc"}).text


def test_pages_have_every_pin_dialog_element_the_script_needs(ui):
    # The script reads these without a guard; one missing stops the click
    # on a file from opening the pin dialog.
    from app.ui.routes import UI_DIR
    script = (UI_DIR / "static" / "admin.js").read_text(encoding="utf-8")
    needed = set(re.findall(r'getElementById\("(pin-[a-z-]+)"\)\.', script))
    assert {"pin-dialog", "pin-img", "pin-file", "pin-error"} <= needed
    for path in ("/admin/items/leftovers", "/admin/misc/ribbon/champion-ribbon"):
        html = ui.get(path).text
        assert not [i for i in needed if f'id="{i}"' not in html], path
