"""Build the sprite index from every source's current revision (#356).

A build reads each source's manifest (path → sha256, size, written by the
importers, so nothing is hashed again), runs the source's matcher over every
image and rewrites the index in one transaction. Image sizes come from file
headers and are reused from the previous index by sha256, so a rebuild only
opens new files.

Run after imports (``python -m app.importers import`` does it automatically)
or by hand: ``python -m app.index build``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from app.config import Settings
from app.importers.common import SourceImportError, lock, lock_path
from app.importers.revisions import RevisionStore
from app.importers.sources import load_sources
from app.importers.webp import load_derived
from app.index.db import connect, index_path
from app.index.dex import load_dex, write_dex
from app.index.imagesize import image_size
from app.index.matchers import ARTWORK, FRONT, HOME, ICON, matcher_for
from app.index.names import CSV_DIR, Names, load_names, single_form_pokemon
from app.index.resolve import Resolver

NAMES_SOURCE = "pokeapi-data"

# Every species should have one default, non-shiny, non-bonus file of each.
REQUIRED_KINDS = (ICON, FRONT, HOME, ARTWORK)

# Checked gaps: (species id, kind) → why no source has it for the species'
# default form. `coverage` fails on any gap not listed here. Empty: the full
# import of 2026-11-30 covers every species 1–1025 for every required kind.
KNOWN_GAPS: dict[tuple[int, str], str] = {}


class IndexBuildError(SourceImportError):
    """The index couldn't be built; the previous index is unchanged."""


@dataclass
class SourceStats:
    files: int = 0
    assets: int = 0
    matched: int = 0
    bonus: int = 0
    known: int = 0
    unmatched: int = 0
    sized: int = 0  # headers read this build (not reused)

    def line(self, name: str) -> str:
        return (f"index: {name}: {self.assets} images, {self.matched} matched, {self.bonus} bonus, "
                f"{self.known} known extras, {self.unmatched} unmatched")


@dataclass
class BuildResult:
    sources: dict[str, SourceStats] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    seconds: float = 0.0
    todo: int = 0  # unmatched files still in the queue: not assigned or ignored by hand

    @property
    def unmatched(self) -> int:
        return sum(s.unmatched for s in self.sources.values())


def load_current_names(settings: Settings) -> tuple[Names, str]:
    """PokéAPI names from the pokeapi-data source's current revision, with
    the Pokémon whose forms aren't real from shared/pokemon_registry.json."""
    current = RevisionStore(settings, NAMES_SOURCE).load_state().current
    if current is None:
        raise IndexBuildError(
            f"index: no PokéAPI names yet; import them first: python -m app.importers import {NAMES_SOURCE}")
    csv_dir = settings.files_dir / NAMES_SOURCE / current.revision / CSV_DIR
    try:
        return load_names(csv_dir, single_form_pokemon(settings.shared_dir)), current.revision
    except (FileNotFoundError, KeyError, ValueError) as exc:
        raise IndexBuildError(f"index: can't read PokéAPI names from {csv_dir}: {exc}") from None


def build_index(settings: Settings, *, log: Callable[[str], None] = print,
                clock: Callable[[], float] = time.monotonic) -> BuildResult:
    started = clock()
    with lock(lock_path(settings, "index")):
        names, names_revision = load_current_names(settings)
        resolver = Resolver(names)
        result = BuildResult()
        conn = connect(index_path(settings.data_dir))
        try:
            sizes = {row[0]: (row[1], row[2]) for row in conn.execute(
                "SELECT sha256, width, height FROM asset WHERE width IS NOT NULL")}
            # Every table is rewritten in full, so skip per-row foreign-key
            # work: with cascades off, each DELETE below is one cheap
            # truncate instead of ~100k cascaded row deletes (minutes on a
            # Docker Desktop bind mount).
            conn.execute("PRAGMA foreign_keys=OFF")
            # The whole index (~30 MB) fits in cache, so pages aren't spilled
            # to the WAL file mid-transaction (slow on a Docker Desktop mount).
            conn.execute("PRAGMA cache_size=-131072")  # KiB: 128 MB
            conn.execute("BEGIN IMMEDIATE")
            try:
                for table in ("asset_key", "unmatched", "asset", "source", "pokemon_key"):
                    conn.execute(f"DELETE FROM {table}")
                _write_keys(conn, names)
                dex = load_dex(settings.files_dir / NAMES_SOURCE / names_revision / CSV_DIR, names)
                write_dex(conn, dex)
                if dex.missing:
                    log(f"index: no type/dex data yet ({', '.join(dex.missing)}); "
                        f"the admin UI's type and game filters need: python -m app.importers import {NAMES_SOURCE}")
                next_id = [1]
                for name in load_sources(settings.data_dir):
                    if name == NAMES_SOURCE:
                        continue
                    stats = _index_source(conn, settings, name, names, resolver, sizes, next_id)
                    if stats is None:
                        result.skipped.append(name)
                    else:
                        result.sources[name] = stats
                        log(stats.line(name))
                manual = _apply_manual(conn)
                if manual:
                    log(f"index: {manual} manual matches applied")
                result.todo = len(queue_rows(conn, "todo"))
                conn.executemany("INSERT OR REPLACE INTO meta VALUES (?, ?)", [
                    ("built_at", datetime.now(timezone.utc).isoformat(timespec="seconds")),
                    ("names_revision", names_revision),
                ])
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
    result.seconds = clock() - started
    if result.skipped:
        log(f"index: not imported yet: {', '.join(result.skipped)}")
    log(f"index: built in {result.seconds:.1f}s, {result.todo} unmatched"
        + (" (python -m app.index unmatched, or the admin UI's Unmatched page)" if result.todo else ""))
    return result


def _write_keys(conn, names: Names) -> None:
    rows: dict[str, list] = {}
    for p in names.pokemon.values():
        default_form = next((f for f in names.forms_of_pokemon.get(p.id, [])
                             if f.is_default and f.name == p.name), None)
        rows[p.name] = [p.name, p.species_id, p.id, default_form.id if default_form else None,
                        int(p.is_default and (default_form is None or default_form.is_default)), 1, None]
    for f in names.forms.values():
        if f.name in rows:
            continue
        p = names.pokemon.get(f.pokemon_id)
        if p is None:
            continue
        default = names.default_form(p.id) is f
        rows[f.name] = [f.name, p.species_id, p.id, f.id, int(p.is_default and default), 0,
                        names.alias_of.get(f.name)]
    conn.executemany("INSERT INTO pokemon_key VALUES (?, ?, ?, ?, ?, ?, ?)", rows.values())


def _index_source(conn, settings: Settings, name: str, names: Names, resolver: Resolver,
                  sizes: dict[str, tuple[int, int]], next_id: list[int]) -> SourceStats | None:
    store = RevisionStore(settings, name)
    current = store.load_state().current
    root = settings.files_dir / name / current.revision if current else None
    if current is None or not root.is_dir():
        return None
    matcher = matcher_for(name, names, resolver, root)
    if matcher is None:
        return None
    manifest = store.load_manifest(current.revision)
    derived = load_derived(store, current.revision)
    _move_paths(conn, name, derived)
    stats = SourceStats(files=len(manifest))
    assets, keys, unmatched = [], [], []
    for path, (sha256, size) in sorted(manifest.items()):
        m = matcher.match(path)
        if m is None:
            continue
        if path in derived:
            # The animated PNG's lossless WebP copy stands in for it, with
            # the PNG's match (app.importers.webp).
            path, sha256, size = derived[path]
        dims = sizes.get(sha256)
        if dims is None:
            dims = image_size(root / path) or (None, None)
            sizes[sha256] = dims
            stats.sized += 1
        asset_id = next_id[0]
        next_id[0] += 1
        assets.append((asset_id, name, path, m.kind, m.gen, m.game, m.style, int(m.shiny),
                       int(m.female), int(m.bonus), dims[0], dims[1], sha256, size))
        if m.keys:
            # Never an alias: unown-a's files are unown's (#390).
            keys.extend((asset_id, k) for k in dict.fromkeys(names.canonical(k) for k in m.keys))
            if m.bonus:
                stats.bonus += 1
            else:
                stats.matched += 1
        else:
            unmatched.append((asset_id, m.reason or "no match", m.guess, int(m.known)))
            if m.known:
                stats.known += 1
            else:
                stats.unmatched += 1
    stats.assets = len(assets)
    conn.execute("INSERT INTO source VALUES (?, ?, ?, ?, ?, ?)",
                 (name, current.revision, current.upstream, current.imported_at, len(manifest), len(assets)))
    conn.executemany("INSERT INTO asset VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", assets)
    conn.executemany("INSERT INTO asset_key VALUES (?, ?, 'auto')", keys)
    conn.executemany("INSERT INTO unmatched VALUES (?, ?, ?, ?)", unmatched)
    return stats


def _move_paths(conn, source: str, derived: dict[str, list]) -> None:
    """Point pins, manual matches and ignored files set on a converted
    animated PNG at its WebP, which the index now holds in its place."""
    if not derived:
        return
    moves = [(webp, source, png) for png, (webp, _sha, _size) in derived.items()]
    for table in ("pref_pin", "manual_key", "ignored_file"):
        # OR IGNORE + DELETE: the WebP path may already have its own row.
        conn.executemany(f"UPDATE OR IGNORE {table} SET path = ? WHERE source_id = ? AND path = ?", moves)
        conn.executemany(f"DELETE FROM {table} WHERE source_id = ? AND path = ?",
                         [(s, p) for _w, s, p in moves])


def _apply_manual(conn) -> int:
    """Copy hand-made assignments onto this build's assets. The file keeps
    its unmatched row (why the matcher missed it), but a file with a key
    is no longer in the queue (``queue_rows``), and removing the
    assignment puts it back without a rebuild."""
    rows = conn.execute(
        "SELECT a.id, COALESCE(k.alias_of, k.key) FROM manual_key m"
        " JOIN asset a ON a.source_id = m.source_id AND a.path = m.path"
        " JOIN pokemon_key k ON k.key = m.pokemon_key").fetchall()
    # OR IGNORE: a key the matcher found too stays 'auto', so removing the
    # assignment never drops it.
    conn.executemany("INSERT OR IGNORE INTO asset_key VALUES (?, ?, 'manual')", rows)
    return len(rows)


# ── reports ─────────────────────────────────────────────────────────────────


def coverage(conn) -> dict[int, list[str]]:
    """Species (by id) → required kinds with no default, non-shiny, non-bonus
    file for the species' default form, in any source."""
    have: dict[int, set[str]] = {}
    for species_id, kind in conn.execute(
            "SELECT DISTINCT k.species_id, a.kind FROM asset a"
            " JOIN asset_key ak ON ak.asset_id = a.id"
            " JOIN pokemon_key k ON k.key = ak.pokemon_key"
            " WHERE k.is_default = 1 AND a.shiny = 0 AND a.bonus = 0"):
        have.setdefault(species_id, set()).add(kind)
    species = [r[0] for r in conn.execute("SELECT DISTINCT species_id FROM pokemon_key ORDER BY 1")]
    return {sp: missing for sp in species
            if (missing := [k for k in REQUIRED_KINDS if k not in have.get(sp, set())])}


QUEUE_STATUSES = ("todo", "expected", "ignored", "assigned")


def queue(conn, *, source: str | None = None) -> dict[str, list]:
    """Unmatched files by state (#359), in one pass over the unmatched table:

    todo      no PokéAPI name found, not expected, not ignored, no key by hand
    expected  known extras (eggs, CAP, …), not ignored, no key by hand
    ignored   marked as not needed (ignored_file)
    assigned  given keys by hand (manual_key); ``keys`` lists them

    Row columns: asset_id, source_id, path, kind, reason, guess, known,
    note, keys (comma-separated), ignored, has_key.
    """
    sql = ("SELECT a.id AS asset_id, a.source_id, a.path, a.kind, u.reason, u.guess, u.known,"
           " i.note, i.path IS NOT NULL AS ignored,"
           " EXISTS (SELECT 1 FROM asset_key k WHERE k.asset_id = a.id) AS has_key,"
           " (SELECT group_concat(m.pokemon_key, ',') FROM manual_key m"
           "  WHERE m.source_id = a.source_id AND m.path = a.path) AS keys"
           " FROM unmatched u JOIN asset a ON a.id = u.asset_id"
           " LEFT JOIN ignored_file i ON i.source_id = a.source_id AND i.path = a.path")
    args: list = []
    if source:
        sql += " WHERE a.source_id = ?"
        args.append(source)
    out: dict[str, list] = {s: [] for s in QUEUE_STATUSES}
    for r in conn.execute(sql + " ORDER BY a.source_id, a.path", args):
        state = ("assigned" if r["has_key"] else "ignored" if r["ignored"]
                 else "expected" if r["known"] else "todo")
        out[state].append(r)
    return out


def queue_rows(conn, status: str = "todo", *, source: str | None = None) -> list:
    if status not in QUEUE_STATUSES:
        raise ValueError(f"unknown status {status!r} (one of {', '.join(QUEUE_STATUSES)})")
    return queue(conn, source=source)[status]


def unmatched_rows(conn, *, source: str | None = None, known: bool | None = None):
    """The queue's to-do files (``known=False``), its expected extras
    (``known=True``) or both (``None``)."""
    if known is None:
        return queue_rows(conn, "todo", source=source) + queue_rows(conn, "expected", source=source)
    return queue_rows(conn, "expected" if known else "todo", source=source)
