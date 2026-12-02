"""Global defaults (#359): pick one source and style per SpriteUrlsFull
field, for every tab at once, the Pokédex (no gen) or one gen.

A pick is stored as an ordinary rule, so the chooser needs nothing new:
the field's rule at that scope becomes ``[pick, *fallbacks]``, where the
fallbacks are what the field used before any pick (the seed's rule at that
scope if it has one, else whatever the field inherits). Pokémon the pick
has no file for keep their current image. Resetting restores exactly that.

Rule precedence (Preferences.candidates): the field before its slot, the
asked scope before ``any``. A field-level pick therefore beats slot rules,
and an "every tab" pick (scope ``any``) applies wherever no tab has its own.
"""

from __future__ import annotations

import copy
import functools
import sqlite3
from dataclasses import dataclass

from app.lookup import prefs as prefs_mod
from app.lookup.prefs import FIELDS, Candidate, Preferences

# Tabs: (scope, label). "any" = every tab without its own pick.
TABS: tuple[tuple[str, str], ...] = (("any", "Every tab"), ("none", "Pokédex")) + tuple(
    (str(g), f"Gen {g}") for g in range(1, 10))
TAB_SCOPES = tuple(s for s, _ in TABS)

# Asset kinds a slot's fields can use (artwork may use Dream World art).
SLOT_KINDS = {"artwork": ("artwork", "dream_world"), "home": ("home",),
              "battle_front": ("battle_front",), "icon": ("icon",)}
SAMPLE_KEY = "charizard"


@functools.lru_cache(maxsize=1)
def seed() -> Preferences:
    return prefs_mod.from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8"))


def effective(prefs: Preferences, field: str, scope: str) -> tuple[str, list[Candidate]]:
    """The global candidate list ``field`` uses on a tab, and its label."""
    slot = FIELDS[field][0]
    scopes = ("any",) if scope == "any" else (scope, "any")
    for target in (field, slot):
        by_scope = prefs.rules.get(target, {})
        for s in scopes:
            if s in by_scope:
                return f"{target}.{s}", by_scope[s]
    return "", []


def _without_pick(prefs: Preferences, field: str, scope: str) -> Preferences:
    """``prefs`` with the field's rule at ``scope`` back to the seed's."""
    out = copy.deepcopy(prefs)
    seeded = seed().rules.get(field, {}).get(scope)
    by_scope = out.rules.setdefault(field, {})
    if seeded is None:
        by_scope.pop(scope, None)
        if not by_scope:
            del out.rules[field]
    else:
        by_scope[scope] = list(seeded)
    return out


def has_pick(prefs: Preferences, field: str, scope: str) -> bool:
    """True when the field's rule at ``scope`` differs from the seed's."""
    return prefs.rules.get(field, {}).get(scope) != seed().rules.get(field, {}).get(scope)


def fallbacks(prefs: Preferences, field: str, scope: str) -> list[Candidate]:
    return effective(_without_pick(prefs, field, scope), field, scope)[1]


def reset_body(field: str, scope: str) -> list[dict] | None:
    """What Reset sends: the seed's list (PUT), or None to remove the rule (DELETE)."""
    seeded = seed().rules.get(field, {}).get(scope)
    return None if seeded is None else [c.to_yaml() for c in seeded]


@dataclass(frozen=True)
class Option:
    """One way to fill a field: a source's files of one kind, game and style."""
    source: str
    kind: str
    gen: int | None
    game: str | None
    style: str
    covers: int  # Pokémon/forms with such a file
    sample_id: int

    def accepted_by(self, c: Candidate | None, slot: str) -> bool:
        """Whether candidate ``c`` would take this option's files (the
        chooser's matching: unset = any, '' = empty)."""
        if c is None or c.source != self.source or (c.kind or slot) != self.kind:
            return False
        if c.gen is not None and c.gen != self.gen:
            return False
        return all(want is None or (have or "") == want
                   for want, have in ((c.game, self.game), (c.style, self.style)))

    def candidate(self, slot: str) -> Candidate:
        return Candidate(source=self.source, kind=None if self.kind == slot else self.kind,
                         gen=self.gen, game=self.game or "", style=self.style)

    @property
    def label(self) -> str:
        parts = [p for p in (self.game, self.style) if p]
        if self.gen and not self.game:
            parts.insert(0, f"gen {self.gen}")
        if self.kind == "dream_world":
            parts.insert(0, "dream world")
        return " · ".join(parts) or "default"


# Index-derived lists, cached per build: they scan every asset (~1-2 s on a
# Docker Desktop mount) but only change when the index is rebuilt.
_CACHE: dict[tuple, object] = {}


def cached(conn: sqlite3.Connection, name: str, *args, compute):
    row = conn.execute("SELECT value FROM meta WHERE key = 'built_at'").fetchone()
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    key = (db_file, row[0] if row else None, name, *args)
    if key not in _CACHE:
        if len(_CACHE) > 256:
            _CACHE.clear()
        _CACHE[key] = compute()
    return _CACHE[key]


def options(conn: sqlite3.Connection, field: str, scope: str) -> list[Option]:
    """Every (source, kind, gen, game, style) with files for ``field``, most
    Pokémon covered first within each source. A gen tab offers only that
    gen's battle sprites (and gen-less ones)."""
    return cached(conn, "options", field, scope, compute=lambda: _options(conn, field, scope))


def _options(conn: sqlite3.Connection, field: str, scope: str) -> list[Option]:
    slot, shiny, female = FIELDS[field]
    kinds = SLOT_KINDS[slot]
    sql = ("SELECT a.source_id, a.kind, a.gen, a.game, a.style, COUNT(DISTINCT ak.pokemon_key),"
           " COALESCE(MIN(CASE WHEN ak.pokemon_key = ? THEN a.id END), MIN(a.id))"
           " FROM asset a JOIN asset_key ak ON ak.asset_id = a.id"
           f" WHERE a.kind IN ({','.join('?' * len(kinds))}) AND a.shiny = ? AND a.female = ? AND a.bonus = 0")
    args: list = [SAMPLE_KEY, *kinds, int(shiny), int(female)]
    if slot == "battle_front" and scope.isdigit():
        sql += " AND (a.gen = ? OR a.gen IS NULL)"
        args.append(int(scope))
    sql += " GROUP BY 1, 2, 3, 4, 5"
    rows = conn.execute(sql, args).fetchall()
    out = [Option(r[0], r[1], r[2], r[3], r[4], r[5], r[6]) for r in rows]
    out.sort(key=lambda o: (o.source, -o.covers, o.gen or 0, o.game or "", o.style))
    return out


def pick_body(option: Option, field: str, prefs: Preferences, scope: str) -> list[dict]:
    """The rule a pick writes: the pick, then the fallbacks without it."""
    slot = FIELDS[field][0]
    pick = option.candidate(slot)
    rest = [c for c in fallbacks(prefs, field, scope) if c != pick]
    return [pick.to_yaml()] + [c.to_yaml() for c in rest]


def describe(c: Candidate) -> str:
    """A candidate in a few words, for the current-choice column."""
    if c.use:
        return f"same file as {c.use}"
    if c.same_as:
        return "same as the non-Totem form"
    parts = [c.source or "?"]
    if c.kind:
        parts.append(c.kind.replace("_", " "))
    if c.gen:
        parts.append(f"gen {c.gen}")
    if c.game:
        parts.append(c.game)
    if c.style:
        parts.append(c.style)
    extra = [w for w, on in (("Pokémon only", c.applies_to == "pokemon"), ("forms only", c.applies_to == "forms"),
                              ("species' files", c.of == "species"), ("own look only", c.distinct)) if on]
    return " · ".join(parts) + (f" ({', '.join(extra)})" if extra else "")
