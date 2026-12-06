"""Item icons from the sprite service (#420): SpriteServiceClient.resolve_items,
the catalog's overlay on GET /items and GET /items/{id_or_name}, and the
down state it shares with the Pokémon overlay. No network: the sprite
service is an httpx.MockTransport."""

import json
import logging

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import catalog as catalog_router
from app.schemas.catalog import ItemEntry, ItemMachine
from app.services.catalog_service import CatalogService
from app.services.sprite_service import MAX_BATCH, RETRY_AFTER, SpriteServiceClient

SELF = "https://sprites.example.test/files"
POKEAPI = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items"


class FakeService:
    """POST /v1/items/resolve and /v1/resolve. `icons` items have a file,
    `no_file` items are known without one; anything else is unknown."""

    def __init__(self):
        self.icons = {"leftovers": f"{SELF}/pokesprite/r/items/hold-item/leftovers.png",
                      "leek": f"{SELF}/custom/r/items/stick/sprite.png"}
        self.no_file = {"pink-bow"}
        self.calls: list[tuple[str, dict]] = []
        self.status = 200

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append((request.url.path, body))
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": "no sprite index yet"})
        if request.url.path == "/v1/items/resolve":
            return httpx.Response(200, json={"results": {
                k: {"sprite": self.icons[k]} if k in self.icons else {"sprite": None} if k in self.no_file else None
                for k in body["keys"]}})
        return httpx.Response(200, json={"gen": body["gen"], "results": {k: None for k in body["keys"]}})


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def fake() -> FakeService:
    return FakeService()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(fake, clock) -> SpriteServiceClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    return SpriteServiceClient("http://sprites:8010", client=http, clock=clock)


def _item(name: str, sprite: str | None = None) -> ItemEntry:
    return ItemEntry(name=name, display_name=name.replace("-", " ").title(), gen=2,
                     sprite=sprite if sprite is not None else f"{POKEAPI}/{name}.png")


@pytest.fixture
def catalog(client) -> CatalogService:
    svc = CatalogService()
    svc._sprites = client
    for e in (_item("leftovers"), _item("pink-bow"), _item("made-up-item"), _item("leek", sprite="")):
        svc._items[e.name] = e
    svc._loaded = True
    return svc


# ── client ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_resolve_items(client, fake):
    got = await client.resolve_items(["leftovers", "pink-bow", "made-up-item", "leftovers", ""])
    assert fake.calls == [("/v1/items/resolve", {"keys": ["leftovers", "pink-bow", "made-up-item"]})]
    # A known item without a file is None; an unknown name is left out.
    assert got == {"leftovers": f"{SELF}/pokesprite/r/items/hold-item/leftovers.png", "pink-bow": None}


@pytest.mark.asyncio
async def test_resolve_items_batches(client, fake):
    await client.resolve_items([f"item-{i}" for i in range(MAX_BATCH + 1)])
    assert [len(body["keys"]) for _, body in fake.calls] == [MAX_BATCH, 1]


@pytest.mark.asyncio
async def test_disabled_client_asks_nothing(fake):
    off = SpriteServiceClient("", client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)))
    assert await off.resolve_items(["leftovers"]) is None and fake.calls == []


@pytest.mark.asyncio
async def test_an_unreadable_reply_counts_as_down(fake, clock):
    bad = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"results": {"leftovers": "not an object"}})))
    c = SpriteServiceClient("http://sprites:8010", client=bad, clock=clock)
    assert await c.resolve_items(["leftovers"]) is None
    assert clock() < c._down_until


@pytest.mark.asyncio
async def test_pokemon_and_items_share_the_down_state(client, fake, clock):
    """One outage, seen by the Pokémon route, skips the item route too."""
    fake.status = 503
    assert await client.resolve(["charizard"], 9) is None
    fake.status, fake.calls = 200, []
    assert await client.resolve_items(["leftovers"]) is None
    assert fake.calls == []
    clock.now += RETRY_AFTER + 1
    assert (await client.resolve_items(["leftovers"]))["leftovers"].startswith(SELF)


def test_the_resolver_and_the_catalog_use_one_client():
    from app.services.catalog_service import catalog_service
    from app.services.pokemon_resolver import pokemon_resolver_service
    assert catalog_service._sprites is pokemon_resolver_service._sprites


# ── catalog overlay ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_overlay_uses_the_service_and_keeps_the_catalog(catalog):
    entries = list(catalog._items.values())
    got = {e.name: e.sprite for e in await catalog.with_item_sprites(entries)}
    assert got["leftovers"] == f"{SELF}/pokesprite/r/items/hold-item/leftovers.png"
    assert got["pink-bow"] == f"{POKEAPI}/pink-bow.png"  # the service has no file: PokéAPI's
    assert got["made-up-item"] == f"{POKEAPI}/made-up-item.png"  # unknown to the service
    assert got["leek"] == f"{SELF}/custom/r/items/stick/sprite.png"  # had none, now has one
    # The catalog (the cached copy) keeps PokéAPI's URL as the fallback.
    assert catalog._items["leftovers"].sprite == f"{POKEAPI}/leftovers.png"


@pytest.mark.asyncio
async def test_overlay_while_the_service_is_down(catalog, fake):
    fake.status = 503
    entries = list(catalog._items.values())
    assert await catalog.with_item_sprites(entries) == entries


@pytest.mark.asyncio
async def test_unknown_item_names_are_logged_once(catalog, caplog):
    caplog.set_level(logging.WARNING, logger="app.services.catalog_service")
    entries = list(catalog._items.values())
    await catalog.with_item_sprites(entries)
    await catalog.with_item_sprites(entries)
    lines = [r.getMessage() for r in caplog.records if "doesn't know" in r.getMessage()]
    assert lines == ["sprite service doesn't know 1 item name(s): made-up-item"]


# ── machines (#524) ─────────────────────────────────────────────────────────


def _tm02() -> ItemEntry:
    return ItemEntry(name="tm02", display_name="TM02", gen=1, sprite=f"{POKEAPI}/tm-normal.png",
                     machine_kind="tm", machines=[
                         ItemMachine(version_group="red-blue", gen=1, label="TM02", move="razor-wind", type="normal"),
                         ItemMachine(version_group="scarlet-violet", gen=9, label="TM02", move="charm", type="fairy"),
                         ItemMachine(version_group="legends-za", gen=9, label="TM02", move="dragon-claw",
                                     type="dragon")])


@pytest.fixture
def discs(fake) -> FakeService:
    disc = f"{SELF}/pokesprite/r/items/tm"
    fake.icons |= {"tm02": f"{disc}/dragon.png", "tm02@legends-za": f"{disc}/dragon.png",
                   "tm02@scarlet-violet": f"{disc}/fairy.png"}
    fake.no_file |= {"tm02@red-blue"}
    return fake


@pytest.mark.asyncio
async def test_machine_games_get_their_disc_in_the_same_call(catalog, discs):
    [got] = await catalog.with_item_sprites([_tm02()])
    disc = f"{SELF}/pokesprite/r/items/tm"
    assert got.sprite == f"{disc}/dragon.png"  # the default (newest) game's disc
    assert [(m.version_group, m.sprite) for m in got.machines] == [
        ("red-blue", None),  # known, no file
        ("scarlet-violet", f"{disc}/fairy.png"),
        ("legends-za", f"{disc}/dragon.png")]
    assert discs.calls == [("/v1/items/resolve", {"keys": [
        "tm02", "tm02@red-blue", "tm02@scarlet-violet", "tm02@legends-za"]})]


@pytest.mark.asyncio
async def test_machine_sprites_while_the_service_is_down(catalog, discs):
    discs.status = 503
    entry = _tm02()
    [got] = await catalog.with_item_sprites([entry])
    assert got == entry and all(m.sprite is None for m in got.machines)
    assert got.sprite == f"{POKEAPI}/tm-normal.png"


@pytest.mark.asyncio
async def test_an_index_without_game_keys_is_logged_once(catalog, fake, caplog):
    # tm02 itself is known (an index from before #523), its games are not.
    fake.icons["tm02"] = f"{SELF}/pokeapi/r/sprites/items/tm-normal.png"
    caplog.set_level(logging.WARNING, logger="app.services.catalog_service")
    for _ in range(2):
        [got] = await catalog.with_item_sprites([_tm02()])
        assert all(m.sprite is None for m in got.machines)
    lines = [r.getMessage() for r in caplog.records if "per-game" in r.getMessage()]
    assert lines == ["sprite service has no per-game keys for 1 machine item(s): tm02"]
    assert not [r for r in caplog.records if "doesn't know" in r.getMessage()]


@pytest.mark.asyncio
async def test_other_items_have_no_machines_to_fill(catalog, discs):
    [got] = await catalog.with_item_sprites([catalog._items["leftovers"]])
    assert got.machines == [] and discs.calls[-1][1] == {"keys": ["leftovers"]}


# ── routes ──────────────────────────────────────────────────────────────────


@pytest.fixture
def api(catalog, monkeypatch) -> TestClient:
    monkeypatch.setattr(catalog_router, "catalog_service", catalog)
    app = FastAPI()
    app.include_router(catalog_router.router)
    return TestClient(app)


def _path(api: TestClient, route: str) -> str:
    """The router's prefix, whatever it is."""
    return next(r.path for r in catalog_router.router.routes if r.path.endswith(route))


def test_list_items_overlays_the_page(api, fake):
    r = api.get(_path(api, "/items"), params={"page_size": 2})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert [i["name"] for i in items] == ["leek", "leftovers"]
    assert items[1]["sprite"] == f"{SELF}/pokesprite/r/items/hold-item/leftovers.png"
    # One call for the page, only its keys.
    assert fake.calls == [("/v1/items/resolve", {"keys": ["leek", "leftovers"]})]


def test_get_item_overlays_it(api, fake):
    path = _path(api, "/items/{id_or_name}").replace("{id_or_name}", "leftovers")
    assert api.get(path).json()["sprite"] == f"{SELF}/pokesprite/r/items/hold-item/leftovers.png"
    fake.status = 503
    path = path.replace("leftovers", "pink-bow")
    assert api.get(path).json()["sprite"] == f"{POKEAPI}/pink-bow.png"
