"""Client for the self-hosted sprite service (#244, #358).

``POST {SPRITE_SERVICE_URL}/v1/resolve`` takes PokéAPI Pokémon/form names and
a gen and returns the chosen file per ``SpriteUrlsFull`` field, as public URLs
under the service's ``/files``. The resolver overlays those on every
``/resolved``, ``/varieties`` and ``/forms`` response (not on the cached
data), so:

- preference changes and re-imports show up on the next request, with no
  cache flush;
- if the service is down or not configured, the response keeps the URLs the
  resolver built itself (upstream GitHub / Showdown), which the app has
  always used. After a failure the client waits ``RETRY_AFTER`` seconds before
  trying again, so an outage costs one timeout, not one per request.

Items (#420): ``POST /v1/items/resolve`` takes the catalog's item names and
returns each one's chosen icon; ``CatalogService`` overlays it on ``/items``
the same way. One client (``sprite_client``) serves both, so they share the
down state: if one route is down, both are skipped.

Misc (#424): ``GET /v1/misc`` and ``GET /v1/misc/{category}`` (ribbons,
marks, type icons…), read by ``MiscService``, which keeps the last answer.
Same client, same down state; a 404 (no such category) isn't an outage.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

import httpx

from app.core.config import settings
from app.schemas.misc import MiscCategoriesResponse, MiscCategoryResponse
from app.schemas.pokemon_resolved import SpriteUrlsFull

logger = logging.getLogger(__name__)

_UNKNOWN = object()  # an item name the sprite service doesn't know
MAX_BATCH = 500  # the sprite service's limit per request
RETRY_AFTER = 30.0  # seconds to skip the service after a failure


class SpriteNotFound(Exception):
    """The sprite service answered 404: it's up, the thing doesn't exist."""


class SpriteServiceClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 2.0,
        *,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._clock = clock
        self._down_until = 0.0
        self._down = False

    @property
    def enabled(self) -> bool:
        return bool(self.base_url)

    async def resolve(self, keys: list[str], gen: int | None) -> dict[str, SpriteUrlsFull | None] | None:
        """Key → its sprite URLs (None for a name the service doesn't know),
        or None when the service is off, cooling down after a failure, or
        fails now: the caller then keeps its own URLs."""
        return await self._post_batches("/v1/resolve", keys, {"gen": gen},
                                        lambda urls: SpriteUrlsFull(**urls) if urls else None)

    async def resolve_items(self, keys: list[str]) -> dict[str, str | None] | None:
        """Item name → its chosen icon URL (None when the service has no file
        for it), for the names the service knows; a name it doesn't know is
        left out. None when the service is off, cooling down or fails now:
        the caller keeps PokéAPI's URLs (#420)."""
        got = await self._post_batches("/v1/items/resolve", keys, {},
                                       lambda item: _UNKNOWN if item is None else item["sprite"])
        return None if got is None else {k: v for k, v in got.items() if v is not _UNKNOWN}

    async def misc_categories(self) -> MiscCategoriesResponse | None:
        """The misc categories and their counts, or None when the service is
        off, cooling down or fails now."""
        return await self._get("/v1/misc", MiscCategoriesResponse.model_validate)

    async def misc(self, category: str) -> MiscCategoryResponse | None:
        """Every entry of a misc category, or None as above. Raises
        ``SpriteNotFound`` for a category the service doesn't have."""
        return await self._get(f"/v1/misc/{category}", MiscCategoryResponse.model_validate)

    async def _get(self, route: str, parse: Callable[[Any], Any]) -> Any | None:
        if not self.enabled or self._clock() < self._down_until:
            return None
        try:
            resp = await self._client.get(f"{self.base_url}{route}")
            if resp.status_code == 404:
                self._up()
                raise SpriteNotFound(route)
            resp.raise_for_status()
            parsed = parse(resp.json())
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:  # pydantic errors are ValueErrors
            self._failed(exc)
            return None
        self._up()
        return parsed

    async def _post_batches(self, route: str, keys: list[str], extra: dict,
                            parse: Callable[[Any], Any]) -> dict | None:
        """POST ``{"keys": [...], **extra}`` in batches of ``MAX_BATCH``; key →
        ``parse(result)``. None (and the cooldown) on any failure, including
        a reply ``parse`` can't read."""
        keys = list(dict.fromkeys(k for k in keys if k))
        if not self.enabled or not keys or self._clock() < self._down_until:
            return None
        results: dict = {}
        try:
            for start in range(0, len(keys), MAX_BATCH):
                resp = await self._client.post(
                    f"{self.base_url}{route}", json={"keys": keys[start:start + MAX_BATCH], **extra})
                resp.raise_for_status()
                for key, got in resp.json()["results"].items():
                    results[key] = parse(got)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self._failed(exc)
            return None
        self._up()
        return results

    def _failed(self, exc: Exception) -> None:
        """503 (no index yet), connection refused (container stopped),
        timeout, or a response we can't read: skip the service for a while."""
        self._down_until = self._clock() + RETRY_AFTER
        if not self._down:
            logger.warning(
                "sprite service %s unavailable (%s: %s); using upstream sprite URLs, "
                "retrying in %.0fs", self.base_url, type(exc).__name__, exc, RETRY_AFTER)
        self._down = True

    def _up(self) -> None:
        if self._down:
            logger.info("sprite service %s is back; using self-hosted sprite URLs", self.base_url)
            self._down = False


# The one client every overlay uses (#420): Pokémon and items share its down state.
sprite_client = SpriteServiceClient(settings.sprite_service_url, settings.sprite_service_timeout)
