"""Item and misc matchers: a file under an item or misc folder → its key
(#411, #416). Called by the Pokémon matchers of the same source
(app/index/matchers.py) for the folders they don't own.

Styles: ``''`` is an item's plain icon; a ``--<variant>`` in a file name, a
folder of another look, an older game's copy and PokeSprite's outlined set
add a part, joined with ``/`` (``outline``, ``bag``, ``outline/bag``,
``dream-world``, ``gen5``, ``gen7``). So a rule asking for the plain icon
(``style: ''``) only ever gets the plain icon. A Z-Crystal's ``--held`` icon
is its plain icon, as the backend catalog shows it.

Machine discs (#523): PokeSprite's ``items/{tm,tr,hm}/<type>.png`` are the
plain icon of every machine key of that kind and type (``Items.disc_keys``).
PokéAPI's ``tm-<type>`` / ``hm-<type>`` are style ``disc`` (``disc/gen5`` in
its gen5 folder), apart from ``tm-normal`` / ``hm-normal``, the ``generic``
disc PokéAPI's API shows for every TM / HM.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

from app.index.items import Items, Misc

ITEM, MISC = "item", "misc"

# PokéAPI sprites/items/ folders: gen → the gen tag, others → a style.
_PA_GEN_FOLDERS = {"gen3": 3, "gen5": 5, "gen8": 8, "gen9": 9}
_PA_STYLE_FOLDERS = ("dream-world", "berries", "underground")

ITEM_EXTRAS: dict[str, str] = {
    "unknown": "placeholder (no item)",
    "unknown-item": "placeholder (no item)",
    "data-card": "generic Data Card (each card is its own item)",
    "itemfinder": "Itemfinder: a Gen 3 key item PokéAPI has no item for",
    "dynamax-crystal": "generic Dynamax Crystal (each crystal is its own item)",
    "exp-points": "Rotom Power icon, not an item",
}

# PokéAPI file names spelled wrong upstream → the right one.
PA_STEM_ALIASES: dict[str, str] = {
    "xtranceiver--red": "xtransceiver--red",
    "xtranceiver--yellow": "xtransceiver--yellow",
}

_ROTATED = re.compile(r".+-(90|180|270)$")
_UNDERGROUND = re.compile(r"(blue|green|pale|prism|red)-sphere(-big)?|rock-[a-z]+(-big)?")
_DISC = re.compile(r"(tm|hm)-([a-z]+)")
TYPES = frozenset({"normal", "fighting", "flying", "poison", "ground", "rock", "bug", "ghost", "steel",
                   "fire", "water", "grass", "electric", "psychic", "ice", "dragon", "dark", "fairy"})
_GEN_SUFFIX = re.compile(r"(.+)-gen(\d)$")

# PokeSprite category → the word PokéAPI puts after the name
# (ball/master → master-ball). Others name the item in full.
_PS_CATEGORY_WORDS = {"ball": "ball", "berry": "berry", "apricorn": "apricorn", "mulch": "mulch",
                      "incense": "incense", "gem": "gem", "fossil": "fossil", "plate": "plate",
                      "memory": "memory", "mint": "mint", "petal": "petal", "scarf": "scarf",
                      "flute": "flute", "shard": "shard", "mail": "mail", "exp-candy": "candy"}


def _style(*parts: str) -> str:
    return "/".join(p for p in parts if p)


def _variant(stem: str) -> tuple[str, str]:
    """``bike--green`` → (``bike``, ``green``); ``--held`` is the plain icon."""
    base, sep, variant = stem.partition("--")
    if not sep:
        return stem, ""
    return base, "" if variant == "held" else variant


def _match(kind: str, **kw):
    from app.index.matchers import Match  # matchers imports this module
    return Match(kind, **kw)


def _item_keys(items: Items, stem: str) -> tuple[tuple[str, ...], str]:
    """The keys and variant style a file name stands for, by the shared
    rules: an identifier, ``<key>--<variant>``, ``<key>-<variant>``, a
    spelling without separators. ((), '') when none applies."""
    if stem in items.identifiers:
        key = items.identifiers[stem]
        return (key,), _variant(stem)[1] if stem != key else ""
    base, variant = _variant(stem)
    if base in items.items:
        return (base,), variant
    spelled = items.by_spelling(base)
    if spelled:
        return (spelled,), variant
    head, _, tail = base.rpartition("-")
    while head:  # <key>-<variant>: bicycle-yellow, secret-key-kanto
        if head in items.items:
            return (head,), _style(base[len(head) + 1:], variant)
        head, _, _ = head.rpartition("-")
    return (), ""


class PokeApiItemMatcher:
    """PokeAPI/sprites ``sprites/items/[<folder>/]<identifier>.png``."""

    def __init__(self, items: Items | None):
        self.items = items

    def match(self, dirs: list[str], stem: str):
        folder = dirs[0] if dirs else ""
        gen = _PA_GEN_FOLDERS.get(folder)
        # A gen folder is a style too, so a rule for the plain icon (style
        # '') never takes gen5/leftovers.png over leftovers.png.
        style = folder if folder in _PA_STYLE_FOLDERS or gen else ""
        m = _match(ITEM, gen=gen, style=style, domain=ITEM)
        if self.items is None:
            return replace(m, reason="no item names yet: import pokeapi-data")
        stem = PA_STEM_ALIASES.get(stem, stem)
        if stem in ITEM_EXTRAS:
            return replace(m, reason=ITEM_EXTRAS[stem], known=True)
        disc = _DISC.fullmatch(stem)
        if disc and disc.group(2) in TYPES:  # not tm-case, the TM Case key item
            kind, type_ = disc.groups()
            if not folder and type_ == "normal":
                # The disc PokéAPI's API shows for every TM / HM.
                return replace(m, keys=self.items.machines(kind), style="generic")
            keys = self.items.disc_keys(kind, type_)
            if not keys:
                return replace(m, reason=f"{kind.upper()} disc in a type no {kind.upper()} has", known=True)
            return replace(m, keys=keys, style=_style("disc", style))
        if folder == "underground" and (_ROTATED.fullmatch(stem) or _UNDERGROUND.fullmatch(stem)):
            return replace(m, reason="Underground rock, sphere or rotated copy, not an item", known=True)
        keys, variant = _item_keys(self.items, stem)
        if not keys:
            return replace(m, reason=f"no item named {stem!r}", guess=self._guess(stem))
        return replace(m, keys=keys, style=_style(style, variant))

    def _guess(self, stem: str) -> str | None:
        return _guess(self.items, stem)


def _guess(items: Items, stem: str) -> str | None:
    import difflib
    hits = difflib.get_close_matches(stem, list(items.items), n=1, cutoff=0.75)
    return hits[0] if hits else None


class PokeSpriteItemMatcher:
    """PokeSprite ``items[-outline]/<category>/<name>.png``. ``data/item-map.json``
    numbers files by Gen 8 game index, which PokéAPI's
    ``item_game_indices.csv`` turns into items; files it doesn't number are
    matched by name."""

    def __init__(self, items: Items | None, root: Path):
        self.items = items
        self.by_path: dict[str, list[int]] = {}
        try:
            raw = json.loads((root / "data" / "item-map.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {}
        for code, path in raw.items():
            if code.startswith("item_") and code[5:].isdigit():
                self.by_path.setdefault(path, []).append(int(code[5:]))
        # Items the map gives a file: another file found only by its name is
        # an alternate (King's Rock under evo-item/ and hold-item/).
        self.mapped = {self._key(ident) for ident in self._identifiers(path for path in self.by_path)}

    def _identifiers(self, paths):
        if self.items is None:
            return []
        return [ident for path in paths for i in self.by_path.get(path, [])
                if (ident := self.items.game_index_8.get(i)) in self.items.identifiers]

    def _key(self, identifier: str) -> str:
        return self.items.identifiers[identifier]

    def match(self, dirs: list[str], stem: str):
        outline = dirs[0] == "items-outline"
        category = dirs[1] if len(dirs) > 1 else ""
        # Wonder Launcher (Battle Royal) icons are their own look of items
        # the bag has too: a style, never the plain icon.
        m = _match(ITEM, style=_style("outline" if outline else "",
                                      "wonder-launcher" if category == "wonder-launcher" else ""), domain=ITEM)
        if len(dirs) != 2:
            return replace(m, reason="item icon outside items/<category>/")
        if self.items is None:
            return replace(m, reason="no item names yet: import pokeapi-data")
        if category in ("tm", "tr", "hm"):
            keys = self.items.disc_keys(category, stem)
            if not keys:
                return replace(m, reason=f"{category.upper()} disc in a type no {category.upper()} has", known=True)
            return replace(m, keys=keys)
        name, gen = stem, None
        if hit := _GEN_SUFFIX.fullmatch(stem):
            name, gen = hit.group(1), int(hit.group(2))
        m = replace(m, gen=gen, style=_style(m.style, f"gen{gen}" if gen else ""))
        if name in ITEM_EXTRAS:
            return replace(m, reason=ITEM_EXTRAS[name], known=True)
        base, variant = _variant(name)
        idents = self._identifiers([f"{category}/{stem}"])
        keys = tuple(dict.fromkeys(self._key(i) for i in idents))
        if keys:  # mints: one icon per stat, the same for four natures
            variant = ""
            if len(keys) == 1:
                # The variant the file name says, when it names the item
                # (leaf-letter-eevee: the map and PokéAPI swap the two
                # letters' game indices; dropped-item: the plain icon), else
                # the identifier's.
                named, named_variant = _item_keys(self.items, name)
                ident = idents[0]
                # rotom-bike--water-mode is its own item: no variant.
                own = "" if self._key(ident) == ident else _variant(ident)[1]
                variant = named_variant if named == keys else own
            return replace(m, keys=keys, style=_style(m.style, variant))
        word = _PS_CATEGORY_WORDS.get(category)
        if word and (base == word or base.endswith(f"-{word}")):
            word = None  # mail/air-mail is already air-mail
        for candidate in ([f"{base}-{word}"] if word else []) + [name]:
            found, found_variant = _item_keys(self.items, candidate)
            if found:
                # The full name's own reading decides its variant; the
                # <name>-<word> guess keeps the name's (ball/cherish--x).
                extra = found_variant if candidate == name else found_variant or variant
                # Only where it would pass for the plain icon the map names
                # (a Wonder Launcher icon has its own style already).
                alt = ("alt" if not extra and gen is None and category != "wonder-launcher"
                       and any(k in self.mapped for k in found) else "")
                return replace(m, keys=found, style=_style(m.style, extra, alt))
        return replace(m, reason=f"no item named {name!r} (category {category})",
                       guess=_guess(self.items, f"{base}-{word}" if word else base))


class PokeSpriteMiscMatcher:
    """PokeSprite ``misc/…``: every file ``data/misc.json`` lists."""

    def __init__(self, misc: Misc | None):
        self.misc = misc

    def match(self, rel: str):
        m = _match(MISC, domain=MISC)
        if self.misc is None:
            return replace(m, reason="no misc names yet: import pokesprite (data/misc.json)")
        f = self.misc.files.get(rel)
        if f is None:
            return replace(m, reason=f"misc/{rel} isn't in data/misc.json")
        gen = int(f.variant[4:]) if f.variant.startswith("gen-") and f.variant[4:].isdigit() else None
        return replace(m, keys=(f.key,), gen=gen, style=_style(f.variant, "shadow" if f.shadow else ""))


# ── custom ──────────────────────────────────────────────────────────────────

_CUSTOM_NAME = re.compile(r"^sprite(?:--(?P<style>[a-z0-9-]+))?\.(?:png|gif|webp)$")


def parse_custom_name(name: str) -> str | None:
    """An item or misc custom file's name → its style label ('' for none),
    or None for a name it can't read. The only name is
    ``sprite[--<label>].png|gif|webp``."""
    hit = _CUSTOM_NAME.match(name)
    return None if hit is None else (hit["style"] or "")


def match_custom(path: str, items: Items | None, misc: Misc | None):
    """custom ``items/<key>/sprite…`` or ``misc/<category>/<name>/sprite…``;
    None for a path outside both."""
    parts = path.split("/")
    if parts[0] == "items" and len(parts) == 3:
        domain, key, name = ITEM, parts[1], parts[2]
        known = items.is_key(key) if items else False
        key = items.canonical(key) if items and known else key
    elif parts[0] == "misc" and len(parts) == 4:
        domain, key, name = MISC, f"{parts[1]}/{parts[2]}", parts[3]
        known = misc.is_key(key) if misc else False
    else:
        return None
    style = parse_custom_name(name)
    m = _match(domain, domain=domain, style=style or "")
    if style is None:
        return replace(m, reason=f"can't read the file name {name!r}: sprite[--label].png|gif|webp", guess=key)
    if not known:
        return replace(m, reason=f"{key!r} is not an {'item' if domain == ITEM else 'misc'} name")
    return replace(m, keys=(key,))
