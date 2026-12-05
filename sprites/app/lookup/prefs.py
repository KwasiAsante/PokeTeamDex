"""Sprite preferences: which indexed file fills each SpriteUrlsFull field (#357).

A **slot** is one kind of picture: ``artwork``, ``home``, ``battle_front`` or
``icon``. Each of the 16 ``SpriteUrlsFull`` fields is a slot plus shiny and
female (``home_female_shiny`` = slot ``home``, shiny, female).

**Rules** are an ordered list of candidates per **target** and **scope**.
A target is a slot (every field of it) or one field, which takes precedence
(``icon_shiny`` has its own list, the other icon fields share ``icon``'s).
Scopes: ``any``
(every gen), ``none`` (no gen asked, the Pokédex) or ``1``–``9``. A request
for gen N uses the ``N`` list, else ``any``; no gen uses ``none``, else
``any``. The first candidate that has a file for the Pokémon wins. A
candidate filters the index by source and optionally kind, gen, game and
style (a filter left out matches anything; ``""`` matches an empty value),
optionally only ``for`` Pokémon (varieties) or form entries, optionally
looking at the files ``of`` the species' default Pokémon instead of the
key's own (a form that looks the same as it, like Mimikyu-Totem or
Scatterbug's patterns, has no icon of its own), or ``use``s another
field's answer, or answers the ``same_as`` the key's non-Totem counterpart
(Mimikyu-Totem-Busted → Mimikyu-Busted, with that key's own rules; does
nothing for a key that isn't a Totem). With ``distinct``, a file that is a
byte-for-byte copy of one of the species' default Pokémon's files is
skipped: Sword/Shield reused the base icon for Urshifu-Rapid-Strike and
Mimikyu-Busted, so PokéAPI's icons for them show the wrong look (``icon_shiny`` falls back to
``game_front_shiny``). ``authoritative`` stops the search when the source
has the Pokémon at all, even if not in the wanted shiny/female variant: the
box-icon map's female icons are the only ones used for the Pokémon it
covers (#334).

A Pokémon can have its own rules for a target (replacing the global list) and
**pins**: an exact file for one field, optionally for one gen only.

The index database (``pref_rule``, ``pref_pin``) is the source of truth, so
the admin UI (#359) can edit it. ``sprites/preferences.yaml`` in the repo is
the reviewable snapshot: loaded into an empty database on first use, and
re-exported after edits.

**Items and misc** (#411) have their own sections, ``items:`` and ``misc:``,
each with global ``rules`` and per-key ``keys`` (own rules and pins). One
field, ``sprite``, and one scope, ``any``. An item rule's target is
``sprite``; a misc rule's is its category (``ribbon``, ``origin-mark``: each
category orders its variants differently), and a misc key's own rule is
``sprite``. A candidate filters by ``source``, ``kind``, ``gen``, ``game``
and ``style`` only. A document without a section leaves that domain's stored
preferences alone (an older export, an admin edit to the Pokémon's); one
with it replaces them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.index.db import aliases
from app.index.items import MISC_CATEGORIES

SLOTS = ("artwork", "home", "battle_front", "icon")
SCOPES = ("any", "none") + tuple(str(g) for g in range(1, 10))

# SpriteUrlsFull field → (slot, shiny, female). Same names and order as
# backend/app/schemas/pokemon_resolved.py.
FIELDS: dict[str, tuple[str, bool, bool]] = {}
for _prefix, _slot in (("official_artwork", "artwork"), ("home", "home"),
                       ("game_front", "battle_front"), ("icon", "icon")):
    FIELDS[_prefix] = (_slot, False, False)
    FIELDS[f"{_prefix}_shiny"] = (_slot, True, False)
    FIELDS[f"{_prefix}_female"] = (_slot, False, True)
    FIELDS[f"{_prefix}_female_shiny"] = (_slot, True, True)

# Items and misc (#411): their one field, and their rule targets.
ITEM, MISC = "item", "misc"
SPRITE = "sprite"
DOMAIN_TARGETS = {ITEM: (SPRITE,), MISC: tuple(dict.fromkeys(MISC_CATEGORIES.values()))}
_DOMAIN_CANDIDATE_KEYS = {"source", "kind", "gen", "game", "style"}

# The YAML seed shipped with the code: sprites/preferences.yaml.
DEFAULT_YAML = Path(__file__).resolve().parents[2] / "preferences.yaml"


class PreferenceError(ValueError):
    """Preferences that can't be loaded; nothing is changed."""


@dataclass(frozen=True)
class Candidate:
    source: str | None = None
    kind: str | None = None  # default: the slot
    gen: int | None = None
    game: str | None = None
    style: str | None = None
    use: str | None = None  # another field's answer instead of a file
    applies_to: str | None = None  # None: every key; "pokemon" or "forms" only
    of: str | None = None  # None: the key's own files; "species": its species' default Pokémon's
    same_as: str | None = None  # "non-totem": the counterpart's answer for the field
    distinct: bool = False  # skip copies of the species' default Pokémon's files
    authoritative: bool = False

    def to_yaml(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name in ("use", "same_as", "source", "kind", "gen", "game", "style"):
            value = getattr(self, name)
            if value is not None:
                out[name] = value
        if self.applies_to:
            out["for"] = self.applies_to
        if self.of:
            out["of"] = self.of
        if self.distinct:
            out["distinct"] = True
        if self.authoritative:
            out["authoritative"] = True
        return out


@dataclass(frozen=True)
class Pin:
    field: str
    source: str
    path: str
    gen: int = 0  # 0 = every gen
    note: str = ""


@dataclass
class DomainPrefs:
    """An item or misc section: global rules, and each key's own rules and pins.
    One field (``sprite``), one scope (``any``)."""

    # target (items: sprite; misc: a category) → scope → candidates
    rules: dict[str, dict[str, list[Candidate]]] = field(default_factory=dict)
    # key → sprite → scope → candidates (replaces the global list)
    own_rules: dict[str, dict[str, dict[str, list[Candidate]]]] = field(default_factory=dict)
    pins: dict[str, list[Pin]] = field(default_factory=dict)

    def candidates(self, key: str, target: str) -> tuple[str, list[Candidate]]:
        """The key's own list, else the global one for ``target`` (``sprite``
        for an item, the category for misc), and its label."""
        own = self.own_rules.get(key, {}).get(SPRITE, {}).get("any")
        if own is not None:
            return f"{key}: {SPRITE}.any", own
        return f"{target}.any", self.rules.get(target, {}).get("any", [])

    def pin(self, key: str) -> Pin | None:
        return next((p for p in self.pins.get(key, []) if p.field == SPRITE), None)


@dataclass
class Preferences:
    # target (slot or field) → scope → candidates
    rules: dict[str, dict[str, list[Candidate]]] = field(default_factory=dict)
    # Pokémon key → target → scope → candidates (replaces the global list)
    pokemon_rules: dict[str, dict[str, dict[str, list[Candidate]]]] = field(default_factory=dict)
    pins: dict[str, list[Pin]] = field(default_factory=dict)
    # None: the document had no such section (saving leaves the stored ones).
    items: DomainPrefs | None = None
    misc: DomainPrefs | None = None

    def domain(self, name: str) -> DomainPrefs | None:
        return self.items if name == ITEM else self.misc

    def candidates(self, key: str, field_name: str, gen: int | None) -> tuple[str, list[Candidate]]:
        """The candidate list for one field, and where it came from
        (``icon_shiny.any``, ``xerneas: home.any``). Most specific first:
        the Pokémon's own rules before the global ones, a field before its
        slot, the gen's scope before ``any``."""
        slot = FIELDS[field_name][0]
        scopes = (str(gen) if gen else "none", "any")
        for owner, table in ((key, self.pokemon_rules.get(key, {})), ("", self.rules)):
            for target in (field_name, slot):
                by_scope = table.get(target, {})
                for scope in scopes:
                    if scope in by_scope:
                        label = f"{target}.{scope}"
                        return (f"{owner}: {label}" if owner else label), by_scope[scope]
        return "", []

    def pin(self, key: str, field_name: str, gen: int | None) -> Pin | None:
        best = None
        for p in self.pins.get(key, []):
            if p.field == field_name and p.gen in (0, gen or 0):
                if best is None or p.gen:  # a gen-specific pin beats an every-gen one
                    best = p
        return best


# ── YAML ────────────────────────────────────────────────────────────────────


def _candidate(raw: Any, where: str) -> Candidate:
    if not isinstance(raw, dict):
        raise PreferenceError(f"{where}: a candidate must be a mapping, got {raw!r}")
    unknown = set(raw) - {"source", "kind", "gen", "game", "style", "use", "same_as", "for", "of",
                          "distinct", "authoritative"}
    if unknown:
        raise PreferenceError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
    if sum(k in raw for k in ("source", "use", "same_as")) != 1:
        raise PreferenceError(f"{where}: a candidate needs exactly one of 'source', 'use' or 'same_as'")
    if "same_as" in raw and raw["same_as"] != "non-totem":
        raise PreferenceError(f"{where}: 'same_as' must be 'non-totem'")
    if "use" in raw and raw["use"] not in FIELDS:
        raise PreferenceError(f"{where}: 'use: {raw['use']}' is not a SpriteUrlsFull field")
    for name in ("game", "style", "kind", "source"):
        if name in raw and raw[name] is not None and not isinstance(raw[name], str):
            raise PreferenceError(f"{where}: {name} must be text")
    if "gen" in raw and not (isinstance(raw["gen"], int) and 1 <= raw["gen"] <= 9):
        raise PreferenceError(f"{where}: gen must be 1-9")
    if raw.get("for") not in (None, "pokemon", "forms"):
        raise PreferenceError(f"{where}: 'for' must be 'pokemon' or 'forms'")
    if raw.get("of") not in (None, "species"):
        raise PreferenceError(f"{where}: 'of' must be 'species'")
    return Candidate(source=raw.get("source"), kind=raw.get("kind"), gen=raw.get("gen"),
                     game=raw.get("game"), style=raw.get("style"), use=raw.get("use"),
                     applies_to=raw.get("for"), of=raw.get("of"), same_as=raw.get("same_as"),
                     distinct=bool(raw.get("distinct", False)),
                     authoritative=bool(raw.get("authoritative", False)))


def _rule_table(raw: Any, where: str) -> dict[str, dict[str, list[Candidate]]]:
    if not isinstance(raw, dict):
        raise PreferenceError(f"{where}: expected target → scope → candidates")
    out: dict[str, dict[str, list[Candidate]]] = {}
    for slot, scopes in raw.items():
        if slot not in SLOTS and slot not in FIELDS:
            raise PreferenceError(f"{where}: unknown target {slot!r}: a slot ({', '.join(SLOTS)})"
                                  " or a SpriteUrlsFull field")
        if not isinstance(scopes, dict):
            raise PreferenceError(f"{where}.{slot}: expected scope → candidates")
        for scope, cands in scopes.items():
            scope = str(scope)
            if scope not in SCOPES:
                raise PreferenceError(f"{where}.{slot}: unknown scope {scope!r} (any, none or 1-9)")
            if not isinstance(cands, list):
                raise PreferenceError(f"{where}.{slot}.{scope}: expected a list of candidates")
            out.setdefault(slot, {})[scope] = [
                _candidate(c, f"{where}.{slot}.{scope}[{i}]") for i, c in enumerate(cands)]
    return out


def parse_candidates(raw: Any, where: str = "candidates") -> list[Candidate]:
    """A list of candidates as JSON/YAML (the admin API's request body)."""
    if not isinstance(raw, list):
        raise PreferenceError(f"{where}: expected a list of candidates")
    return [_candidate(c, f"{where}[{i}]") for i, c in enumerate(raw)]


def parse_pin(raw: Any, where: str = "pin") -> Pin:
    if not isinstance(raw, dict) or set(raw) - {"field", "gen", "source", "path", "note"}:
        raise PreferenceError(f"{where}: expected field, source, path and optional gen, note")
    if raw.get("field") not in FIELDS:
        raise PreferenceError(f"{where}: {raw.get('field')!r} is not a SpriteUrlsFull field")
    if not raw.get("source") or not raw.get("path"):
        raise PreferenceError(f"{where}: source and path are required")
    gen = raw.get("gen", 0)
    if not (isinstance(gen, int) and 0 <= gen <= 9):
        raise PreferenceError(f"{where}: gen must be 1-9 (or left out for every gen)")
    return Pin(field=raw["field"], source=raw["source"], path=raw["path"], gen=gen,
               note=str(raw.get("note", "")))


def _domain_candidate(raw: Any, where: str) -> Candidate:
    if isinstance(raw, dict) and set(raw) - _DOMAIN_CANDIDATE_KEYS:
        raise PreferenceError(f"{where}: unknown key(s) {', '.join(sorted(set(raw) - _DOMAIN_CANDIDATE_KEYS))}"
                              f" (an item or misc candidate takes {', '.join(sorted(_DOMAIN_CANDIDATE_KEYS))})")
    if isinstance(raw, dict) and "source" not in raw:
        raise PreferenceError(f"{where}: a candidate needs 'source'")
    return _candidate(raw, where)


def _domain_rules(raw: Any, targets: tuple[str, ...], where: str) -> dict[str, dict[str, list[Candidate]]]:
    if not isinstance(raw, dict):
        raise PreferenceError(f"{where}: expected target → scope → candidates")
    out: dict[str, dict[str, list[Candidate]]] = {}
    for target, scopes in raw.items():
        if target not in targets:
            raise PreferenceError(f"{where}: unknown target {target!r} ({', '.join(targets)})")
        if not isinstance(scopes, dict) or set(map(str, scopes)) - {"any"}:
            raise PreferenceError(f"{where}.{target}: expected 'any' → candidates (the only scope)")
        cands = scopes.get("any")
        if not isinstance(cands, list):
            raise PreferenceError(f"{where}.{target}.any: expected a list of candidates")
        out[target] = {"any": [_domain_candidate(c, f"{where}.{target}.any[{i}]") for i, c in enumerate(cands)]}
    return out


def parse_domain_candidates(raw: Any, where: str = "candidates") -> list[Candidate]:
    """An item or misc candidate list as JSON (the admin API's request body)."""
    if not isinstance(raw, list):
        raise PreferenceError(f"{where}: expected a list of candidates")
    return [_domain_candidate(c, f"{where}[{i}]") for i, c in enumerate(raw)]


def parse_domain_pin(raw: Any, where: str = "pin") -> Pin:
    """An item or misc pin: ``{source, path[, note]}`` (``field: sprite`` may
    be given; there is no other field and no gen)."""
    if not isinstance(raw, dict) or set(raw) - {"field", "source", "path", "note"}:
        raise PreferenceError(f"{where}: expected source, path and optional note")
    if raw.get("field", SPRITE) != SPRITE:
        raise PreferenceError(f"{where}: the only field is 'sprite'")
    if not raw.get("source") or not raw.get("path"):
        raise PreferenceError(f"{where}: source and path are required")
    return Pin(field=SPRITE, source=raw["source"], path=raw["path"], note=str(raw.get("note", "")))


def _domain_from_doc(raw: Any, domain: str, where: str) -> DomainPrefs:
    if not isinstance(raw, dict) or set(raw) - {"rules", "keys"}:
        raise PreferenceError(f"{where}: expected 'rules' and/or 'keys'")
    out = DomainPrefs(rules=_domain_rules(raw.get("rules") or {}, DOMAIN_TARGETS[domain], f"{where}.rules"))
    keys = raw.get("keys") or {}
    if not isinstance(keys, dict):
        raise PreferenceError(f"{where}.keys: expected key → rules and/or pins")
    for key, entry in keys.items():
        here = f"{where}.keys.{key}"
        if not isinstance(entry, dict) or set(entry) - {"rules", "pins"}:
            raise PreferenceError(f"{here}: expected 'rules' and/or 'pins'")
        if entry.get("rules"):
            out.own_rules[str(key)] = _domain_rules(entry["rules"], (SPRITE,), f"{here}.rules")
        pins = [parse_domain_pin(p, f"{here}.pins[{i}]") for i, p in enumerate(entry.get("pins") or [])]
        if len(pins) > 1:
            raise PreferenceError(f"{here}.pins: one pin per key (the only field is 'sprite')")
        if pins:
            out.pins[str(key)] = pins
    return out


def from_yaml(text: str) -> Preferences:
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise PreferenceError(f"invalid YAML: {exc}") from None
    return from_doc(raw)


def from_doc(raw: Any) -> Preferences:
    """Preferences from the YAML document's structure (also the admin API's JSON)."""
    if not isinstance(raw, dict):
        raise PreferenceError("preferences must be a mapping")
    unknown = set(raw) - {"version", "rules", "pokemon", "items", "misc"}
    if unknown:
        raise PreferenceError(f"unknown top-level key(s): {', '.join(sorted(unknown))}")
    if raw.get("version", 1) != 1:
        raise PreferenceError(f"unsupported preferences version {raw.get('version')!r}")
    prefs = Preferences(rules=_rule_table(raw.get("rules") or {}, "rules"))
    for key, entry in (raw.get("pokemon") or {}).items():
        where = f"pokemon.{key}"
        if not isinstance(entry, dict) or set(entry) - {"rules", "pins"}:
            raise PreferenceError(f"{where}: expected 'rules' and/or 'pins'")
        if entry.get("rules"):
            prefs.pokemon_rules[key] = _rule_table(entry["rules"], f"{where}.rules")
        pins = [parse_pin(p, f"{where}.pins[{i}]") for i, p in enumerate(entry.get("pins") or [])]
        if pins:
            prefs.pins[key] = pins
    if "items" in raw:
        prefs.items = _domain_from_doc(raw["items"] or {}, ITEM, "items")
    if "misc" in raw:
        prefs.misc = _domain_from_doc(raw["misc"] or {}, MISC, "misc")
    return prefs


def _scopes_yaml(by_scope: dict[str, list[Candidate]]) -> dict[Any, list]:
    order = {s: i for i, s in enumerate(SCOPES)}
    return {(int(s) if s.isdigit() else s): [c.to_yaml() for c in cands]
            for s, cands in sorted(by_scope.items(), key=lambda kv: order[kv[0]])}


TARGETS = SLOTS + tuple(FIELDS)


def to_yaml(prefs: Preferences, header: str = "") -> str:
    body = yaml.safe_dump(to_doc(prefs), sort_keys=False, allow_unicode=True,
                          default_flow_style=None, width=120)
    return header + body


def to_doc(prefs: Preferences) -> dict[str, Any]:
    """The YAML document's structure, also returned as JSON by the admin API."""
    doc: dict[str, Any] = {"version": 1, "rules": {
        t: _scopes_yaml(prefs.rules[t]) for t in TARGETS if t in prefs.rules}}
    pokemon: dict[str, Any] = {}
    for key in sorted(set(prefs.pokemon_rules) | set(prefs.pins)):
        entry: dict[str, Any] = {}
        if key in prefs.pokemon_rules:
            own = prefs.pokemon_rules[key]
            entry["rules"] = {t: _scopes_yaml(own[t]) for t in TARGETS if t in own}
        if key in prefs.pins:
            entry["pins"] = [
                {"field": p.field, **({"gen": p.gen} if p.gen else {}), "source": p.source,
                 "path": p.path, **({"note": p.note} if p.note else {})}
                for p in sorted(prefs.pins[key], key=lambda p: (list(FIELDS).index(p.field), p.gen))]
        pokemon[key] = entry
    if pokemon:
        doc["pokemon"] = pokemon
    for name, section in (("items", prefs.items), ("misc", prefs.misc)):
        if section is not None:
            doc[name] = _domain_doc(section, DOMAIN_TARGETS[ITEM if name == "items" else MISC])
    return doc


def _domain_doc(section: DomainPrefs, targets: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {"rules": {t: _scopes_yaml(section.rules[t]) for t in targets if t in section.rules}}
    keys: dict[str, Any] = {}
    for key in sorted(set(section.own_rules) | set(section.pins)):
        entry: dict[str, Any] = {}
        if key in section.own_rules:
            entry["rules"] = {SPRITE: _scopes_yaml(section.own_rules[key][SPRITE])}
        if key in section.pins:
            entry["pins"] = [{"source": p.source, "path": p.path, **({"note": p.note} if p.note else {})}
                             for p in section.pins[key]]
        keys[key] = entry
    if keys:
        out["keys"] = keys
    return out


# ── database ────────────────────────────────────────────────────────────────


def canonicalize(prefs: Preferences, aliases: dict[str, str]) -> Preferences:
    """Move rules and pins set on an alias (``unown-a``) to its Pokémon
    (``unown``), the key the backend asks for (#390). The Pokémon's own pin
    for a field and gen, or own rule for a target and scope, wins."""
    for alias, base in aliases.items():
        own_rules = prefs.pokemon_rules.pop(alias, None)
        if own_rules:
            into = prefs.pokemon_rules.setdefault(base, {})
            for target, scopes in own_rules.items():
                for scope, cands in scopes.items():
                    into.setdefault(target, {}).setdefault(scope, cands)
        own_pins = prefs.pins.pop(alias, None)
        if own_pins:
            into_pins = prefs.pins.setdefault(base, [])
            taken = {(p.field, p.gen) for p in into_pins}
            into_pins.extend(p for p in own_pins if (p.field, p.gen) not in taken)
    return prefs


def item_aliases(conn: sqlite3.Connection) -> dict[str, str]:
    """Old item name → the item it names (``leek`` → ``stick``, #416)."""
    return dict(conn.execute("SELECT key, alias_of FROM item_key WHERE alias_of IS NOT NULL").fetchall())


def canonicalize_all(conn: sqlite3.Connection, prefs: Preferences) -> Preferences:
    """``canonicalize`` for the Pokémon, and old item names to their items
    (what ``save`` stores; for a preview of a document, #418)."""
    if prefs.items is not None:
        _canonicalize_domain(prefs.items, item_aliases(conn))
    return canonicalize(prefs, aliases(conn))


def _canonicalize_domain(section: DomainPrefs, aliases: dict[str, str]) -> DomainPrefs:
    """Move an alias's own rules and pin to its item; the item's own win."""
    for alias, base in aliases.items():
        own = section.own_rules.pop(alias, None)
        if own is not None:
            section.own_rules.setdefault(base, own)
        pins = section.pins.pop(alias, None)
        if pins is not None:
            section.pins.setdefault(base, pins)
    return section


def _saved_flag(domain: str) -> str:
    return SAVED_FLAG if domain == "pokemon" else f"{SAVED_FLAG}_{domain}"


def _domain_rows(section: DomainPrefs) -> tuple[list[tuple], list[tuple]]:
    rules = []
    for key, table in [("", section.rules), *section.own_rules.items()]:
        for target, scopes in table.items():
            for scope, cands in scopes.items():
                for rank, c in enumerate(cands):
                    rules.append((key, target, scope, rank, c.source, c.kind, c.gen, c.game, c.style))
    pins = [(key, p.field, p.source, p.path, p.note) for key, ps in section.pins.items() for p in ps]
    return rules, pins


def save(conn: sqlite3.Connection, prefs: Preferences, domains: tuple[str, ...] | None = None) -> None:
    """Replace the stored preferences with ``prefs``, in one transaction:
    the Pokémon's, and each item or misc section ``prefs`` has (one it
    doesn't have, None, stays as stored). ``domains`` limits it further
    (``("item",)``: only the items section). Preferences sent for an alias
    are stored on its Pokémon (#390) or item."""
    if domains is None:
        domains = ("pokemon",) + tuple(d for d in (ITEM, MISC) if prefs.domain(d) is not None)
    if ITEM in domains and prefs.items is not None:
        _canonicalize_domain(prefs.items, item_aliases(conn))
    prefs = canonicalize(prefs, aliases(conn)) if "pokemon" in domains else prefs
    rows = []
    for key, table in [("", prefs.rules), *prefs.pokemon_rules.items()]:
        for slot, scopes in table.items():
            for scope, cands in scopes.items():
                for rank, c in enumerate(cands):
                    rows.append((key, slot, scope, rank, c.source, c.kind, c.gen, c.game, c.style,
                                 c.use, c.applies_to, c.of, c.same_as, int(c.distinct),
                                 int(c.authoritative)))
    pins = [(key, p.field, p.gen, p.source, p.path, p.note)
            for key, ps in prefs.pins.items() for p in ps]
    conn.execute("BEGIN IMMEDIATE")
    try:
        if "pokemon" in domains:
            conn.execute("DELETE FROM pref_rule WHERE domain = 'pokemon'")
            conn.execute("DELETE FROM pref_pin WHERE domain = 'pokemon'")
            conn.executemany(
                "INSERT INTO pref_rule (pokemon_key, slot, scope, rank, source_id, kind, gen, game, style,"
                " use_field, applies_to, of_key, same_as, distinct_only, authoritative, domain)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pokemon')", rows)
            conn.executemany(
                "INSERT INTO pref_pin (pokemon_key, field, gen, source_id, path, note, domain)"
                " VALUES (?, ?, ?, ?, ?, ?, 'pokemon')", pins)
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (SAVED_FLAG,))
        for domain in (ITEM, MISC):
            section = prefs.domain(domain)
            if domain not in domains or section is None:
                continue
            d_rules, d_pins = _domain_rows(section)
            conn.execute("DELETE FROM pref_rule WHERE domain = ?", (domain,))
            conn.execute("DELETE FROM pref_pin WHERE domain = ?", (domain,))
            conn.executemany(
                "INSERT INTO pref_rule (pokemon_key, slot, scope, rank, source_id, kind, gen, game, style, domain)"
                f" VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '{domain}')", d_rules)
            conn.executemany(
                "INSERT INTO pref_pin (pokemon_key, field, gen, source_id, path, note, domain)"
                f" VALUES (?, ?, 0, ?, ?, ?, '{domain}')", d_pins)
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (_saved_flag(domain),))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def load(conn: sqlite3.Connection) -> Preferences:
    prefs = Preferences()
    for r in conn.execute("SELECT * FROM pref_rule WHERE domain = 'pokemon'"
                          " ORDER BY pokemon_key, slot, scope, rank"):
        c = Candidate(source=r["source_id"], kind=r["kind"], gen=r["gen"], game=r["game"],
                      style=r["style"], use=r["use_field"], applies_to=r["applies_to"], of=r["of_key"],
                      same_as=r["same_as"], distinct=bool(r["distinct_only"]),
                      authoritative=bool(r["authoritative"]))
        table = prefs.rules if r["pokemon_key"] == "" else prefs.pokemon_rules.setdefault(r["pokemon_key"], {})
        table.setdefault(r["slot"], {}).setdefault(r["scope"], []).append(c)
    for r in conn.execute("SELECT * FROM pref_pin WHERE domain = 'pokemon' ORDER BY pokemon_key, field, gen"):
        prefs.pins.setdefault(r["pokemon_key"], []).append(
            Pin(field=r["field"], source=r["source_id"], path=r["path"], gen=r["gen"], note=r["note"]))
    prefs.items = _load_domain(conn, ITEM)
    prefs.misc = _load_domain(conn, MISC)
    # Saved before #390 (or before the index knew its aliases).
    return canonicalize(prefs, aliases(conn))


def _load_domain(conn: sqlite3.Connection, domain: str) -> DomainPrefs | None:
    """A domain's stored preferences; None when it has none (so an export
    shows no empty section)."""
    section = DomainPrefs()
    for r in conn.execute("SELECT * FROM pref_rule WHERE domain = ? ORDER BY pokemon_key, slot, scope, rank",
                          (domain,)):
        c = Candidate(source=r["source_id"], kind=r["kind"], gen=r["gen"], game=r["game"], style=r["style"])
        table = section.rules if r["pokemon_key"] == "" else section.own_rules.setdefault(r["pokemon_key"], {})
        table.setdefault(r["slot"], {}).setdefault(r["scope"], []).append(c)
    for r in conn.execute("SELECT * FROM pref_pin WHERE domain = ? ORDER BY pokemon_key", (domain,)):
        section.pins.setdefault(r["pokemon_key"], []).append(
            Pin(field=r["field"], source=r["source_id"], path=r["path"], note=r["note"]))
    if not (section.rules or section.own_rules or section.pins):
        return None
    return section


SAVED_FLAG = "prefs_saved"  # meta key: preferences were saved (or seeded) at least once


def is_empty(conn: sqlite3.Connection, domain: str = "pokemon") -> bool:
    """Never had preferences: no rules, and nothing ever saved. Preferences
    saved with no global rules (only pins, or none at all) aren't empty
    (#391): the seed must not replace them. Per domain: an index with
    Pokémon preferences gets the items seed the first time it's opened
    after #417."""
    if conn.execute("SELECT 1 FROM meta WHERE key = ?", (_saved_flag(domain),)).fetchone() is not None:
        return False
    return conn.execute("SELECT 1 FROM pref_rule WHERE domain = ? LIMIT 1", (domain,)).fetchone() is None


def ensure_seeded(conn: sqlite3.Connection, seed: Path = DEFAULT_YAML) -> bool:
    """Load the repo's preferences.yaml into each domain with no rules yet
    (the Pokémon's, and each section the seed has). Returns True when it
    seeded any."""
    empty = [d for d in ("pokemon", ITEM, MISC) if is_empty(conn, d)]
    if not empty:
        return False
    prefs = from_yaml(seed.read_text(encoding="utf-8"))
    empty = [d for d in empty if d == "pokemon" or prefs.domain(d) is not None]
    if not empty:
        return False
    save(conn, prefs, tuple(empty))
    return True
