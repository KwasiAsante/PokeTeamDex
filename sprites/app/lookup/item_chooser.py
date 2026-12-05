"""Choose one indexed file per item (#411, #417).

An item has one field, ``sprite``. Order: the item's pin, then its own
rule, then the global ``sprite`` rule (``items:`` in preferences.yaml). The
first candidate with a file wins; among several files, the one indexed under
the fewest keys (the generic TM disc stands for every TM), then the first
by path. An old name (``leek``) answers like the item it names (``stick``).

``DomainChooser`` is shared with misc (``MiscChooser``, #418/#423), whose
rule target is the key's category instead of ``sprite``: ribbons, origin
marks and type icons each order their variants differently.
"""

from __future__ import annotations

import sqlite3

from app.lookup.chooser import _ASSET_COLUMNS, Asset, Choice, _asset, _same
from app.lookup.prefs import DOMAIN_TARGETS, ITEM, MISC, SPRITE, Candidate, DomainPrefs, Preferences


class DomainChooser:
    domain = ""
    kind = ""

    def __init__(self, conn: sqlite3.Connection, prefs: Preferences):
        self.conn = conn
        self.prefs: DomainPrefs = prefs.domain(self.domain) or DomainPrefs()

    def canonical(self, key: str) -> str:
        return key

    def is_key(self, key: str) -> bool:
        raise NotImplementedError

    def target(self, key: str) -> str:
        """The global rule a key uses."""
        return SPRITE

    def assets(self, key: str) -> list[Asset]:
        key = self.canonical(key)
        rows = self.conn.execute(
            f"SELECT {_ASSET_COLUMNS}, ak.match,"
            " (SELECT COUNT(*) FROM asset_key x WHERE x.asset_id = a.id) AS nkeys"
            " FROM asset_key ak JOIN asset a ON a.id = ak.asset_id JOIN source s ON s.id = a.source_id"
            " WHERE ak.pokemon_key = ? AND ak.domain = ?"
            " ORDER BY a.source_id, a.kind, a.path", (key, self.domain)).fetchall()
        return [_asset(r, keys=r["nkeys"], match=r["match"]) for r in rows]

    def all_assets(self, prefix: str = "") -> dict[str, list[Asset]]:
        """``assets`` for every key of the domain (or those starting with
        ``prefix``) in one query, by key: the admin lists (#419)."""
        sql = (f"SELECT ak.pokemon_key AS key, {_ASSET_COLUMNS}, ak.match,"
               " (SELECT COUNT(*) FROM asset_key x WHERE x.asset_id = a.id) AS nkeys"
               " FROM asset_key ak JOIN asset a ON a.id = ak.asset_id JOIN source s ON s.id = a.source_id"
               " WHERE ak.domain = ?")
        args: list = [self.domain]
        if prefix:
            sql += " AND substr(ak.pokemon_key, 1, ?) = ?"
            args += [len(prefix), prefix]
        out: dict[str, list[Asset]] = {}
        for r in self.conn.execute(sql + " ORDER BY a.source_id, a.kind, a.path", args):
            out.setdefault(r["key"], []).append(_asset(r, keys=r["nkeys"], match=r["match"]))
        return out

    def file(self, source: str, path: str) -> Asset | None:
        row = self.conn.execute(
            f"SELECT {_ASSET_COLUMNS} FROM asset a JOIN source s ON s.id = a.source_id"
            " WHERE a.source_id = ? AND a.path = ?", (source, path)).fetchone()
        return _asset(row) if row else None

    def choose(self, key: str, assets: list[Asset] | None = None) -> Choice | None:
        key = self.canonical(key)
        pin = self.prefs.pin(key)
        if pin is not None:
            pinned = self.file(pin.source, pin.path)
            if pinned is not None:
                return Choice(pinned, "pin")
        pool = sorted((a for a in (self.assets(key) if assets is None else assets) if not a.bonus),
                      key=lambda a: (a.keys, a.path))
        label, cands = self.prefs.candidates(key, self.target(key))
        for rank, cand in enumerate(cands):
            hit = self._first(pool, cand)
            if hit is not None:
                return Choice(hit, f"{label}[{rank}]")
        return None

    def _first(self, pool: list[Asset], c: Candidate) -> Asset | None:
        kind = c.kind or self.kind
        for a in pool:
            if (a.source == c.source and a.kind == kind and (c.gen is None or a.gen == c.gen)
                    and _same(c.game, a.game) and _same(c.style, a.style)):
                return a
        return None


class ItemChooser(DomainChooser):
    domain = ITEM
    kind = "item"

    def canonical(self, key: str) -> str:
        """``key``, or the item it's an old name of (``leek`` → ``stick``)."""
        row = self.conn.execute("SELECT alias_of FROM item_key WHERE key = ?", (key,)).fetchone()
        return row[0] if row is not None and row[0] else key

    def is_key(self, key: str) -> bool:
        return self.conn.execute("SELECT 1 FROM item_key WHERE key = ?", (key,)).fetchone() is not None


class MiscChooser(DomainChooser):
    """A misc entry (``ribbon/champion-ribbon``): its pin, its own rule,
    then its category's rule."""

    domain = MISC
    kind = "misc"

    def is_key(self, key: str) -> bool:
        return self.conn.execute("SELECT 1 FROM misc_key WHERE key = ?", (key,)).fetchone() is not None

    def target(self, key: str) -> str:
        row = self.conn.execute("SELECT category FROM misc_key WHERE key = ?", (key,)).fetchone()
        return row[0] if row else key.split("/", 1)[0]

    def categories(self) -> dict[str, int]:
        """Category → entry count, in ``MISC_CATEGORIES`` order (#423)."""
        counts = dict(self.conn.execute("SELECT category, COUNT(*) FROM misc_key GROUP BY category").fetchall())
        order = list(DOMAIN_TARGETS[MISC]) + sorted(set(counts) - set(DOMAIN_TARGETS[MISC]))
        return {c: counts[c] for c in order if c in counts}

    def entries(self, category: str | None = None) -> list[sqlite3.Row]:
        """``misc_key`` rows (key, category, name, data), by key."""
        sql = "SELECT key, category, name, data FROM misc_key"
        args: tuple = ()
        if category is not None:
            sql, args = sql + " WHERE category = ?", (category,)
        return self.conn.execute(sql + " ORDER BY key", args).fetchall()

    def category_assets(self, category: str) -> dict[str, list[Asset]]:
        """Every file of a category's entries, by key: ``assets`` for a whole
        category in one query (``GET /v1/misc/{category}``)."""
        return self.all_assets(prefix=f"{category}/")


CHOOSERS: dict[str, type[DomainChooser]] = {ITEM: ItemChooser, MISC: MiscChooser}
