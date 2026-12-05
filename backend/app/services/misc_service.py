"""MiscService (#424): ribbons, marks, type icons and the other misc art, from
the sprite service's ``/v1/misc``.

- Each answer (the category list, or one category) is kept in memory for
  ``MISC_TTL`` seconds, then asked for again.
- The last good answer is also stored in ``catalog_cache`` (kind ``misc``), so
  a restart while the sprite service is down still answers.
- While the service is down, the last answer (memory, else the stored copy)
  is served as it is; the client's cooldown keeps that cheap.
- Nothing known at all (never reached, nothing stored) → ``MiscUnavailable``,
  which the router turns into 503 with ``Retry-After``.
- ``DELETE /admin/cache/misc`` (the sprite service calls it after a misc
  change) drops the memory copy, so the next request asks again.
"""

from __future__ import annotations

import logging
import math
import time
from datetime import datetime, timezone
from typing import Awaitable, Callable, Protocol, TypeVar

from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.catalog_cache import CatalogCache
from app.schemas.misc import MiscCategoriesResponse, MiscCategoryResponse
from app.services.sprite_service import SpriteNotFound, SpriteServiceClient, sprite_client

logger = logging.getLogger(__name__)

MISC_TTL = 300.0  # seconds an answer is served before asking again
KIND = "misc"  # catalog_cache.kind
CATEGORIES = "_categories"  # catalog_cache.name of the category list; a category is stored under its name

_M = TypeVar("_M", bound=BaseModel)


class MiscUnavailable(Exception):
    """The sprite service can't be reached and nothing was ever stored."""


class MiscNotFound(Exception):
    """No such category (or entry)."""


class MiscStore(Protocol):
    async def load(self, name: str) -> dict | None: ...
    async def save(self, name: str, data: dict) -> None: ...


class DbMiscStore:
    """The last good answers, in ``catalog_cache`` rows of kind ``misc``. A
    database error is logged and treated as nothing stored / not saved."""

    async def load(self, name: str) -> dict | None:
        from app.database import AsyncSessionLocal

        try:
            async with AsyncSessionLocal() as db:
                row = await db.get(CatalogCache, (KIND, name))
                return row.data if row is not None else None
        except Exception as exc:
            logger.warning("misc: couldn't read the stored copy of %r: %s", name, exc)
            return None

    async def save(self, name: str, data: dict) -> None:
        from app.database import AsyncSessionLocal

        try:
            async with AsyncSessionLocal() as db:
                stmt = pg_insert(CatalogCache).values(
                    kind=KIND, name=name, pokeapi_id=None, data=data,
                    fetched_at=datetime.now(timezone.utc), ttl_days=3650)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["kind", "name"],
                    set_={"data": stmt.excluded.data, "fetched_at": stmt.excluded.fetched_at})
                await db.execute(stmt)
                await db.commit()
        except Exception as exc:
            logger.warning("misc: couldn't store %r: %s", name, exc)


class MiscService:
    def __init__(self, client: SpriteServiceClient, store: MiscStore,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._client = client
        self._store = store
        self._clock = clock
        self._memory: dict[str, tuple[float, BaseModel]] = {}  # name → (fetched at, answer)

    async def categories(self) -> MiscCategoriesResponse:
        return await self._answer(CATEGORIES, self._client.misc_categories, MiscCategoriesResponse)

    async def category(self, category: str) -> MiscCategoryResponse:
        category = category.strip().lower()
        if not category or category == CATEGORIES:
            raise MiscNotFound(category)
        return await self._answer(category, lambda: self._client.misc(category), MiscCategoryResponse)

    def evict(self) -> int:
        """Drop the memory copy; the stored copy stays as the outage fallback."""
        n = len(self._memory)
        self._memory.clear()
        return n

    async def _answer(self, name: str, fetch: Callable[[], Awaitable[_M | None]], model: type[_M]) -> _M:
        hit = self._memory.get(name)
        if hit is not None and self._clock() - hit[0] < MISC_TTL:
            return hit[1]  # type: ignore[return-value]
        try:
            fresh = await fetch()
        except SpriteNotFound:
            self._memory.pop(name, None)
            raise MiscNotFound(name) from None
        if fresh is not None:
            self._memory[name] = (self._clock(), fresh)
            await self._store.save(name, fresh.model_dump(mode="json"))
            return fresh
        if hit is not None:
            return hit[1]  # type: ignore[return-value]  # stale: the service is down
        stored = await self._store.load(name)
        if stored is not None:
            try:
                answer = model.model_validate(stored)
            except ValueError as exc:
                logger.warning("misc: the stored copy of %r doesn't validate: %s", name, exc)
            else:
                self._memory[name] = (-math.inf, answer)  # stale: asked for again next time
                return answer
        raise MiscUnavailable(name)


misc_service = MiscService(sprite_client, DbMiscStore())
