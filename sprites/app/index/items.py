"""Item and misc keys: what item and misc files are matched to (#411, #416).

**Items.** A key is the name the backend catalog gives the item (its
``/items`` ``name``), so the backend can ask for it as is:

- every PokéAPI item from ``items.csv``, with a trailing ``--<word>`` cut off
  the way the catalog cuts it (``normalium-z--held`` → ``normalium-z``,
  ``bike--green`` → ``bike``). The cut is ``--\\w+$`` exactly: a suffix with
  a hyphen stays (``storage-key--galactic-warehouse`` is its own item there);
- every Showdown item PokéAPI doesn't have (``shared/ps_data/items.json``),
  named like the catalog names them (``_ps_slug``: ``PRZ Cure Berry`` →
  ``prz-cure-berry``).

Twelve Showdown-only items are older names of items that have art
(``ALIASES``). They answer like the item they alias, like a Pokémon's default
form (#390); no file or preference is stored under them.

**Machines** (#523). A TM, HM or TR teaches a different move in each game
(``shared/machines.json``, #521): ``tm02`` is Charm (Fairy) in Scarlet/Violet
and Dragon Claw (Dragon) in Legends Z-A. Each game's machine is a key of its
own, ``<item>@<version-group>`` (``tm02@scarlet-violet``), so it has its own
choice, pins and rules like any item. Disc art is one file per type, so a disc
(``items/tm/fairy.png``) is indexed under every machine key of its kind and
type, and under each item whose default game (the newest) it matches.

**Misc** (PokeSprite's ``misc/``: ribbons, marks, origin marks, …). PokéAPI
has none of them, so the key list is PokeSprite's own ``data/misc.json``.
A key is ``<category>/<name>``: the category singular (``origin-mark``,
``type``), the name the entry's first file's name without a variant suffix
(``body-style/head-gen6.png`` → ``body-style/head``).
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.index.names import norm

PS_ITEMS_FILE = "ps_data/items.json"  # in shared/
MACHINES_FILE = "machines.json"  # in shared/ (scripts/sync_machines.py, #521)
MACHINE_SEP = "@"  # tm02@scarlet-violet
MISC_JSON = "data/misc.json"  # in the pokesprite source
# Entries misc.json lacks (#490): the newer ribbons, same shape plus "key".
MISC_EXTRA = Path(__file__).with_name("misc_extra.json")

# The backend's CatalogService: _merge_item / _preload_kind cut this off
# PokéAPI names, and _ps_slug makes Showdown-only names.
_CATALOG_SUFFIX = re.compile(r"--\w+$")
_PS_SLUG_STRIP = re.compile(r"[',.()\[\]]")
_PS_ID = re.compile(r"[^a-z0-9]")

# Showdown-only item → the item with art it is an older name of. Pairs
# checked against Showdown's own item text (data/text/items.ts): the Gen 2
# Berries have the effects of the first ten Gen 3 Berries.
ALIASES: dict[str, str] = {
    "leek": "stick",                    # renamed in Gen 8; same effect
    "pretty-feather": "pretty-wing",    # PokéAPI keeps the older name
    "berry": "oran-berry",              # restores 10 HP
    "bitter-berry": "persim-berry",     # cures confusion
    "burnt-berry": "aspear-berry",      # cures freeze
    "gold-berry": "sitrus-berry",       # restores HP (30 in Gen 2)
    "ice-berry": "rawst-berry",         # cures a burn
    "mint-berry": "chesto-berry",       # wakes up
    "miracle-berry": "lum-berry",       # cures any status and confusion
    "mystery-berry": "leppa-berry",     # restores PP
    "prz-cure-berry": "cheri-berry",    # cures paralysis
    "psn-cure-berry": "pecha-berry",    # cures poison
}

# misc.json category → the singular used in keys and URLs.
MISC_CATEGORIES: dict[str, str] = {
    "ribbon": "ribbon",
    "mark": "mark",
    "origin-marks": "origin-mark",
    "special-attribute": "special-attribute",
    "types": "type",
    "type-logos": "type-logo",
    "body-style": "body-style",
    "seals": "seal",
}


def machine_key(item: str, version_group: str) -> str:
    """One game's machine: ``tm02`` in ``scarlet-violet`` → ``tm02@scarlet-violet``."""
    return f"{item}{MACHINE_SEP}{version_group}"


def split_machine_key(key: str) -> tuple[str, str] | None:
    """``tm02@scarlet-violet`` → (``tm02``, ``scarlet-violet``); None for any other key."""
    item, sep, vg = key.partition(MACHINE_SEP)
    return (item, vg) if sep and item and vg else None


def load_machines(shared_dir: Path | None) -> dict:
    """``shared/machines.json``, or an empty table without it."""
    if shared_dir is None:
        return {}
    try:
        return json.loads((shared_dir / MACHINES_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def catalog_name(identifier: str) -> str:
    """A PokéAPI item identifier → the backend catalog's name for it."""
    return _CATALOG_SUFFIX.sub("", identifier)


def ps_slug(display_name: str) -> str:
    """A Showdown display name → the backend catalog's name (its _ps_slug)."""
    return re.sub(r"\s+", "-", _PS_SLUG_STRIP.sub("", display_name.lower()).strip())


def _ps_id(name: str) -> str:
    return _PS_ID.sub("", name.lower())


# ── items ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Item:
    key: str
    item_id: int | None  # None: a Showdown-only item
    category: str | None
    pocket: str | None
    alias_of: str | None = None


@dataclass
class Items:
    items: dict[str, Item]  # key → item
    identifiers: dict[str, str]  # every PokéAPI identifier → its key
    # Gen 8 game index → identifier (PokeSprite's data/item-map.json numbers).
    game_index_8: dict[int, str] = field(default_factory=dict)
    # (kind, type) → the keys its disc stands for: machine keys and items
    # whose default game's machine is of that kind and type (#523).
    discs: dict[tuple[str, str], tuple[str, ...]] = field(default_factory=dict)
    by_norm: dict[str, set[str]] = field(init=False)

    def __post_init__(self) -> None:
        self.by_norm = {}
        for key in self.items:
            self.by_norm.setdefault(norm(key), set()).add(key)

    def is_key(self, key: str) -> bool:
        return key in self.items

    def canonical(self, key: str) -> str:
        item = self.items.get(key)
        return item.alias_of if item is not None and item.alias_of else key

    def by_spelling(self, name: str) -> str | None:
        """The one key spelled like ``name`` apart from separators
        (``thunderstone`` → ``thunder-stone``), or None."""
        hits = self.by_norm.get(norm(name), set())
        return next(iter(hits)) if len(hits) == 1 else None

    def machines(self, prefix: str) -> tuple[str, ...]:
        """Every TM (``tm``) or HM (``hm``) key: tm01 … tm100, hm01 …, and
        each game's (tm01@red-blue …)."""
        pattern = re.compile(rf"{prefix}\d+(?:{MACHINE_SEP}[a-z0-9-]+)?")
        return tuple(sorted(k for k in self.items if pattern.fullmatch(k)))

    def disc_keys(self, kind: str, type_: str) -> tuple[str, ...]:
        """The keys a ``kind`` (tm/hm/tr) disc in ``type_``'s colour stands for."""
        return self.discs.get((kind, type_), ())


def load_items(csv_dir: Path, shared_dir: Path | None = None) -> Items | None:
    """Item keys from PokéAPI's item CSVs in ``csv_dir`` plus Showdown's
    items in ``shared_dir``. None when ``items.csv`` isn't imported yet."""
    if not (csv_dir / "items.csv").is_file():
        return None

    def rows(name: str):
        path = csv_dir / name
        if not path.is_file():
            return
        with path.open(encoding="utf-8", newline="") as f:
            yield from csv.DictReader(f)

    pockets = {r["id"]: r["identifier"] for r in rows("item_pockets.csv")}
    categories = {r["id"]: (r["identifier"], pockets.get(r["pocket_id"])) for r in rows("item_categories.csv")}
    items: dict[str, Item] = {}
    identifiers: dict[str, str] = {}
    by_id: dict[str, str] = {}
    for r in rows("items.csv"):
        ident = r["identifier"]
        key = catalog_name(ident)
        identifiers[ident] = key
        by_id[r["id"]] = ident
        if key not in items:  # bike--green and bike--yellow are one item
            category, pocket = categories.get(r["category_id"], (None, None))
            items[key] = Item(key, int(r["id"]), category, pocket)
    game_index_8 = {int(r["game_index"]): by_id[r["item_id"]] for r in rows("item_game_indices.csv")
                    if r["generation_id"] == "8" and r["item_id"] in by_id}

    covered = {_ps_id(k) for k in items}
    for name in _showdown_items(shared_dir):
        key = ps_slug(name)
        if _ps_id(key) in covered or key in items:
            continue
        items[key] = Item(key, None, None, None, alias_of=ALIASES.get(key))
    # An alias of an item that isn't there (an old CSV) is a plain key.
    for key, item in items.items():
        if item.alias_of and item.alias_of not in items:
            items[key] = Item(key, None, None, None)
    discs = _add_machines(items, load_machines(shared_dir))
    return Items(items, identifiers, game_index_8, discs)


def _add_machines(items: dict[str, Item], machines: dict) -> dict[tuple[str, str], tuple[str, ...]]:
    """Add each game's machine key (with its item's id, category and pocket)
    and return the disc → keys map. Items the CSVs don't have are skipped."""
    discs: dict[tuple[str, str], list[str]] = {}
    for name, entry in machines.get("items", {}).items():
        parent = items.get(name)
        if parent is None:
            continue
        kind = entry["kind"]
        for m in entry["machines"]:
            key = machine_key(name, m["version_group"])
            items[key] = Item(key, parent.item_id, parent.category, parent.pocket)
            discs.setdefault((kind, m["type"]), []).append(key)
            if m["version_group"] == entry["default"]:
                discs[(kind, m["type"])].append(name)
    return {k: tuple(sorted(v)) for k, v in discs.items()}


def _showdown_items(shared_dir: Path | None) -> list[str]:
    if shared_dir is None:
        return []
    try:
        raw = json.loads((shared_dir / PS_ITEMS_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return [v.get("name", k) for k, v in raw.items()]


# ── misc ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class MiscEntry:
    key: str  # '<category>/<name>'
    category: str
    name: str  # English name
    data: dict  # the misc.json entry


@dataclass(frozen=True)
class MiscFile:
    key: str
    variant: str  # misc.json's variant: 'gen-8', 'home', 'legends-arceus', …
    shadow: bool  # a '--shadow' copy (special attributes)


@dataclass
class Misc:
    entries: dict[str, MiscEntry]
    files: dict[str, MiscFile]  # path under misc/ → what it shows

    def is_key(self, key: str) -> bool:
        return key in self.entries


def _misc_name(path: str) -> str:
    stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    stem = stem.removesuffix("--shadow")
    return re.sub(r"-gen\d+$", "", stem)


def load_misc(path: Path, extra: Path = MISC_EXTRA) -> Misc | None:
    """Misc keys from PokeSprite's ``data/misc.json`` plus ``misc_extra.json``;
    None without misc.json."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    entries: dict[str, MiscEntry] = {}
    files: dict[str, MiscFile] = {}
    for category_raw, items in raw.items():
        category = MISC_CATEGORIES.get(category_raw, category_raw)
        for entry in items:
            variants = [(v, f) for v, fs in entry.get("files", {}).items()
                        for f in (fs if isinstance(fs, list) else [fs])]
            if not variants:
                continue
            key = f"{category}/{_misc_name(variants[0][1])}"
            name = (entry.get("name") or {}).get("eng") or key
            if key in entries:  # misc.json never repeats a name today; stay unique if it does
                n = 2
                while f"{key}-{n}" in entries:
                    n += 1
                key = f"{key}-{n}"
            entries[key] = MiscEntry(key, category, name, entry)
            for variant, f in variants:
                files[f] = MiscFile(key, variant, f.rsplit(".", 1)[0].endswith("--shadow"))
    _add_extra(entries, extra)
    return Misc(entries, files)


def _add_extra(entries: dict[str, MiscEntry], path: Path) -> None:
    """Entries ``misc_extra.json`` adds (#490): keys with no PokeSprite file,
    for custom art. One misc.json already has keeps misc.json's."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    for category_raw, items in raw.items():
        if category_raw.startswith("_"):
            continue
        category = MISC_CATEGORIES.get(category_raw, category_raw)
        for entry in items:
            data = {k: v for k, v in entry.items() if k != "key"}
            key = f"{category}/{entry['key']}"
            name = (data.get("name") or {}).get("eng") or key
            entries.setdefault(key, MiscEntry(key, category, name, data))
