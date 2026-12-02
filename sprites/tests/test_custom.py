"""Custom source tests (#392): hand-picked files from <DATA_DIR>/custom/,
named for the Pokémon, kind and variant they're for, with credits."""

from __future__ import annotations

import pytest

from app.importers.custom_import import (
    CreditError, credits_for, import_custom, parse_name, set_credit, write_upload,
)
from app.importers.sources import load_sources
from app.index.build import build_index
from app.index.db import connect, index_path
from tests.test_index import _publish, _quiet, data, png  # noqa: F401  (data is a fixture)


@pytest.mark.parametrize("name, expected", [
    ("artwork.png", ("artwork", None, "", False, False)),
    ("home-shiny.png", ("home", None, "", True, False)),
    ("battle_front-gen5-shiny.gif", ("battle_front", 5, "", True, False)),
    ("icon-female-shiny.webp", ("icon", None, "", True, True)),
    ("artwork--fanart.png", ("artwork", None, "fanart", False, False)),
])
def test_file_names_say_what_the_file_is(name, expected):
    p = parse_name(name)
    assert (p.kind, p.gen, p.style, p.shiny, p.female) == expected


@pytest.mark.parametrize("name", ["sprite.png", "artwork.jpg", "artwork-gen5.png", "home-gen10.png",
                                  "artwork-shiny-shiny.png", "Artwork.png"])
def test_names_it_cant_read_are_rejected(name):
    # gen only for battle sprites; lower case; png, gif or webp
    assert parse_name(name) is None


def _custom(settings):
    return settings.data_dir / "custom"


def test_import_publishes_the_folder_as_a_revision(data):
    folder = _custom(data)
    (folder / "unown").mkdir(parents=True)
    (folder / "unown" / "artwork.png").write_bytes(png(475, 475, b"a"))
    source = load_sources(data.data_dir)["custom"]
    first = import_custom(data, source, log=_quiet)
    assert first.status == "imported" and first.info.file_count == 1
    assert import_custom(data, source, log=_quiet).status == "up-to-date"
    (folder / "unown" / "artwork.png").write_bytes(png(475, 475, b"b"))  # replaced in place
    second = import_custom(data, source, log=_quiet)
    assert second.status == "imported" and second.info.revision != first.info.revision


def test_an_empty_folder_is_up_to_date(data):
    assert import_custom(data, load_sources(data.data_dir)["custom"], log=_quiet).status == "up-to-date"


def test_index_files_custom_art_under_its_pokemon(data):
    folder = _custom(data)
    for rel in ("unown/artwork.png", "unown-a/artwork-shiny.png", "missingno/artwork.png", "unown/sprite.png"):
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_bytes(png(475, 475, rel.encode()))
    import_custom(data, load_sources(data.data_dir)["custom"], log=_quiet)
    build_index(data, log=_quiet)
    conn = connect(index_path(data.data_dir))
    rows = conn.execute(
        "SELECT a.path, a.kind, a.shiny, k.pokemon_key FROM asset a LEFT JOIN asset_key k ON k.asset_id = a.id"
        " WHERE a.source_id = 'custom' ORDER BY a.path").fetchall()
    assert [tuple(r) for r in rows] == [
        ("missingno/artwork.png", "artwork", 0, None),
        ("unown-a/artwork-shiny.png", "artwork", 1, "unown"),  # an alias is its Pokémon (#390)
        ("unown/artwork.png", "artwork", 0, "unown"),
        ("unown/sprite.png", "artwork", 0, None),
    ]
    reasons = dict(conn.execute(
        "SELECT a.path, u.reason FROM unmatched u JOIN asset a ON a.id = u.asset_id"
        " WHERE a.source_id = 'custom'").fetchall())
    assert "not a PokéAPI Pokémon or form" in reasons["missingno/artwork.png"]
    assert "file name" in reasons["unown/sprite.png"]


def test_upload_and_credits(data):
    path = write_upload(data, key="unown", kind="artwork", shiny=False, female=False, gen=None,
                        content=png(475, 475, b"c"), suffix=".png",
                        credit={"artist": "Someone", "link": "https://example.test/unown-a", "note": ""})
    assert path == "unown/artwork.png"
    assert (_custom(data) / path).is_file()
    assert credits_for(data) == {"unown/artwork.png": {"artist": "Someone", "link": "https://example.test/unown-a"}}
    set_credit(data, path, {"artist": "Someone Else", "note": "used with permission"})
    assert credits_for(data)[path] == {"artist": "Someone Else", "note": "used with permission"}
    with pytest.raises(CreditError, match="artist"):
        set_credit(data, path, {"artist": "  "})
    with pytest.raises(CreditError, match="artist"):
        write_upload(data, key="unown", kind="home", shiny=False, female=False, gen=None,
                     content=png(1, 1), suffix=".png", credit={})


# ── admin API ────────────────────────────────────────────────────────────────

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402

AUTH = {"X-Admin-Secret": "s3cret"}


@pytest.fixture
def api(data):
    settings = data.model_copy(update={"admin_secret": "s3cret", "public_base_url": "https://sprites.example.test"})
    build_index(settings, log=_quiet)  # the PokéAPI names
    app = create_app(settings)
    flushes = []
    app.state.flush_cache = lambda ids: flushes.append(ids) or "ok (test)"
    client = TestClient(app)
    client.flushes = flushes
    return client


def _upload(api, name="unown-a.png", content=None, **form):
    fields = {"key": "unown-a", "kind": "artwork", "artist": "Someone", "link": "https://example.test/u",
              **form}
    return api.post("/v1/admin/custom", headers=AUTH, data=fields,
                    files={"file": (name, content if content is not None else png(475, 475, b"z"), "image/png")})


def _artwork(api, key="unown"):
    return api.get(f"/v1/pokemon/{key}/resolved").json()["sprite_urls"]["official_artwork"]


def test_upload_pins_lists_recredits_and_deletes(api):
    # Acceptance (#392): a custom Unown A artwork, pinned as Unown's official artwork.
    r = _upload(api, pin_field="official_artwork")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["path"] == "unown/artwork.png"  # filed under the Pokémon, not its alias
    assert body["pinned"] == "official_artwork" and api.flushes
    url = _artwork(api)
    assert "/files/custom/" in url and url.endswith("/unown/artwork.png")

    files = api.get("/v1/admin/custom", headers=AUTH).json()["files"]
    assert len(files) == 1
    f = files[0]
    assert (f["path"], f["key"], f["kind"], f["indexed"]) == ("unown/artwork.png", "unown", "artwork", True)
    assert f["credit"] == {"artist": "Someone", "link": "https://example.test/u"}
    assert f["used_by"] == [{"key": "unown", "field": "official_artwork", "gen": 0}]

    r = api.put("/v1/admin/custom/credit", headers=AUTH, params={"path": "unown/artwork.png"},
                json={"artist": "Someone Else", "note": "with permission"})
    assert r.status_code == 200
    assert api.get("/v1/admin/custom", headers=AUTH).json()["files"][0]["credit"] == {
        "artist": "Someone Else", "note": "with permission"}

    r = api.delete("/v1/admin/custom", headers=AUTH, params={"path": "unown/artwork.png"})
    assert r.status_code == 200 and r.json()["unpinned"] == [{"key": "unown", "field": "official_artwork", "gen": 0}]
    assert api.get("/v1/admin/custom", headers=AUTH).json()["files"] == []
    assert "/files/custom/" not in (_artwork(api) or "")


@pytest.mark.parametrize("form, name, content, status, message", [
    ({"artist": " "}, "a.png", None, 422, "artist"),
    ({"kind": "sprite"}, "a.png", None, 422, "kind"),
    ({}, "a.jpg", None, 422, "png"),
    ({}, "a.png", b"not an image", 422, "image"),
    ({"key": "missingno"}, "a.png", None, 404, "missingno"),
    ({"gen": "5"}, "a.png", None, 422, "gen"),
])
def test_upload_rejects_what_it_cant_use(api, form, name, content, status, message):
    r = _upload(api, name=name, content=content, **form)
    assert r.status_code == status and message in r.json()["detail"]
    assert api.get("/v1/admin/custom", headers=AUTH).json()["files"] == []


# ── admin UI ─────────────────────────────────────────────────────────────────

import httpx  # noqa: E402

from tests.test_ui import PASSWORD, backend  # noqa: E402

UI = {"X-Admin-UI": "1"}


@pytest.fixture
def ui(data):
    settings = data.model_copy(update={"admin_secret": "s3cret", "public_base_url": "https://sprites.example.test",
                                       "backend_url": "http://api:8000", "admin_emails": "ash@example.test",
                                       "session_secret": "test-session-key"})
    build_index(settings, log=_quiet)
    app = create_app(settings)
    app.state.auth_transport = httpx.MockTransport(backend)
    app.state.flush_cache = lambda ids: "ok (test)"
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)
    assert client.post("/admin/login", data={"email": "ash@example.test", "password": PASSWORD}).status_code == 303
    return client


def test_custom_art_tab_lists_files_with_credit_and_use(ui):
    r = ui.post("/v1/admin/custom", headers=UI, files={"file": ("u.png", png(475, 475, b"q"), "image/png")},
                data={"key": "unown", "kind": "artwork", "artist": "Someone", "link": "https://example.test/u",
                      "pin_field": "official_artwork"})
    assert r.status_code == 200, r.text
    html = ui.get("/admin/preferences/custom").text
    tabs = html[html.index('<nav class="tabs pref-tabs"'):]
    assert 'href="/admin/preferences/custom" aria-current="page"' in tabs[:tabs.index("</nav>")]
    card = html[html.index('data-path="unown/artwork.png"'):]
    assert "files/custom/" in card and "Someone" in card and 'href="https://example.test/u"' in card
    assert 'href="/admin/pokemon/unown#f-official_artwork"' in card  # where it's pinned
    assert 'class="danger small delete-custom"' in card and 'class="credit-form"' in card
    assert 'id="custom-upload-form"' in html and "credits.yaml" in html  # upload here, or drop files


def test_pokemon_page_offers_upload_your_own_on_each_field(ui):
    ui.post("/v1/admin/custom", headers=UI, files={"file": ("u.png", png(475, 475, b"q"), "image/png")},
            data={"key": "unown", "kind": "artwork", "artist": "Someone"})
    html = ui.get("/admin/pokemon/unown").text
    assert 'id="upload-dialog"' in html
    row = html[html.index('id="f-official_artwork_shiny"'):]
    row = row[:row.find('<div class="row"')]
    assert ('class="small upload-custom" data-field="official_artwork_shiny" data-kind="artwork"'
            ' data-shiny="1" data-female="0"') in row
    # The custom file is offered with its credit.
    row = html[html.index('id="f-official_artwork"'):]
    row = row[:row.find('<div class="row"')]
    assert "custom/" in row and "by Someone" in row
