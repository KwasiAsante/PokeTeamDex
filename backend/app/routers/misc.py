from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from app.core.openapi import enum_schema
from app.schemas.misc import MISC_CATEGORIES, MiscCategoriesResponse, MiscCategoryResponse, MiscEntry
from app.services import misc_service as misc_mod
from app.services.sprite_service import RETRY_AFTER

router = APIRouter(prefix="/misc", tags=["misc"])

_Category = Annotated[str, Path(description="Misc category, e.g. 'ribbon', 'mark', 'type'."),
                      enum_schema(MISC_CATEGORIES)]
_UNAVAILABLE = {503: {"description": "The sprite service hasn't answered yet and no earlier answer is stored; "
                                     "retry after `Retry-After` seconds."}}


def _unavailable() -> HTTPException:
    return HTTPException(503, detail="Misc data isn't available yet; try again shortly",
                         headers={"Retry-After": str(int(RETRY_AFTER))})


async def _category(category: str) -> MiscCategoryResponse:
    try:
        return await misc_mod.misc_service.category(category)
    except misc_mod.MiscNotFound:
        raise HTTPException(404, detail=f"{category!r} is not a misc category") from None
    except misc_mod.MiscUnavailable:
        raise _unavailable() from None


@router.get("", response_model=MiscCategoriesResponse, summary="List misc categories", responses=_UNAVAILABLE)
async def list_misc_categories() -> MiscCategoriesResponse:
    """
    The misc art categories (ribbons, marks, origin marks, special attributes,
    type icons and logos, body styles, move-category seals) with their entry
    counts, from the sprite service's `/v1/misc` (#424). Kept for 5 minutes;
    the last good answer is also stored in `catalog_cache`, so while the sprite
    service is down the last answer is served from memory, else the stored
    copy (a restart during an outage still answers). With nothing known at
    all: `503` with `Retry-After: 30`. No authentication.
    """
    try:
        return await misc_mod.misc_service.categories()
    except misc_mod.MiscUnavailable:
        raise _unavailable() from None


@router.get("/{category}", response_model=MiscCategoryResponse, summary="List a misc category",
            responses={404: {"description": "Not a misc category."}, **_UNAVAILABLE})
async def list_misc_category(
    category: _Category,
    q: Annotated[str | None, Query(description="Only entries whose name contains this (case ignored).",
                                   examples=["champion"])] = None,
) -> MiscCategoryResponse:
    """
    Every entry of a category: names, description, origin gen, the
    category's extra data, the chosen image (`sprite`, the sprite service's
    choice including admin pins) and every variant's image. Kept for 5
    minutes; the last answer is served while the sprite service is down.

    `q` keeps entries whose name or key contains it (case ignored). An unknown
    category is a 404. Each entry has `key` (`ribbon/champion-ribbon`), English
    `name`, `names`, `description`, `origin_gen`, `extra`, `sprite` and
    `variants`. No authentication.
    """
    answer = await _category(category)
    if not q:
        return answer
    needle = q.strip().lower()
    entries = [e for e in answer.entries
               if needle in e.name.lower() or needle in e.key.split("/", 1)[-1]]
    return MiscCategoryResponse(category=answer.category, count=len(entries), entries=entries)


@router.get("/{category}/{name}", response_model=MiscEntry, summary="Get a misc entry",
            responses={404: {"description": "Not a misc category, or no such entry in it."}, **_UNAVAILABLE})
async def get_misc_entry(
    category: _Category,
    name: Annotated[str, Path(description="Entry name within its category.", examples=["champion-ribbon"])],
) -> MiscEntry:
    """One entry, as in `GET /misc/{category}`: 404 for an unknown category or
    name. No authentication."""
    answer = await _category(category)
    key = f"{answer.category}/{name.strip().lower()}"
    entry = next((e for e in answer.entries if e.key == key), None)
    if entry is None:
        raise HTTPException(404, detail=f"no {answer.category} named {name!r}")
    return entry
