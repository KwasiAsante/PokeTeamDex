"""Item and misc admin API (#411, #418): rules, pins, preview, YAML import,
the unmatched queue and custom art for items and misc.

Uses the item index of tests/test_items.py.
"""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.admin.backend import ITEMS_NOT_CACHED, flush_misc
from app.config import Settings
from app.index.build import build_index
from app.index.db import connect, index_path
from app.lookup import prefs as prefs_mod
from app.lookup.item_chooser import MiscChooser
from app.main import create_app
from tests.test_index import _quiet, png
from tests.test_items import data  # noqa: F401 (fixture)

SECRET = "test-secret"
AUTH = {"X-Admin-Secret": SECRET}


@pytest.fixture
def client(data):  # noqa: F811
    build_index(data, log=_quiet)
    settings = Settings(data_dir=data.data_dir, shared_dir=data.shared_dir,
                        public_base_url="https://sprites.example.test", admin_secret=SECRET)
    app = create_app(settings)
    client = TestClient(app)
    client.flushes, client.misc_flushes = [], []
    app.state.flush_cache = lambda ids: client.flushes.append(ids) or "ok (test)"
    app.state.flush_misc = lambda: client.misc_flushes.append(True) or "ok (misc test)"
    return client


def _sprite(client, key):
    return client.get(f"/v1/items/{key}/resolved?explain=true").json()


def _prefs(client):
    return client.get("/v1/admin/preferences", headers=AUTH).json()


# ── items ────────────────────────────────────────────────────────────────────


def test_global_item_rule(client):
    r = client.put("/v1/admin/preferences/item-rules/sprite/any", headers=AUTH, json=[{"source": "pokeapi"}])
    assert r.json() == {"ok": True, "cache_flush": ITEMS_NOT_CACHED}
    assert _sprite(client, "leftovers")["sprite"].endswith("/sprites/items/leftovers.png")
    assert client.flushes == [] and client.misc_flushes == []  # the Pokémon's cache isn't touched
    assert _prefs(client)["rules"]  # nor are the Pokémon's rules
    assert client.delete("/v1/admin/preferences/item-rules/sprite/any", headers=AUTH).status_code == 200
    assert _sprite(client, "leftovers")["sprite"] is None
    assert client.delete("/v1/admin/preferences/item-rules/sprite/any", headers=AUTH).status_code == 404


@pytest.mark.parametrize("path, status", [
    ("/v1/admin/preferences/item-rules/icon/any", 404),
    ("/v1/admin/preferences/item-rules/sprite/5", 404),
    ("/v1/admin/items/not-an-item/rules/sprite/any", 404),
    ("/v1/admin/items/pikachu/rules/sprite/any", 404),
    ("/v1/admin/misc/ribbon/nope/rules/sprite/any", 404),
    ("/v1/admin/preferences/misc-rules/sprite/any", 404),  # a misc global rule is per category
    ("/v1/admin/misc/ribbon/champion-ribbon/rules/ribbon/any", 404),  # an own rule is for sprite
])
def test_unknown_targets_scopes_and_keys(client, path, status):
    assert client.put(path, headers=AUTH, json=[{"source": "pokeapi"}]).status_code == status


def test_bad_candidates_are_rejected(client):
    r = client.put("/v1/admin/preferences/item-rules/sprite/any", headers=AUTH, json=[{"use": "home"}])
    assert r.status_code == 422 and "unknown key" in r.json()["detail"]


def test_item_own_rule_by_old_name(client):
    r = client.put("/v1/admin/items/LEEK/rules/sprite/any", headers=AUTH, json=[{"source": "custom"}])
    assert r.status_code == 200
    assert "stick" in _prefs(client)["items"]["keys"]  # stored on its item
    assert _sprite(client, "stick")["why"] == "stick: sprite.any[0]"
    assert client.delete("/v1/admin/items/leek/rules/sprite/any", headers=AUTH).status_code == 200
    assert _sprite(client, "stick")["why"] == "sprite.any[3]"


def test_item_pin(client):
    body = {"source": "pokeapi", "path": "sprites/items/bike--yellow.png", "note": "yellow"}
    r = client.put("/v1/admin/items/bike/pins/sprite", headers=AUTH, json=body)
    assert r.json()["cache_flush"] == ITEMS_NOT_CACHED
    got = _sprite(client, "bike")
    assert got["sprite"].endswith("/bike--yellow.png") and got["why"] == "pin"
    assert _prefs(client)["items"]["keys"]["bike"]["pins"] == [body]
    # The seed's other pins are kept.
    assert "contest-costume" in _prefs(client)["items"]["keys"]
    gone = {"source": "pokeapi", "path": "sprites/items/gone.png"}
    assert client.put("/v1/admin/items/bike/pins/sprite", headers=AUTH, json=gone).status_code == 422
    assert client.put("/v1/admin/items/bike/pins/home", headers=AUTH, json=body).status_code == 404
    assert client.put("/v1/admin/items/bike/pins/sprite", headers=AUTH,
                      json={**body, "gen": 3}).status_code == 422
    assert client.delete("/v1/admin/items/bike/pins/sprite", headers=AUTH).status_code == 200
    assert _sprite(client, "bike")["why"] != "pin"
    assert client.delete("/v1/admin/items/bike/pins/sprite", headers=AUTH).status_code == 404


# ── misc ─────────────────────────────────────────────────────────────────────


def test_misc_rules_and_pins_flush_the_backends_misc_copy(client, data):  # noqa: F811
    r = client.put("/v1/admin/preferences/misc-rules/ribbon/any", headers=AUTH,
                   json=[{"source": "pokesprite"}])
    assert r.json() == {"ok": True, "cache_flush": "ok (misc test)"}
    assert _prefs(client)["misc"]["rules"]["ribbon"] == {"any": [{"source": "pokesprite"}]}

    conn = connect(index_path(data.data_dir))
    chooser = MiscChooser(conn, prefs_mod.load(conn))
    assert chooser.choose("ribbon/champion-ribbon").asset.path == "misc/ribbon/champion-ribbon.png"
    assert chooser.choose("origin-mark/galar") is None  # another category's rule
    conn.close()

    r = client.put("/v1/admin/misc/ribbon/champion-ribbon/rules/sprite/any", headers=AUTH,
                   json=[{"source": "custom", "style": "fan"}])
    assert r.status_code == 200
    pin = {"source": "custom", "path": "misc/ribbon/champion-ribbon/sprite--fan.png"}
    assert client.put("/v1/admin/misc/ribbon/champion-ribbon/pins/sprite", headers=AUTH, json=pin).status_code == 200
    entry = _prefs(client)["misc"]["keys"]["ribbon/champion-ribbon"]
    assert entry["rules"]["sprite"]["any"] == [{"source": "custom", "style": "fan"}] and entry["pins"] == [pin]
    for path in ("/v1/admin/misc/ribbon/champion-ribbon/pins/sprite",
                 "/v1/admin/misc/ribbon/champion-ribbon/rules/sprite/any",
                 "/v1/admin/preferences/misc-rules/ribbon/any"):
        assert client.delete(path, headers=AUTH).status_code == 200
    assert len(client.misc_flushes) == 6 and client.flushes == []
    misc = _prefs(client)["misc"]  # only the other categories' seeded rules are left (#423)
    assert "keys" not in misc and "ribbon" not in misc["rules"] and "origin-mark" in misc["rules"]


# ── preview and YAML ─────────────────────────────────────────────────────────


def test_preview_item_and_misc_rules(client):
    r = client.post("/v1/admin/preferences/preview", headers=AUTH, json={"rule": {
        "domain": "item", "key": None, "target": "sprite", "scope": "any",
        "cands": [{"source": "pokeapi", "style": ""}]}})
    assert r.status_code == 200, r.text
    body = r.json()
    (group,) = body["fields"]
    assert (group["domain"], group["field"]) == ("item", "sprite")
    leftovers = next(i for i in group["items"] if i["key"] == "leftovers")
    assert leftovers["before"].endswith("/items/hold-item/leftovers.png")
    assert leftovers["after"].endswith("/sprites/items/leftovers.png")
    assert (leftovers["before_why"], leftovers["after_why"]) == ("sprite.any[0]", "sprite.any[0]")
    assert body["keys"] == len(group["items"])
    assert _sprite(client, "leftovers")["why"] == "sprite.any[0]"  # nothing saved

    r = client.post("/v1/admin/preferences/preview", headers=AUTH, json={"rule": {
        "domain": "misc", "key": None, "target": "ribbon", "scope": "any",
        "cands": [{"source": "custom", "style": "fan"}]}})
    (group,) = r.json()["fields"]
    assert group["domain"] == "misc" and [i["key"] for i in group["items"]] == ["ribbon/champion-ribbon"]
    (ribbon,) = group["items"]
    assert ribbon["label"] == "Champion Ribbon" and ribbon["before_why"] == "ribbon.any[5]"  # the seed's gen-3
    assert ribbon["after"].endswith("/misc/ribbon/champion-ribbon/sprite--fan.png")

    r = client.post("/v1/admin/preferences/preview", headers=AUTH, json={"rule": {
        "domain": "item", "key": "leek", "target": "sprite", "scope": "any", "cands": [{"source": "custom"}]}})
    assert [i["key"] for i in r.json()["fields"][0]["items"]] == ["stick"]
    assert client.post("/v1/admin/preferences/preview", headers=AUTH, json={"rule": {
        "domain": "ribbons", "target": "sprite", "scope": "any", "cands": []}}).status_code == 422


def test_preview_a_document_with_items(client):
    yaml_doc = client.get("/v1/admin/preferences/export", headers=AUTH).text
    yaml_doc = yaml_doc.replace("path: sprites/items/bike--green.png", "path: sprites/items/bike--yellow.png")
    r = client.post("/v1/admin/preferences/preview", headers=AUTH, json={"yaml": yaml_doc})
    assert [(f["domain"], [i["key"] for i in f["items"]]) for f in r.json()["fields"]] == [("item", ["bike"])]
    # A document without an items section changes no item.
    r = client.post("/v1/admin/preferences/preview", headers=AUTH, json={"yaml": "rules: {}\n"})
    assert all(f["domain"] == "pokemon" for f in r.json()["fields"])


def test_import_reports_the_misc_flush_only_with_a_misc_section(client):
    r = client.put("/v1/admin/preferences/export", headers=AUTH, content="rules: {}\n")
    assert "misc_cache_flush" not in r.json() and client.misc_flushes == []
    r = client.put("/v1/admin/preferences/export", headers=AUTH,
                   content="rules: {}\nmisc:\n  rules:\n    ribbon:\n      any:\n      - {source: pokesprite}\n")
    assert r.json()["misc_cache_flush"] == "ok (misc test)"


# ── unmatched ────────────────────────────────────────────────────────────────

ITEM_FILE = "/v1/admin/files/keys?source=pokeapi&path=sprites/items/xyz-thing.png"


def test_unmatched_by_domain_and_assigning_an_item(client):
    files = client.get("/v1/admin/unmatched?domain=item", headers=AUTH).json()["files"]
    assert [(f["path"], f["domain"]) for f in files] == [("sprites/items/xyz-thing.png", "item")]
    assert client.get("/v1/admin/unmatched?domain=misc", headers=AUTH).json()["count"] == 0
    assert client.get("/v1/admin/unmatched?domain=moves", headers=AUTH).status_code == 422

    assert client.put(ITEM_FILE, headers=AUTH, json={"keys": ["pikachu"]}).status_code == 404  # not an item
    r = client.put(ITEM_FILE, headers=AUTH, json={"keys": ["Leek"]})
    assert r.json() == {"ok": True, "keys": ["stick"], "cache_flush": ITEMS_NOT_CACHED}
    paths = {a["path"] for s in client.get("/v1/items/stick/assets").json()["sources"].values()
             for files in s.values() for a in files}
    assert "sprites/items/xyz-thing.png" in paths
    assigned = client.get("/v1/admin/unmatched?status=assigned&domain=item", headers=AUTH).json()["files"]
    assert assigned[0]["keys"] == ["stick"]
    assert client.put(ITEM_FILE, headers=AUTH, json={"keys": []}).json()["keys"] == []
    assert client.get("/v1/admin/unmatched?domain=item", headers=AUTH).json()["count"] == 1
    assert client.flushes == []


def test_a_misc_file_takes_misc_keys(client, data):  # noqa: F811
    conn = connect(index_path(data.data_dir))
    conn.execute("DELETE FROM asset_key WHERE asset_id ="
                 " (SELECT id FROM asset WHERE path = 'misc/ribbon/champion-ribbon.png')")
    conn.close()
    url = "/v1/admin/files/keys?source=pokesprite&path=misc/ribbon/champion-ribbon.png"
    assert client.put(url, headers=AUTH, json={"keys": ["leftovers"]}).status_code == 404
    r = client.put(url, headers=AUTH, json={"keys": ["ribbon/champion-ribbon"]})
    assert r.json()["keys"] == ["ribbon/champion-ribbon"] and r.json()["cache_flush"] == "ok (misc test)"


# ── custom art ───────────────────────────────────────────────────────────────


def _upload(client, **form):
    fields = {"artist": "Someone", **form}
    return client.post("/v1/admin/custom", headers=AUTH, data=fields,
                       files={"file": ("x.png", png(32, 32, b"u"), "image/png")})


def test_upload_pin_list_and_delete_item_art(client):
    r = _upload(client, domain="item", key="Leek", style="fan", pin_field="sprite")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["path"] == "items/stick/sprite--fan.png" and body["pinned"] == "sprite"
    assert body["cache_flush"] == ITEMS_NOT_CACHED and client.flushes == []
    got = _sprite(client, "stick")
    assert got["why"] == "pin" and got["sprite"].endswith("/items/stick/sprite--fan.png")

    files = client.get("/v1/admin/custom?domain=item", headers=AUTH).json()["files"]
    (f,) = files
    assert (f["domain"], f["key"], f["kind"], f["style"], f["field"], f["indexed"]) == (
        "item", "stick", "sprite", "fan", "sprite", True)
    assert f["used_by"] == [{"key": "stick", "field": "sprite", "gen": 0}]
    assert client.get("/v1/admin/custom?domain=pokemon", headers=AUTH).json()["files"] == []

    r = client.delete("/v1/admin/custom", headers=AUTH, params={"path": "items/stick/sprite--fan.png"})
    assert r.json()["unpinned"] == [{"key": "stick", "field": "sprite", "gen": 0}]
    assert r.json()["cache_flush"] == ITEMS_NOT_CACHED
    assert _sprite(client, "stick")["why"] != "pin"
    assert "stick" not in _prefs(client)["items"]["keys"]


def test_upload_misc_art(client):
    r = _upload(client, domain="misc", key="ribbon/champion-ribbon", pin_field="sprite")
    assert r.status_code == 200, r.text
    assert r.json()["path"] == "misc/ribbon/champion-ribbon/sprite.png"
    assert r.json()["cache_flush"] == "ok (misc test)"
    pins = _prefs(client)["misc"]["keys"]["ribbon/champion-ribbon"]["pins"]
    assert pins[0]["path"] == "misc/ribbon/champion-ribbon/sprite.png" and pins[0]["note"] == "Custom art by Someone"


@pytest.mark.parametrize("form, status, message", [
    ({"domain": "item", "key": "pikachu"}, 404, "not an item name"),
    ({"domain": "misc", "key": "ribbon/nope"}, 404, "not a misc key"),
    ({"domain": "item", "key": "leftovers", "pin_field": "home"}, 422, "only field is 'sprite'"),
    ({"domain": "item", "key": "leftovers", "gen": "5"}, 422, "gen"),
    ({"domain": "moves", "key": "leftovers"}, 422, "unknown domain"),
])
def test_item_upload_rejects_what_it_cant_use(client, form, status, message):
    r = _upload(client, **form)
    assert r.status_code == status and message in r.json()["detail"]


# ── backend flush ────────────────────────────────────────────────────────────


def test_flush_misc_calls_the_backend(tmp_path):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers["X-Admin-Secret"]))
        return httpx.Response(200, json={"deleted": 3})

    settings = Settings(data_dir=tmp_path, backend_url="http://api:8000", backend_admin_secret="b")
    assert flush_misc(settings, transport=httpx.MockTransport(handler)) == "ok (3 cached rows evicted)"
    assert seen == [("DELETE", "/admin/cache/misc", "b")]
    assert flush_misc(Settings(data_dir=tmp_path)).startswith("skipped")
    down = httpx.MockTransport(lambda r: httpx.Response(404))
    assert flush_misc(settings, transport=down) == "failed: HTTP 404"
