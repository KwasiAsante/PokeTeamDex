"""Lookup API (#357, design doc §4.3). Read-only and public: it only returns
URLs of files that /files already serves.

    GET  /v1/pokemon/{key}/assets          every indexed file for a Pokémon/form
    GET  /v1/pokemon/{key}/resolved?gen=   the chosen file per SpriteUrlsFull field
    POST /v1/resolve                       the same for many keys at once

    GET  /v1/items/{key}/assets            every indexed file for an item (#417)
    GET  /v1/items/{key}/resolved          the chosen item sprite
    POST /v1/items/resolve                 the same for many items at once

    GET  /v1/misc                          the misc categories (#423)
    GET  /v1/misc/{category}               every entry of a category, with its chosen file
    GET  /v1/misc/{category}/{name}        one entry (?explain=true adds the rule)
    GET  /v1/misc/{category}/{name}/assets every indexed file for an entry

``key`` is a PokéAPI Pokémon or form name (``giratina-origin``,
``shellos-east``). The backend (#358) uses ``POST /v1/resolve`` for
``/varieties`` and ``/forms``. An item key is the backend catalog's item name
(``leftovers``, ``normalium-z``); the backend (#420) uses
``POST /v1/items/resolve`` for ``/items``. A misc key is
``<category>/<name>`` (``ribbon/champion-ribbon``); the backend (#424) serves
``GET /v1/misc/{category}`` as its ``/misc``.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from app.config import Settings
from app.index.build import MISC_SOURCE
from app.index.db import connect, index_path, normalize_key
from app.lookup import prefs as prefs_mod
from app.lookup.chooser import Asset, Chooser, IndexOutdated, sprite_urls
from app.lookup.item_chooser import ItemChooser, MiscChooser
from app.openapi import MISC_CATEGORY_SCHEMA, gen_schema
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


# ── misc (#423) ──────────────────────────────────────────────────────────────

# misc.json fields that have their own response field (or none: ``files`` is
# ``variants``, ``resolution`` describes the files). The rest is ``extra``.
_MISC_OWN_FIELDS = {"name", "description", "origin_gen", "files", "resolution"}


class MiscCategory(BaseModel):
    """A misc category and how many entries it has."""

    category: str = Field(description="Category name as used in URLs and keys, e.g. 'ribbon', 'origin-mark'.")
    count: int = Field(description="Entries in the category.")


class MiscCategories(BaseModel):
    """Every misc category the index has."""

    categories: list[MiscCategory]


class MiscEntry(BaseModel):
    """One misc entry (a ribbon, a mark, a type icon…) and its images."""

    key: str = Field(description="'<category>/<name>', e.g. 'ribbon/champion-ribbon'.")
    category: str
    name: str = Field(description="English name, e.g. 'Champion Ribbon'.")
    names: dict[str, str | None] = Field(
        description="The names data/misc.json has: 'eng', 'jpn', 'jpn_ro' (Japanese romanised; may be null).")
    description: str | None = Field(description="English description, where data/misc.json has one.")
    origin_gen: int | None = Field(description="Generation the entry first appeared in, where known.")
    extra: dict = Field(
        description="The category's other data/misc.json fields, as given: a mark's 'id' and 'title', "
                    "a type logo's 'colors' per variant, 'attributes' such as is_all_white…")
    sprite: str | None = Field(description="Public URL of the chosen file, or null when no rule finds one.")
    variants: dict[str, str] = Field(
        description="Every file the entry has, by variant → URL: PokeSprite's variant ('gen-8', 'home', "
                    "'legends-arceus', 'gen-4/shadow'…); another source's file as '<source>[/<label>]' "
                    "(custom art: 'custom', 'custom/gold'). For showing a variant the rules don't choose.")
    why: str | None = Field(
        default=None,
        description="Only with ?explain=true: the rule that chose the file: 'pin' or "
                    "'<category>.any[<rank>]' (e.g. 'ribbon.any[2]', 'ribbon/x: sprite.any[0]').")


class MiscCategoryEntries(BaseModel):
    """Every entry of one category."""

    category: str
    count: int
    entries: list[MiscEntry]


Category = Annotated[str, Path(description="Misc category, e.g. 'ribbon', 'mark', 'origin-mark', 'type'.",
                               examples=["ribbon"]), MISC_CATEGORY_SCHEMA]
MiscName = Annotated[str, Path(description="Entry name within its category, e.g. 'champion-ribbon'.",
                               examples=["champion-ribbon"])]

_UNKNOWN_CATEGORY = {404: {"description": "Not a misc category."}}
_UNKNOWN_MISC = {404: {"description": "Not a misc category, or no such entry in it."}}


def get_misc_chooser(request: Request) -> Iterator[MiscChooser]:
    path = index_path(_settings(request).data_dir)
    if not path.is_file():
        raise HTTPException(503, "no sprite index yet: import sources and build it (python -m app.index build)")
    conn = connect(path)
    try:
        prefs_mod.ensure_seeded(conn)
        yield MiscChooser(conn, prefs_mod.load(conn))
    except sqlite3.Error as exc:
        raise HTTPException(503, f"sprite index unavailable: {exc}") from None
    finally:
        conn.close()


def _variant(a: Asset) -> str:
    if a.source == MISC_SOURCE:
        return a.style
    return f"{a.source}/{a.style}" if a.style else a.source


def _misc_entry(chooser: MiscChooser, settings: Settings, row: sqlite3.Row, assets: list[Asset],
                explain: bool) -> MiscEntry:
    data = json.loads(row["data"])
    names = data.get("name") if isinstance(data.get("name"), dict) else {}
    desc = data.get("description")
    variants: dict[str, str] = {}
    for a in assets:
        if not a.bonus:
            variants.setdefault(_variant(a), settings.file_url(a.file))
    choice = chooser.choose(row["key"], assets)
    return MiscEntry(
        key=row["key"], category=row["category"], name=row["name"], names=names,
        description=(desc.get("eng") if isinstance(desc, dict) else desc) or None,
        origin_gen=data.get("origin_gen") if isinstance(data.get("origin_gen"), int) else None,
        extra={k: v for k, v in data.items() if k not in _MISC_OWN_FIELDS},
        sprite=settings.file_url(choice.asset.file) if choice else None, variants=variants,
        why=(choice.why if choice else None) if explain else None)


def _known_category(chooser: MiscChooser, category: str) -> str:
    category = normalize_key(category)
    if category not in chooser.categories():
        raise HTTPException(404, f"{category!r} is not a misc category")
    return category


def _misc_row(chooser: MiscChooser, category: str, name: str) -> sqlite3.Row:
    category = _known_category(chooser, category)
    key = f"{category}/{normalize_key(name)}"
    row = chooser.conn.execute("SELECT key, category, name, data FROM misc_key WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise HTTPException(404, f"no {category} named {normalize_key(name)!r}")
    return row


@router.get("/misc", response_model=MiscCategories, summary="Misc categories",
            responses=_NO_INDEX)
def misc_categories(chooser: MiscChooser = Depends(get_misc_chooser)) -> MiscCategories:
    """The misc categories (ribbons, marks, origin marks, special attributes,
    type icons and logos, body styles, move-category seals) and each one's
    entry count. Empty before PokeSprite's misc files are imported."""
    return MiscCategories(categories=[MiscCategory(category=c, count=n) for c, n in chooser.categories().items()])


@router.get("/misc/{category}", response_model=MiscCategoryEntries, summary="Every entry of a misc category",
            responses={**_UNKNOWN_CATEGORY, **_NO_INDEX})
def misc_category(category: Category, request: Request,
                  chooser: MiscChooser = Depends(get_misc_chooser)) -> MiscCategoryEntries:
    """Every entry with its names, description, origin gen, the category's
    extra data, the chosen file (``sprite``: the entry's pin, else the first
    candidate of its own rule or its category's) and every variant's file.
    The backend (#424) serves this to the app."""
    category = _known_category(chooser, category)
    settings = _settings(request)
    assets = chooser.category_assets(category)
    entries = [_misc_entry(chooser, settings, row, assets.get(row["key"], []), False)
               for row in chooser.entries(category)]
    return MiscCategoryEntries(category=category, count=len(entries), entries=entries)


@router.get("/misc/{category}/{name}", response_model=MiscEntry, response_model_exclude_none=False,
            summary="One misc entry", responses={**_UNKNOWN_MISC, **_NO_INDEX})
def misc_entry(category: Category, name: MiscName, request: Request,
               explain: bool = Query(default=False, description="Also return the rule behind the choice (`why`)."),
               chooser: MiscChooser = Depends(get_misc_chooser)) -> MiscEntry:
    """One entry, as in ``GET /v1/misc/{category}``."""
    row = _misc_row(chooser, category, name)
    return _misc_entry(chooser, _settings(request), row, chooser.assets(row["key"]), explain)


@router.get("/misc/{category}/{name}/assets", summary="Every indexed file for a misc entry",
            responses={**_UNKNOWN_MISC, **_NO_INDEX}, response_model=AssetsResponse,
            response_model_exclude_unset=True)
def misc_assets(category: Category, name: MiscName, request: Request,
                chooser: MiscChooser = Depends(get_misc_chooser)) -> dict:
    """Every file the index has for the entry, grouped by source, then kind
    (``misc``), as ``GET /v1/items/{key}/assets``. Used by the admin UI."""
    key = _misc_row(chooser, category, name)["key"]
    settings = _settings(request)
    grouped: dict[str, dict[str, list[dict]]] = {}
    for a in chooser.assets(key):
        grouped.setdefault(a.source, {}).setdefault(a.kind, []).append(a.to_json(settings))
    return {"key": key, "count": sum(len(v) for s in grouped.values() for v in s.values()),
            "sources": grouped}
