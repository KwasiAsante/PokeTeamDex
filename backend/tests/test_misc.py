"""/misc (#424): SpriteServiceClient.misc_categories / misc, MiscService (5-minute
memory copy, stored last good answer, 503 when nothing is known) and the
routes, including DELETE /admin/cache/misc. No network or database: the
sprite service is an httpx.MockTransport and the store a dict."""

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.routers import admin as admin_router
from app.routers import misc as misc_router
from app.services import misc_service as misc_mod
from app.services.misc_service import MISC_TTL, MiscNotFound, MiscService, MiscUnavailable
from app.services.sprite_service import RETRY_AFTER, SpriteNotFound, SpriteServiceClient

FILES = "https://sprites.example.test/files/pokesprite/c5aaa610ff2a/misc"


def _entry(category: str, name: str, display: str) -> dict:
    return {"key": f"{category}/{name}", "category": category, "name": display,
            "names": {"eng": display, "jpn": None, "jpn_ro": None}, "description": None,
            "origin_gen": 3, "extra": {}, "sprite": f"{FILES}/{category}/gen8/{name}.png",
            "variants": {"gen-8": f"{FILES}/{category}/gen8/{name}.png"}, "why": None}


class FakeService:
    """GET /v1/misc and /v1/misc/{category}."""

    def __init__(self):
        self.categories = {
            "ribbon": [_entry("ribbon", "champion-ribbon", "Champion Ribbon"),
                       _entry("ribbon", "effort-ribbon", "Effort Ribbon")],
            "type": [_entry("type", "fire", "Fire")],
        }
        self.calls: list[str] = []
        self.status = 200

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(path)
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": "no sprite index yet"})
        if path == "/v1/misc":
            return httpx.Response(200, json={"categories": [
                {"category": c, "count": len(e)} for c, e in self.categories.items()]})
        category = path.removeprefix("/v1/misc/")
        if category not in self.categories:
            return httpx.Response(404, json={"detail": "not a misc category"})
        entries = self.categories[category]
        return httpx.Response(200, json={"category": category, "count": len(entries), "entries": entries})


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class DictStore:
    def __init__(self):
        self.rows: dict[str, dict] = {}

    async def load(self, name):
        return self.rows.get(name)

    async def save(self, name, data):
        self.rows[name] = data


@pytest.fixture
def fake() -> FakeService:
    return FakeService()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(fake, clock) -> SpriteServiceClient:
    return SpriteServiceClient("http://sprites:8010", clock=clock,
                               client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)))


@pytest.fixture
def store() -> DictStore:
    return DictStore()


@pytest.fixture
def service(client, store, clock) -> MiscService:
    return MiscService(client, store, clock)


# ── client ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_client_reads_misc(client, fake):
    cats = await client.misc_categories()
    assert [(c.category, c.count) for c in cats.categories] == [("ribbon", 2), ("type", 1)]
    ribbons = await client.misc("ribbon")
    assert ribbons.entries[0].sprite == f"{FILES}/ribbon/gen8/champion-ribbon.png"
    assert fake.calls == ["/v1/misc", "/v1/misc/ribbon"]


@pytest.mark.asyncio
async def test_an_unknown_category_is_not_an_outage(client, clock):
    with pytest.raises(SpriteNotFound):
        await client.misc("nope")
    assert clock() >= client._down_until
    assert await client.misc("type") is not None


@pytest.mark.asyncio
async def test_misc_shares_the_down_state(client, fake):
    """One outage, seen by the item route, skips misc too."""
    fake.status = 503
    assert await client.resolve_items(["leftovers"]) is None
    fake.status, fake.calls = 200, []
    assert await client.misc("ribbon") is None and fake.calls == []


@pytest.mark.asyncio
async def test_an_unreadable_misc_reply_counts_as_down(clock):
    bad = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"category": "ribbon", "entries": "not a list"})))
    c = SpriteServiceClient("http://sprites:8010", client=bad, clock=clock)
    assert await c.misc("ribbon") is None and clock() < c._down_until


# ── service ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_up_kept_for_five_minutes_and_stored(service, fake, store, clock):
    first = await service.category("Ribbon")
    assert first.count == 2 and await service.category("ribbon") is first
    assert fake.calls == ["/v1/misc/ribbon"]
    assert store.rows["ribbon"]["entries"][0]["key"] == "ribbon/champion-ribbon"
    assert "why" not in store.rows["ribbon"]["entries"][0]  # the admin-only field isn't kept
    clock.now += MISC_TTL + 1
    fake.categories["ribbon"].pop()
    assert (await service.category("ribbon")).count == 1  # asked again
    assert fake.calls == ["/v1/misc/ribbon"] * 2


@pytest.mark.asyncio
async def test_down_serves_the_last_answer(service, fake, clock):
    await service.categories()
    fake.status = 503
    clock.now += MISC_TTL + 1
    assert [c.category for c in (await service.categories()).categories] == ["ribbon", "type"]


@pytest.mark.asyncio
async def test_down_after_restart_with_a_stored_copy(service, fake, store, client, clock):
    await service.category("ribbon")
    fake.status = 503
    restarted = MiscService(client, store, clock)  # empty memory, same database
    assert (await restarted.category("ribbon")).entries[1].name == "Effort Ribbon"
    # The copy is stale: once the service is back, the next request asks it.
    fake.status, fake.calls = 200, []
    clock.now += RETRY_AFTER + 1
    await restarted.category("ribbon")
    assert fake.calls == ["/v1/misc/ribbon"]


@pytest.mark.asyncio
async def test_never_reached_and_nothing_stored(service, fake):
    fake.status = 503
    with pytest.raises(MiscUnavailable):
        await service.categories()


@pytest.mark.asyncio
async def test_disabled_client_uses_the_stored_copy(store, clock):
    store.rows["type"] = {"category": "type", "count": 1, "entries": [_entry("type", "fire", "Fire")]}
    off = MiscService(SpriteServiceClient(""), store, clock)
    assert (await off.category("type")).entries[0].key == "type/fire"
    with pytest.raises(MiscUnavailable):
        await off.categories()


@pytest.mark.asyncio
async def test_unknown_category(service):
    with pytest.raises(MiscNotFound):
        await service.category("nope")
    with pytest.raises(MiscNotFound):
        await service.category("_categories")  # the list's storage name isn't a category


@pytest.mark.asyncio
async def test_evict_asks_again(service, fake):
    await service.category("ribbon")
    await service.categories()
    assert service.evict() == 2
    await service.category("ribbon")
    assert fake.calls == ["/v1/misc/ribbon", "/v1/misc", "/v1/misc/ribbon"]


# ── routes ──────────────────────────────────────────────────────────────────


@pytest.fixture
def api(service, monkeypatch) -> TestClient:
    monkeypatch.setattr(misc_mod, "misc_service", service)
    monkeypatch.setattr(settings, "notify_update_secret", "s3cret")
    app = FastAPI()
    app.include_router(misc_router.router)
    app.include_router(admin_router.router)
    return TestClient(app)


def test_routes(api):
    assert api.get("/misc").json()["categories"][0] == {"category": "ribbon", "count": 2}
    ribbons = api.get("/misc/ribbon").json()
    assert ribbons["count"] == 2 and "why" not in ribbons["entries"][0]
    found = api.get("/misc/ribbon", params={"q": "CHAMP"}).json()
    assert [e["key"] for e in found["entries"]] == ["ribbon/champion-ribbon"] and found["count"] == 1
    assert api.get("/misc/ribbon", params={"q": "effort-rib"}).json()["count"] == 1  # the key's name too
    entry = api.get("/misc/ribbon/Champion-Ribbon").json()
    assert entry["sprite"] == f"{FILES}/ribbon/gen8/champion-ribbon.png"
    assert api.get("/misc/ribbon/nope").status_code == 404
    assert api.get("/misc/nope").status_code == 404
    assert api.get("/misc/nope/x").status_code == 404


def test_503_with_retry_after(api, fake):
    fake.status = 503
    r = api.get("/misc/ribbon")
    assert r.status_code == 503 and r.headers["Retry-After"] == str(int(RETRY_AFTER))
    assert api.get("/misc").status_code == 503


def test_admin_cache_misc(api, fake):
    api.get("/misc/ribbon")
    assert api.delete("/admin/cache/misc").status_code == 401
    assert api.delete("/admin/cache/misc", headers={"X-Admin-Secret": "wrong"}).status_code == 401
    r = api.delete("/admin/cache/misc", headers={"X-Admin-Secret": "s3cret"})
    assert r.status_code == 200 and r.json() == {"status": "ok", "deleted": 1}
    api.get("/misc/ribbon")
    assert fake.calls == ["/v1/misc/ribbon"] * 2


def test_the_app_keeps_retry_after(service, fake, monkeypatch):
    """The app's own HTTPException handler passes the exception's headers on."""
    from app.main import app

    monkeypatch.setattr(misc_mod, "misc_service", service)
    fake.status = 503
    r = TestClient(app).get("/misc/ribbon")
    assert r.status_code == 503 and r.headers["Retry-After"] == str(int(RETRY_AFTER))
    assert r.headers["Access-Control-Allow-Origin"] == "*"
