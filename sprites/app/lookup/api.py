"""Lookup API (#357, design doc §4.3). Read-only and public: it only returns
URLs of files that /files already serves.

    GET  /v1/pokemon/{key}/assets          every indexed file for a Pokémon/form
    GET  /v1/pokemon/{key}/resolved?gen=   the chosen file per SpriteUrlsFull field
    POST /v1/resolve                       the same for many keys at once

    GET  /v1/items/{key}/assets            every indexed file for an item (#417)
    GET  /v1/items/{key}/resolved          the chosen item sprite
    POST /v1/items/resolve                 the same for many items at once

``key`` is a PokéAPI Pokémon or form name (``giratina-origin``,
``shellos-east``). The backend (#358) uses ``POST /v1/resolve`` for
``/varieties`` and ``/forms``. An item key is the backend catalog's item name
(``leftovers``, ``normalium-z``); the backend (#420) uses
``POST /v1/items/resolve`` for ``/items``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from app.config import Settings
from app.index.db import connect, index_path, normalize_key
from app.lookup import prefs as prefs_mod
from app.lookup.chooser import Chooser, IndexOutdated, sprite_urls
from app.lookup.item_chooser import ItemChooser
from app.openapi import gen_schema
from app.schemas import AssetsResponse

router = APIRouter(prefix="/v1", tags=["lookup"])

MAX_BATCH = 500


_URL = "Public URL of the chosen file, or null when no rule finds one."


class SpriteUrls(BaseModel):
    """One URL per image field: same fields as the backend's SpriteUrlsFull.
    A field is a slot (official_artwork, home, game_front, icon) plus
    optional _female and _shiny."""

    official_artwork: str | None = Field(default=None, description="Official artwork. " + _URL)
    official_artwork_shiny: str | None = None
    official_artwork_female: str | None = None
    official_artwork_female_shiny: str | None = None
    home: str | None = Field(default=None, description="Pokémon HOME render. " + _URL)
    home_shiny: str | None = None
    home_female: str | None = None
    home_female_shiny: str | None = None
    game_front: str | None = Field(
        default=None, description="In-game front (battle) sprite for the gen asked. " + _URL)
    game_front_shiny: str | None = None
    game_front_female: str | None = None
    game_front_female_shiny: str | None = None
    icon: str | None = Field(default=None, description="Box icon. " + _URL)
    icon_shiny: str | None = None
    icon_female: str | None = None
    icon_female_shiny: str | None = None


class Resolved(BaseModel):
    """The chosen files for one Pokémon or form."""

    key: str = Field(description="The key asked for, lowercased.")
    gen: int | None = Field(description="The gen asked for; null for the Pokédex.")
    sprite_urls: SpriteUrls
    why: dict[str, str] | None = Field(
        default=None,
        description="Only with ?explain=true: field → the rule that chose its file: 'pin', "
                    "'<target>.<scope>[<rank>]' (e.g. 'battle_front.5[0]'), or '… use <field>: …'.",
    )


class ResolveRequest(BaseModel):
    """Keys to look up, all for the same gen."""

    keys: list[str] = Field(
        min_length=1, max_length=MAX_BATCH,
        description=f"PokéAPI Pokémon or form names (not case-sensitive), at most {MAX_BATCH}. "
                    "Each is answered under the name as sent; duplicates once.",
        examples=[["pikachu", "giratina-origin", "shellos-east"]],
    )
    gen: Annotated[int | None, gen_schema()] = Field(
        default=None, ge=1, le=9, description="Generation (1–9); omit for the Pokédex (no gen).")


class ResolveResponse(BaseModel):
    """The chosen files for each key asked for."""

    gen: int | None = Field(description="The gen asked for; null for the Pokédex.")
    results: dict[str, SpriteUrls | None] = Field(
        description="Key → its image URLs; null for a name that isn't a Pokémon or form.")


Key = Annotated[str, Path(
    description="PokéAPI Pokémon or form name, e.g. 'pikachu', 'giratina-origin', 'shellos-east'. "
                "Not case-sensitive.",
    examples=["pikachu"],
)]

_NO_INDEX = {503: {"description": "No sprite index yet, or the index is unavailable or outdated."}}
_UNKNOWN_KEY = {404: {"description": "Not a PokéAPI Pokémon or form name."}}


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def get_chooser(request: Request) -> Iterator[Chooser]:
    settings = _settings(request)
    path = index_path(settings.data_dir)
    if not path.is_file():
        raise HTTPException(503, "no sprite index yet: import sources and build it (python -m app.index build)")
    conn = connect(path)
    try:
        prefs_mod.ensure_seeded(conn)
        yield Chooser(conn, prefs_mod.load(conn))
    except sqlite3.Error as exc:
        raise HTTPException(503, f"sprite index unavailable: {exc}") from None
    finally:
        conn.close()


def _resolve(chooser: Chooser, settings: Settings, key: str, gen: int | None, explain: bool) -> Resolved:
    try:
        choices = chooser.choose(key, gen)
    except IndexOutdated as exc:
        raise HTTPException(503, str(exc)) from None
    return Resolved(key=key, gen=gen, sprite_urls=SpriteUrls(**sprite_urls(choices, settings)),
                    why={f: c.why for f, c in choices.items() if c} if explain else None)


def _known(chooser: Chooser, key: str) -> None:
    if not chooser.is_key(key):
        raise HTTPException(404, f"{key!r} is not a PokéAPI Pokémon or form name")


@router.get("/pokemon/{key}/assets", summary="Every indexed file for a Pokémon/form",
            responses={**_UNKNOWN_KEY, **_NO_INDEX}, response_model=AssetsResponse,
            response_model_exclude_unset=True)
def assets(key: Key, request: Request, chooser: Chooser = Depends(get_chooser)) -> dict:
    """Every file the index has for the key, grouped by source, then kind:
    ``{"key", "count", "sources": {source: {kind: [file, ...]}}}``, each file
    with its URL and what the index knows about it (gen, game, style, shiny,
    female, …). Includes bonus art and files that no rule would choose; used
    by the admin UI and for debugging."""
    key = normalize_key(key)
    _known(chooser, key)
    settings = _settings(request)
    grouped: dict[str, dict[str, list[dict]]] = {}
    for a in chooser.assets(key):
        grouped.setdefault(a.source, {}).setdefault(a.kind, []).append(a.to_json(settings))
    return {"key": key, "count": sum(len(v) for s in grouped.values() for v in s.values()),
            "sources": grouped}


@router.get("/pokemon/{key}/resolved", response_model=Resolved, response_model_exclude_none=False,
            summary="The chosen file per SpriteUrlsFull field", responses={**_UNKNOWN_KEY, **_NO_INDEX})
def resolved(key: Key, request: Request,
             gen: Annotated[int | None, Query(ge=1, le=9, description="Generation (1–9). Omit for the Pokédex (no gen)."),
                            gen_schema()] = None,
             explain: bool = Query(default=False, description="Also return the rule behind each choice (`why`)."),
             chooser: Chooser = Depends(get_chooser)) -> Resolved:
    """One URL per image field for a Pokémon or form, as the backend serves
    it: a pin for the key wins, else the first rule candidate with a file.
    A field is null when nothing has a file for it."""
    key = normalize_key(key)
    _known(chooser, key)
    return _resolve(chooser, _settings(request), key, gen, explain)


@router.post("/resolve", response_model=ResolveResponse, summary="Chosen files for many Pokémon/forms",
             responses=_NO_INDEX)
def resolve_many(body: ResolveRequest, request: Request,
                 chooser: Chooser = Depends(get_chooser)) -> ResolveResponse:
    """``GET /v1/pokemon/{key}/resolved`` for up to 500 keys at once, all for
    the same gen. A name that isn't a Pokémon or form answers null instead of
    failing the batch. The backend calls this for its varieties and forms."""
    settings = _settings(request)
    results: dict[str, SpriteUrls | None] = {}
    for asked in dict.fromkeys(body.keys):
        # Answered under the name as sent, so the caller finds its own key.
        key = normalize_key(asked)
        results[asked] = (_resolve(chooser, settings, key, body.gen, False).sprite_urls
                          if chooser.is_key(key) else None)
    return ResolveResponse(gen=body.gen, results=results)


# ── items (#417) ─────────────────────────────────────────────────────────────


class ItemSprite(BaseModel):
    """An item's image."""

    sprite: str | None = Field(description="Public URL of the item's chosen file, or null when no rule finds one.")


class ItemResolved(ItemSprite):
    """The chosen file for one item."""

    key: str = Field(description="The key asked for, lowercased.")
    why: str | None = Field(
        default=None,
        description="Only with ?explain=true: the rule that chose the file: 'pin' or "
                    "'<target>.any[<rank>]' (e.g. 'sprite.any[0]', 'bike: sprite.any[1]').")


class ItemResolveRequest(BaseModel):
    """Items to look up."""

    keys: list[str] = Field(
        min_length=1, max_length=MAX_BATCH,
        description=f"Item names as the backend catalog names them (not case-sensitive), at most {MAX_BATCH}. "
                    "Each is answered under the name as sent; duplicates once.",
        examples=[["leftovers", "normalium-z", "tm01", "leek"]],
    )


class ItemResolveResponse(BaseModel):
    """The chosen file for each item asked for."""

    results: dict[str, ItemSprite | None] = Field(
        description="Key → its image; null for a name that isn't an item.")


ItemKey = Annotated[str, Path(
    description="Item name as the backend catalog names it, e.g. 'leftovers', 'normalium-z', 'tm01'. "
                "An old name answers like its item ('leek' → 'stick'). Not case-sensitive.",
    examples=["leftovers"],
)]

_UNKNOWN_ITEM = {404: {"description": "Not an item name."}}


def get_item_chooser(request: Request) -> Iterator[ItemChooser]:
    path = index_path(_settings(request).data_dir)
    if not path.is_file():
        raise HTTPException(503, "no sprite index yet: import sources and build it (python -m app.index build)")
    conn = connect(path)
    try:
        prefs_mod.ensure_seeded(conn)
        yield ItemChooser(conn, prefs_mod.load(conn))
    except sqlite3.Error as exc:
        raise HTTPException(503, f"sprite index unavailable: {exc}") from None
    finally:
        conn.close()


def _known_item(chooser: ItemChooser, key: str) -> None:
    if not chooser.is_key(key):
        raise HTTPException(404, f"{key!r} is not an item name")


@router.get("/items/{key}/assets", summary="Every indexed file for an item",
            responses={**_UNKNOWN_ITEM, **_NO_INDEX}, response_model=AssetsResponse,
            response_model_exclude_unset=True)
def item_assets(key: ItemKey, request: Request, chooser: ItemChooser = Depends(get_item_chooser)) -> dict:
    """Every file the index has for the item (an old name's: its item's),
    grouped by source, then kind (``item``): ``{"key", "count", "sources":
    {source: {kind: [file, ...]}}}``. Includes files no rule would choose
    (variants, outlines, older games' copies); used by the admin UI."""
    key = normalize_key(key)
    _known_item(chooser, key)
    settings = _settings(request)
    grouped: dict[str, dict[str, list[dict]]] = {}
    for a in chooser.assets(key):
        grouped.setdefault(a.source, {}).setdefault(a.kind, []).append(a.to_json(settings))
    return {"key": key, "count": sum(len(v) for s in grouped.values() for v in s.values()),
            "sources": grouped}


@router.get("/items/{key}/resolved", response_model=ItemResolved, response_model_exclude_none=False,
            summary="The chosen file for an item", responses={**_UNKNOWN_ITEM, **_NO_INDEX})
def item_resolved(key: ItemKey, request: Request,
                  explain: bool = Query(default=False, description="Also return the rule behind the choice (`why`)."),
                  chooser: ItemChooser = Depends(get_item_chooser)) -> ItemResolved:
    """The item's image as the backend serves it: its pin, else the first
    rule candidate with a file (PokeSprite's icon first, then PokéAPI's).
    ``sprite`` is null when nothing has a file for it."""
    key = normalize_key(key)
    _known_item(chooser, key)
    choice = chooser.choose(key)
    return ItemResolved(key=key, sprite=_settings(request).file_url(choice.asset.file) if choice else None,
                        why=(choice.why if choice else None) if explain else None)


@router.post("/items/resolve", response_model=ItemResolveResponse, summary="Chosen files for many items",
             responses=_NO_INDEX)
def item_resolve_many(body: ItemResolveRequest, request: Request,
                      chooser: ItemChooser = Depends(get_item_chooser)) -> ItemResolveResponse:
    """``GET /v1/items/{key}/resolved`` for up to 500 items at once. A name
    that isn't an item answers null instead of failing the batch. The
    backend calls this for its item catalog."""
    settings = _settings(request)
    results: dict[str, ItemSprite | None] = {}
    for asked in dict.fromkeys(body.keys):
        key = normalize_key(asked)
        if not chooser.is_key(key):
            results[asked] = None
            continue
        choice = chooser.choose(key)
        results[asked] = ItemSprite(sprite=settings.file_url(choice.asset.file) if choice else None)
    return ItemResolveResponse(results=results)
