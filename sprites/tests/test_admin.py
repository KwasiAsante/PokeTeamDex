"""Admin API tests (#357): auth, preference edits, YAML export/import,
background imports, the unmatched list and the backend cache flush."""

from __future__ import annotations

import dataclasses
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from app.admin import backend as backend_cache
from app.admin import jobs as jobs_mod
from app.config import Settings
from app.importers.run import RunResult
from app.index.db import connect, index_path
from app.lookup import prefs as prefs_mod
from app.main import create_app
from tests.test_lookup import P, RULES_YAML, build_index

SECRET = "s3cret"
AUTH = {"X-Admin-Secret": SECRET}


@pytest.fixture
def settings(tmp_path) -> Settings:
    build_index(tmp_path)
    return Settings(data_dir=tmp_path, public_base_url="https://sprites.example.test", admin_secret=SECRET)


@pytest.fixture
def flushes() -> list:
    return []


@pytest.fixture
def client(settings, flushes) -> TestClient:
    conn = connect(index_path(settings.data_dir))
    prefs_mod.save(conn, prefs_mod.from_yaml(RULES_YAML))
    conn.close()
    app = create_app(settings)
    app.state.flush_cache = lambda ids: flushes.append(ids) or "ok (test)"
    return TestClient(app)


def _home(client, key):
    return client.get(f"/v1/pokemon/{key}/resolved").json()["sprite_urls"]["home"]


# ── auth ─────────────────────────────────────────────────────────────────────


def test_admin_needs_the_secret(client):
    assert client.get("/v1/admin/preferences").status_code == 401
    assert client.get("/v1/admin/preferences", headers={"X-Admin-Secret": "wrong"}).status_code == 401
    assert client.get("/v1/admin/preferences", headers=AUTH).status_code == 200


def test_admin_is_disabled_without_a_secret(tmp_path):
    build_index(tmp_path)
    c = TestClient(create_app(Settings(data_dir=tmp_path)))
    r = c.get("/v1/admin/preferences", headers={"X-Admin-Secret": ""})
    assert r.status_code == 403 and "ADMIN_SECRET" in r.json()["detail"]


def test_lookup_stays_public(client):
    assert client.get("/v1/pokemon/giratina-origin/resolved").status_code == 200


# ── preferences ──────────────────────────────────────────────────────────────


def test_get_and_export_preferences(client):
    doc = client.get("/v1/admin/preferences", headers=AUTH).json()
    assert doc["rules"]["home"]["any"] == [{"source": "pokeapi"}, {"source": "showdown"}]
    r = client.get("/v1/admin/preferences/export", headers=AUTH)
    assert r.headers["content-type"].startswith("application/yaml")
    exported = prefs_mod.from_yaml(r.text)
    # The items and misc sections were empty, so the first request seeded
    # them (#417, #423).
    seed = prefs_mod.from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8"))
    assert (exported.items, exported.misc) == (seed.items, seed.misc)
    assert dataclasses.replace(exported, items=None, misc=None) == prefs_mod.from_yaml(RULES_YAML)


def test_import_yaml_replaces_everything_and_flushes_all(client, flushes):
    r = client.put("/v1/admin/preferences/export", headers=AUTH,
                   content="rules: {home: {any: [{source: showdown}]}}")
    assert r.status_code == 200 and r.json()["cache_flush"] == "ok (test)"
    assert flushes == [None]
    assert _home(client, "giratina-origin") is None  # Showdown has no Giratina-Origin HOME here
    assert client.get("/v1/admin/preferences", headers=AUTH).json()["rules"] == {
        "home": {"any": [{"source": "showdown"}]}}


def test_invalid_yaml_is_rejected_and_changes_nothing(client, flushes):
    before = client.get("/v1/admin/preferences", headers=AUTH).json()
    r = client.put("/v1/admin/preferences/export", headers=AUTH, content="rules: {sprite: {}}")
    assert r.status_code == 422 and "unknown target" in r.json()["detail"]
    assert client.get("/v1/admin/preferences", headers=AUTH).json() == before
    assert flushes == []


def test_changes_to_an_alias_land_on_its_pokemon(client, flushes):
    # #390: a pin or rule sent for unown-a is Unown's, the key the backend asks for.
    r = client.put("/v1/admin/pokemon/unown-a/pins/home", headers=AUTH,
                   json={"source": "pokeapi", "path": P + "other/home/201-a.png"})
    assert r.status_code == 200
    r = client.put("/v1/admin/pokemon/shellos-west/rules/home/any", headers=AUTH, json=[{"source": "showdown"}])
    assert r.status_code == 200
    pokemon = client.get("/v1/admin/preferences", headers=AUTH).json()["pokemon"]
    assert "unown-a" not in pokemon and "shellos-west" not in pokemon
    assert pokemon["unown"]["pins"][0]["path"] == P + "other/home/201-a.png"
    assert "home" in pokemon["shellos"]["rules"]
    assert _home(client, "unown").endswith("other/home/201-a.png")
    assert client.delete("/v1/admin/pokemon/unown-a/pins/home", headers=AUTH).status_code == 200
    assert "unown" not in client.get("/v1/admin/preferences", headers=AUTH).json().get("pokemon", {})


def test_admin_keys_are_not_case_sensitive(client, flushes):
    # #405: a pin or rule sent for "Unown" is unown's, and so are the deletes.
    r = client.put("/v1/admin/pokemon/Unown/pins/home", headers=AUTH,
                   json={"source": "pokeapi", "path": P + "other/home/201-a.png"})
    assert r.status_code == 200
    assert client.put("/v1/admin/pokemon/UNOWN/rules/home/any", headers=AUTH,
                      json=[{"source": "showdown"}]).status_code == 200
    pokemon = client.get("/v1/admin/preferences", headers=AUTH).json()["pokemon"]
    assert "Unown" not in pokemon and "UNOWN" not in pokemon
    assert pokemon["unown"]["pins"] and "home" in pokemon["unown"]["rules"]
    assert client.delete("/v1/admin/pokemon/Unown/pins/home", headers=AUTH).status_code == 200
    assert client.delete("/v1/admin/pokemon/Unown/rules/home/any", headers=AUTH).status_code == 200
    assert "unown" not in client.get("/v1/admin/preferences", headers=AUTH).json().get("pokemon", {})


def test_yaml_import_warns_about_names_and_files_it_cant_use(client):
    # #391: the admin UI's YAML editor saves through this; a typo'd key or a
    # pin to a file that isn't indexed is saved, but flagged.
    text = f"""
version: 1
pokemon:
  missingno:
    pins:
    - {{field: home, source: pokeapi, path: {P}other/home/0.png}}
  unown:
    pins:
    - {{field: home, source: pokeapi, path: {P}other/home/nope.png}}
    - {{field: home_shiny, source: pokeapi, path: {P}other/home/shiny/201-a.png}}
"""
    r = client.put("/v1/admin/preferences/export", headers={**AUTH, "Content-Type": "application/yaml"},
                   content=text)
    assert r.status_code == 200
    warnings = r.json()["warnings"]
    assert any("missingno" in w and "not a PokéAPI" in w for w in warnings)
    assert any("unown" in w and "other/home/nope.png" in w and "not in the index" in w for w in warnings)
    assert not any("shiny/201-a.png" in w for w in warnings)
    assert "missingno" in client.get("/v1/admin/preferences", headers=AUTH).json()["pokemon"]  # saved anyway
    bad = client.put("/v1/admin/preferences/export", headers=AUTH, content="rules: [")
    assert bad.status_code == 422 and "invalid YAML" in bad.json()["detail"]


# ── preview (#391) ───────────────────────────────────────────────────────────


def _preview(client, body):
    r = client.post("/v1/admin/preferences/preview", headers=AUTH, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _items(result, field):
    return {i["key"]: i for g in result["fields"] if g["field"] == field for i in g["items"]}


def test_preview_lists_every_image_a_rule_change_affects(client, flushes):
    # HOME from Showdown only: the Pokémon with only PokéAPI HOME files lose
    # theirs everywhere; Shellos-East keeps its own rule, Xerneas its pin.
    result = _preview(client, {"rule": {"target": "home", "scope": "any", "cands": [{"source": "showdown"}]}})
    home = _items(result, "home")
    assert {"giratina-origin", "unown", "xerneas-neutral"} <= set(home)
    assert "shellos-east" not in home and "xerneas" not in home
    item = home["giratina-origin"]
    assert item["before"].endswith("pokeapi/aaaaaaaaaaaa/sprites/pokemon/other/home/10007.png")
    assert item["after"] is None and item["gens"] == "everywhere"
    assert result["keys"] == len(set(home) | {i["key"] for g in result["fields"] for i in g["items"]})
    # Nothing is saved, nothing flushed.
    assert _home(client, "giratina-origin").endswith("other/home/10007.png") and flushes == []


def test_preview_reports_the_gens_a_change_applies_to(client):
    # Gen 5 battle sprites from Showdown first: only gen 5 changes.
    result = _preview(client, {"rule": {"target": "battle_front", "scope": "5",
                                        "cands": [{"source": "showdown", "gen": 5, "style": ""}]}})
    item = _items(result, "game_front")["giratina-origin"]
    assert item["gens"] == "gen 5" and item["after"].endswith("showdown/2026-12-01/gen5/giratina-origin.png")


def test_preview_of_a_pokemons_own_rule_and_of_yaml(client):
    own = _preview(client, {"rule": {"key": "giratina-origin", "target": "home", "scope": "any",
                                     "cands": [{"source": "showdown"}]}})
    assert {i["key"] for g in own["fields"] for i in g["items"]} == {"giratina-origin"}
    # Deleting Shellos-East's own HOME rule: the global list finds the same file.
    assert _preview(client, {"rule": {"key": "shellos-east", "target": "home", "scope": "any",
                                      "cands": None}})["total"] == 0
    current = client.get("/v1/admin/preferences/export", headers=AUTH).text
    assert _preview(client, {"yaml": current})["total"] == 0
    assert _preview(client, {"reset": True})["fields"] is not None
    bad = client.post("/v1/admin/preferences/preview", headers=AUTH, json={"yaml": "rules: ["})
    assert bad.status_code == 422 and "invalid YAML" in bad.json()["detail"]
    assert client.post("/v1/admin/preferences/preview", headers=AUTH, json={}).status_code == 422


def test_reset_loads_the_repo_seed(client, flushes):
    assert client.post("/v1/admin/preferences/reset", headers=AUTH).status_code == 200
    assert prefs_mod.from_doc(client.get("/v1/admin/preferences", headers=AUTH).json()) == \
        prefs_mod.from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8"))
    assert flushes == [None]


def test_global_rule_put_and_delete(client, flushes):
    r = client.put("/v1/admin/preferences/rules/home/any", headers=AUTH, json=[{"source": "showdown"}])
    assert r.status_code == 200
    assert _home(client, "shellos-east").endswith("showdown/2026-12-01/home/shellos-east.png")
    assert client.delete("/v1/admin/preferences/rules/home/any", headers=AUTH).status_code == 200
    assert client.delete("/v1/admin/preferences/rules/home/any", headers=AUTH).status_code == 404
    assert flushes == [None, None]


@pytest.mark.parametrize("path, body, status", [
    ("/v1/admin/preferences/rules/sprite/any", [], 404),
    ("/v1/admin/preferences/rules/home/10", [], 404),
    ("/v1/admin/preferences/rules/home/any", [{"source": "a", "use": "home"}], 422),
    ("/v1/admin/preferences/rules/home/any", {"source": "a"}, 422),
    ("/v1/admin/pokemon/missingno/rules/home/any", [], 404),
])
def test_rule_validation(client, path, body, status):
    assert client.put(path, headers=AUTH, json=body).status_code == status


def test_pokemon_rule_flushes_its_pokemon(client, flushes, settings):
    conn = connect(index_path(settings.data_dir))
    conn.execute("UPDATE pokemon_key SET pokemon_id = 422 WHERE key IN ('shellos', 'shellos-east')")
    conn.close()
    r = client.put("/v1/admin/pokemon/shellos-east/rules/home/any", headers=AUTH, json=[{"source": "pokeapi"}])
    assert r.status_code == 200
    assert flushes == [[422]]
    assert _home(client, "shellos-east") is None
    assert client.delete("/v1/admin/pokemon/shellos-east/rules/home/any", headers=AUTH).status_code == 200
    assert _home(client, "shellos-east").endswith("home/shellos-east.png")


def test_pins(client, flushes):
    pin = {"source": "pokeapi", "path": P + "other/home/716-neutral.png", "note": "test"}
    assert client.put("/v1/admin/pokemon/xerneas/pins/home", headers=AUTH,
                      json={"source": "pokeapi", "path": "nope.png"}).status_code == 422
    assert client.put("/v1/admin/pokemon/xerneas/pins/sprite", headers=AUTH, json=pin).status_code == 404
    assert client.put("/v1/admin/pokemon/xerneas/pins/home", headers=AUTH, json=pin).status_code == 200
    assert _home(client, "xerneas").endswith("716-neutral.png")  # replaced RULES_YAML's pin
    pins = client.get("/v1/admin/preferences", headers=AUTH).json()["pokemon"]["xerneas"]["pins"]
    assert pins == [{"field": "home", **pin}]
    # a gen-only pin sits beside the every-gen one
    gen5 = {"source": "pokeapi", "path": P + "other/home/716-active.png"}
    assert client.put("/v1/admin/pokemon/xerneas/pins/home?gen=5", headers=AUTH, json=gen5).status_code == 200
    assert client.get("/v1/pokemon/xerneas/resolved?gen=5").json()["sprite_urls"]["home"].endswith(
        "716-active.png")
    assert client.delete("/v1/admin/pokemon/xerneas/pins/home?gen=5", headers=AUTH).status_code == 200
    assert client.delete("/v1/admin/pokemon/xerneas/pins/home", headers=AUTH).status_code == 200
    assert client.delete("/v1/admin/pokemon/xerneas/pins/home", headers=AUTH).status_code == 404
    assert _home(client, "xerneas").endswith("/716.png")
    assert len(flushes) == 4


def test_unmatched(client, settings):
    conn = connect(index_path(settings.data_dir))
    conn.execute("INSERT INTO asset VALUES (950, 'showdown', 'dex/syclant.png', 'battle_front', NULL, NULL,"
                 " 'dex', 0, 0, 0, 1, 1, 'x', 1)")
    conn.execute("INSERT INTO unmatched VALUES (950, 'CAP Pokémon', NULL, 1)")
    conn.execute("INSERT INTO asset VALUES (951, 'koenig', 'Mystery.png', 'icon', NULL, NULL,"
                 " 'default', 0, 0, 0, 1, 1, 'y', 1)")
    conn.execute("INSERT INTO unmatched VALUES (951, 'no PokéAPI name', 'mew', 0)")
    conn.close()
    r = client.get("/v1/admin/unmatched", headers=AUTH).json()
    assert r == {"count": 1, "files": [
        {"source": "koenig", "path": "Mystery.png", "domain": "pokemon", "reason": "no PokéAPI name",
         "guess": "mew"}]}
    assert client.get("/v1/admin/unmatched?known=true", headers=AUTH).json()["count"] == 1


# ── imports ──────────────────────────────────────────────────────────────────


def test_import_runs_in_the_background(client, flushes, monkeypatch):
    release = threading.Event()
    calls = []

    def fake_run(settings, names, *, force, log, **kw):
        calls.append((names, force))
        log("pokeapi: fetching")
        release.wait(5)
        return RunResult(imported=["pokeapi"], index="rebuilt")

    monkeypatch.setattr(jobs_mod, "run_imports", fake_run)
    assert client.get("/v1/admin/import", headers=AUTH).status_code == 404
    r = client.post("/v1/admin/import/pokeapi?force=true", headers=AUTH)
    assert r.status_code == 202 and r.json()["status"] == "running"
    assert client.post("/v1/admin/import/all", headers=AUTH).status_code == 409
    release.set()
    job = client.app.state.import_jobs.wait()
    assert job.status == "done" and calls == [(["pokeapi"], True)]
    body = client.get("/v1/admin/import", headers=AUTH).json()
    assert body["result"] == {"imported": ["pokeapi"], "up_to_date": [], "failed": {}, "index": "rebuilt"}
    assert body["log"] == ["pokeapi: fetching"] and body["cache_flush"] == "ok (test)"
    assert flushes == [None]


def test_import_failures_are_reported(client, flushes, monkeypatch):
    monkeypatch.setattr(jobs_mod, "run_imports",
                        lambda *a, **k: RunResult(up_to_date=["bamq"], failed={"koenig": "boom"}))
    client.post("/v1/admin/import/all", headers=AUTH)
    job = client.app.state.import_jobs.wait()
    assert job.status == "failed" and job.result.failed == {"koenig": "boom"}
    assert flushes == []  # nothing changed, nothing to flush

    def crash(*a, **k):
        raise ValueError("importer bug")

    monkeypatch.setattr(jobs_mod, "run_imports", crash)
    client.post("/v1/admin/import/bamq", headers=AUTH)
    job = client.app.state.import_jobs.wait()
    assert job.status == "failed" and job.error == "ValueError: importer bug"


def test_import_unknown_source(client):
    r = client.post("/v1/admin/import/nope", headers=AUTH)
    assert r.status_code == 404 and "unknown source" in r.json()["detail"]


# ── backend cache flush ──────────────────────────────────────────────────────


def _backend(settings: Settings, handler) -> tuple[Settings, httpx.MockTransport]:
    return (settings.model_copy(update={"backend_url": "http://api:8000", "backend_admin_secret": "b"}),
            httpx.MockTransport(handler))


def test_flush_requests(settings):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers["x-admin-secret"]))
        return httpx.Response(200, json={"status": "ok", "deleted": 3})

    s, transport = _backend(settings, handler)
    assert backend_cache.flush(s, [422, 10007], transport=transport) == "ok (3 cached rows evicted)"
    assert backend_cache.flush(s, None, transport=transport).startswith("ok")
    assert seen == [
        ("DELETE", "http://api:8000/admin/cache/pokemon?ids=422&ids=10007", "b"),
        ("DELETE", "http://api:8000/admin/cache/pokemon?all=true", "b"),
    ]
    assert backend_cache.flush(s, [], transport=transport) == "skipped: nothing to evict"


def test_flush_problems_are_reported_not_raised(settings):
    assert backend_cache.flush(settings, None).startswith("skipped: BACKEND_URL")
    s, transport = _backend(settings, lambda r: httpx.Response(401, json={}))
    assert backend_cache.flush(s, None, transport=transport) == "failed: HTTP 401"

    def down(request):
        raise httpx.ConnectError("refused", request=request)

    s, transport = _backend(settings, down)
    assert backend_cache.flush(s, None, transport=transport).startswith("failed: ConnectError")


def test_pokemon_ids_cover_the_key_and_its_species(settings):
    conn = connect(index_path(settings.data_dir))
    conn.execute("UPDATE pokemon_key SET pokemon_id = 487 WHERE key = 'giratina-altered'")
    conn.execute("UPDATE pokemon_key SET pokemon_id = 10007 WHERE key = 'giratina-origin'")
    assert backend_cache.pokemon_ids(conn, "giratina-origin") == [487, 10007]
    assert backend_cache.pokemon_ids(conn, "giratina-altered") == [487]
    assert backend_cache.pokemon_ids(conn, "missingno") == []
