"""What a preference change would do to the app's images (#391).

``preview(conn, old, new, settings)`` runs the chooser both ways and returns,
per ``SpriteUrlsFull`` field, every Pokémon/form whose file changes, with
the files before and after. Nothing is saved.

It only runs the chooser where the answer can differ. A field's file at a
gen depends on nothing but its pins and candidate lists at that gen (and
those of the fields it ``use``s, and a Totem's counterpart), so:

- a key whose lists and pins are the same in ``old`` and ``new`` for every
  gen is skipped;
- a gen whose lists and pins equal the Pokédex's (no gen) for both is the
  Pokédex's answer, reported once as "everywhere" (or with its gens).

Items and misc (#418) have one field, ``sprite``, and no gens: a key runs
when its list or pin differs. A section ``new`` doesn't have (None) is
unchanged, as saving it would leave it. Each field group says its
``domain``.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field

from app.config import Settings
from app.index.db import alias_labels
from app.lookup.chooser import Chooser, non_totem
from app.lookup.item_chooser import CHOOSERS
from app.lookup.prefs import FIELDS, ITEM, MISC, SPRITE, DomainPrefs, Preferences

GENS: tuple[int | None, ...] = (None, *range(1, 10))


def _signature(prefs: Preferences, key: str, gen: int | None) -> tuple:
    return tuple((prefs.candidates(key, f, gen)[1], prefs.pin(key, f, gen)) for f in FIELDS)


def gens_label(gens: list[int | None]) -> str:
    if set(gens) == set(GENS):
        return "everywhere"
    return ", ".join("Pokédex" if g is None else f"gen {g}" for g in gens)


@dataclass
class _Item:
    key: str
    before: object
    after: object
    gens: list[int | None] = field(default_factory=list)


def preview(conn: sqlite3.Connection, old: Preferences, new: Preferences, settings: Settings) -> dict:
    started = time.monotonic()
    keys = [r[0] for r in conn.execute("SELECT key FROM pokemon_key WHERE alias_of IS NULL ORDER BY key")]
    before, after = Chooser(conn, old), Chooser(conn, new)

    # Which gens of which keys can differ: (key → gens to run, and the gens
    # that share the Pokédex's answer).
    plan: dict[str, tuple[list[int | None], list[int]]] = {}
    for key in keys:
        sig_old = {g: _signature(old, key, g) for g in GENS}
        sig_new = {g: _signature(new, key, g) for g in GENS}
        if all(sig_old[g] == sig_new[g] for g in GENS):
            continue
        same_as_dex = [g for g in GENS[1:] if sig_old[g] == sig_old[None] and sig_new[g] == sig_new[None]]
        run = [None] + [g for g in GENS[1:] if g not in same_as_dex]
        plan[key] = (run, same_as_dex)
    # A Totem answers like its counterpart, so it changes when that does.
    for key in keys:
        counterpart = non_totem(key)
        if counterpart in plan and key not in plan:
            plan[key] = (list(GENS), [])

    items: dict[tuple[str, str, object, object], _Item] = {}
    for key, (run, same_as_dex) in plan.items():
        assets = before.assets(key)
        for gen in run:
            was = before.choose(key, gen, assets=assets)
            now = after.choose(key, gen, assets=assets)
            for name in FIELDS:
                a, b = was[name], now[name]
                a_id = a.asset.id if a else None
                b_id = b.asset.id if b else None
                if a_id == b_id:
                    continue
                item = items.setdefault((name, key, a_id, b_id), _Item(key, a, b))
                item.gens.append(gen)
                if gen is None:
                    item.gens.extend(same_as_dex)

    labels = alias_labels(conn)
    url = lambda c: settings.file_url(c.asset.file) if c else None  # noqa: E731
    by_field: dict[str, list[dict]] = {}
    for (name, key, _a, _b), item in sorted(items.items(), key=lambda kv: (list(FIELDS).index(kv[0][0]), kv[0][1])):
        gens = sorted(set(item.gens), key=lambda g: -1 if g is None else g)
        by_field.setdefault(name, []).append({
            "key": key, "label": labels.get(key, key), "gens": gens_label(gens),
            "before": url(item.before), "after": url(item.after),
            "before_why": item.before.why if item.before else None,
            "after_why": item.after.why if item.after else None,
        })
    fields = [{"domain": "pokemon", "field": f, "items": v} for f, v in by_field.items()]
    for domain in (ITEM, MISC):
        changed = _domain_items(conn, domain, old, new, url)
        if changed:
            fields.append({"domain": domain, "field": SPRITE, "items": changed})
    return {
        "total": sum(len(f["items"]) for f in fields),
        "keys": len({(f["domain"], i["key"]) for f in fields for i in f["items"]}),
        "fields": fields,
        "seconds": round(time.monotonic() - started, 2),
    }


def _domain_items(conn: sqlite3.Connection, domain: str, old: Preferences, new: Preferences, url) -> list[dict]:
    """Every item or misc entry whose sprite changes (#418)."""
    old_section = old.domain(domain) or DomainPrefs()
    new_section = new.domain(domain)
    if new_section is None or new_section == old_section:
        return []
    old_p, new_p = Preferences(), Preferences()
    setattr(old_p, "items" if domain == ITEM else "misc", old_section)
    setattr(new_p, "items" if domain == ITEM else "misc", new_section)
    before, after = CHOOSERS[domain](conn, old_p), CHOOSERS[domain](conn, new_p)
    if domain == ITEM:
        rows = conn.execute("SELECT key, key FROM item_key WHERE alias_of IS NULL ORDER BY key").fetchall()
    else:
        rows = conn.execute("SELECT key, name FROM misc_key ORDER BY key").fetchall()
    out = []
    for key, label in rows:
        target = before.target(key)
        if (old_section.candidates(key, target)[1] == new_section.candidates(key, target)[1]
                and old_section.pin(key) == new_section.pin(key)):
            continue
        assets = before.assets(key)
        was, now = before.choose(key, assets=assets), after.choose(key, assets=assets)
        if (was.asset.id if was else None) == (now.asset.id if now else None):
            continue
        out.append({"key": key, "label": label, "gens": gens_label(list(GENS)),
                    "before": url(was), "after": url(now),
                    "before_why": was.why if was else None, "after_why": now.why if now else None})
    return out
