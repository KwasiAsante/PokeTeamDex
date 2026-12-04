"""SQLite schema of the sprite index (#356, design doc §4.2).

<DATA_DIR>/index.sqlite. WAL mode, so the lookup API (#357) keeps reading
the previous index while a rebuild runs in one transaction.

    source       one row per indexed source: the revision the index was built from
    pokemon_key  every PokéAPI Pokémon/form name, with its species; is_pokemon
                 = the name of a Pokémon (a variety), not only of a form entry;
                 alias_of = the Pokémon's key when this is its default form
                 under another name (unown-a → unown, #390). No file or
                 preference is keyed to an alias.
    asset        one row per image file: kind, gen, game, style, shiny, female,
                 bonus, size, sha256. URL = files/<source>/<revision>/<path>
    asset_key    asset → PokéAPI key, match = auto (matcher) | manual
    unmatched    assets with no key: why, a best guess, and whether that's
                 expected (known = an egg, a CAP Pokémon…)
    manual_key   assignments made by hand (admin UI, #359), by source + path so
                 they survive every rebuild; the build copies them into asset_key
    ignored_file unmatched files an admin marked as not needed (#359), by
                 source + path; they leave the unmatched queue
    pref_rule    ordered candidates per slot and gen, global or for one Pokémon
                 (#357, app/lookup/prefs.py). A build never touches them.
    pref_pin     an exact file for one Pokémon's field, by source + path (#357)
    item_key     every item name the backend catalog uses (#416): PokéAPI's
                 items plus Showdown-only ones; alias_of = the item an older
                 name stands for (leek → stick). No file or preference is
                 keyed to an alias.
    misc_key     every PokeSprite misc entry (#416): '<category>/<name>'
                 (ribbon/champion-ribbon), its English name and misc.json data
    domain       on asset_key, manual_key, pref_rule and pref_pin (#416): what
                 the key names: 'pokemon', 'item' or 'misc'. The key column
                 keeps its name, pokemon_key, in every domain.
    species, pokemon_type, form_type, dex_number
                 generation, types and regional dex numbers, for the admin
                 UI's list filters (#359, app/index/dex.py). Rebuilt each build.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 6  # 2: pref_rule, pref_pin, pokemon_key.is_pokemon (#357); 3: dex tables (#359);
#                    4: ignored_file (#359); 5: pokemon_key.alias_of (#390);
#                    6: item_key, misc_key, domain columns (#416)

DOMAINS = ("pokemon", "item", "misc")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source (
    id          TEXT PRIMARY KEY,
    revision    TEXT NOT NULL,
    upstream    TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    file_count  INTEGER NOT NULL,
    asset_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pokemon_key (
    key        TEXT PRIMARY KEY,
    species_id INTEGER NOT NULL,
    pokemon_id INTEGER,
    form_id    INTEGER,
    is_default INTEGER NOT NULL,
    is_pokemon INTEGER,  -- NULL: built before schema 2; rebuild the index
    alias_of   TEXT      -- the Pokémon's key, for its default form's name (#390)
);
CREATE INDEX IF NOT EXISTS pokemon_key_species ON pokemon_key(species_id);
CREATE TABLE IF NOT EXISTS asset (
    id        INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES source(id) ON DELETE CASCADE,
    path      TEXT NOT NULL,
    kind      TEXT NOT NULL,
    gen       INTEGER,
    game      TEXT,
    style     TEXT NOT NULL,
    shiny     INTEGER NOT NULL,
    female    INTEGER NOT NULL,
    bonus     INTEGER NOT NULL,
    width     INTEGER,
    height    INTEGER,
    sha256    TEXT NOT NULL,
    bytes     INTEGER NOT NULL,
    UNIQUE (source_id, path)
);
CREATE INDEX IF NOT EXISTS asset_sha256 ON asset(sha256);
CREATE TABLE IF NOT EXISTS asset_key (
    asset_id    INTEGER NOT NULL REFERENCES asset(id) ON DELETE CASCADE,
    pokemon_key TEXT NOT NULL,
    match       TEXT NOT NULL CHECK (match IN ('auto', 'manual')),
    domain      TEXT NOT NULL DEFAULT 'pokemon',
    PRIMARY KEY (asset_id, pokemon_key)
);
CREATE INDEX IF NOT EXISTS asset_key_key ON asset_key(pokemon_key);
CREATE TABLE IF NOT EXISTS unmatched (
    asset_id INTEGER PRIMARY KEY REFERENCES asset(id) ON DELETE CASCADE,
    reason   TEXT NOT NULL,
    guess    TEXT,
    known    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS manual_key (
    source_id   TEXT NOT NULL,
    path        TEXT NOT NULL,
    pokemon_key TEXT NOT NULL,
    domain      TEXT NOT NULL DEFAULT 'pokemon',
    PRIMARY KEY (source_id, path, domain, pokemon_key)
);
CREATE TABLE IF NOT EXISTS ignored_file (
    source_id TEXT NOT NULL,
    path      TEXT NOT NULL,
    note      TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (source_id, path)
);
-- pokemon_key '' = the global rules. scope = 'any', 'none' (no gen asked)
-- or '1'..'9'. Filters left NULL match anything; '' matches an empty value.
CREATE TABLE IF NOT EXISTS pref_rule (
    pokemon_key   TEXT NOT NULL,
    slot          TEXT NOT NULL,
    scope         TEXT NOT NULL,
    rank          INTEGER NOT NULL,
    source_id     TEXT,
    kind          TEXT,
    gen           INTEGER,
    game          TEXT,
    style         TEXT,
    use_field     TEXT,
    applies_to    TEXT,  -- NULL = every key, 'pokemon' or 'forms'
    of_key        TEXT,  -- NULL = the key's own files, 'species' = its species' default Pokémon's
    same_as       TEXT,  -- 'non-totem': the field's answer for the key's non-Totem counterpart
    distinct_only INTEGER NOT NULL DEFAULT 0,  -- skip copies of the species' default Pokémon's files
    authoritative INTEGER NOT NULL DEFAULT 0,
    domain        TEXT NOT NULL DEFAULT 'pokemon',
    PRIMARY KEY (domain, pokemon_key, slot, scope, rank)
);
-- gen 0 = every gen.
CREATE TABLE IF NOT EXISTS species (
    id         INTEGER PRIMARY KEY,  -- national dex number
    name       TEXT NOT NULL,
    generation INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pokemon_type (
    pokemon_id INTEGER NOT NULL,
    slot       INTEGER NOT NULL,
    type       TEXT NOT NULL,
    PRIMARY KEY (pokemon_id, slot)
);
-- Form entries whose types differ from their Pokémon's (Arceus's plates).
CREATE TABLE IF NOT EXISTS form_type (
    form_id INTEGER NOT NULL,
    slot    INTEGER NOT NULL,
    type    TEXT NOT NULL,
    PRIMARY KEY (form_id, slot)
);
CREATE TABLE IF NOT EXISTS dex_number (
    pokedex    TEXT NOT NULL,  -- PokéAPI pokedex name, e.g. kalos-central
    species_id INTEGER NOT NULL,
    number     INTEGER NOT NULL,
    PRIMARY KEY (pokedex, species_id)
);
CREATE TABLE IF NOT EXISTS pref_pin (
    pokemon_key TEXT NOT NULL,
    field       TEXT NOT NULL,
    gen         INTEGER NOT NULL,
    source_id   TEXT NOT NULL,
    path        TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    domain      TEXT NOT NULL DEFAULT 'pokemon',
    PRIMARY KEY (domain, pokemon_key, field, gen)
);
CREATE TABLE IF NOT EXISTS item_key (
    key      TEXT PRIMARY KEY,  -- the backend catalog's name: leftovers, normalium-z
    item_id  INTEGER,           -- PokéAPI id; NULL for a Showdown-only item
    category TEXT,              -- PokéAPI item category (the admin list's filter)
    pocket   TEXT,
    alias_of TEXT               -- the item an older name stands for (leek → stick)
);
CREATE TABLE IF NOT EXISTS misc_key (
    key      TEXT PRIMARY KEY,  -- '<category>/<name>': ribbon/champion-ribbon
    category TEXT NOT NULL,
    name     TEXT NOT NULL,     -- English name
    data     TEXT NOT NULL      -- the misc.json entry, as JSON
);
"""


def index_path(data_dir: Path) -> Path:
    return data_dir / "index.sqlite"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI can open a request's connection on one
    # worker thread and run the endpoint on another. Each connection still
    # belongs to one request (or one CLI command) and is never shared.
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)  # explicit BEGIN/COMMIT
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    version = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    if version is None:
        conn.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    elif int(version[0]) < SCHEMA_VERSION:
        _migrate(conn, int(version[0]))
    elif int(version[0]) > SCHEMA_VERSION:
        raise RuntimeError(f"{path}: schema version {version[0]} is newer than this code ({SCHEMA_VERSION})")
    return conn


def _migrate(conn: sqlite3.Connection, version: int) -> None:
    """Bring an older index up to SCHEMA_VERSION, one version at a time.
    New tables already exist (SCHEMA uses CREATE IF NOT EXISTS); new columns
    are added here, and tables whose primary key changed are rebuilt."""
    if version < 2:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(pokemon_key)")}
        if "is_pokemon" not in columns:
            # NULL until the next build fills it (python -m app.index build).
            conn.execute("ALTER TABLE pokemon_key ADD COLUMN is_pokemon INTEGER")
    if version < 5:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(pokemon_key)")}
        if "alias_of" not in columns:
            conn.execute("ALTER TABLE pokemon_key ADD COLUMN alias_of TEXT")
        # The aliases follow from the rows already there: a form entry whose
        # form id is its Pokémon's id is that Pokémon. Its files move to the
        # Pokémon's key (OR IGNORE: the Pokémon already has most of them).
        conn.execute(
            "UPDATE pokemon_key SET alias_of = (SELECT p.key FROM pokemon_key p"
            " WHERE p.pokemon_id = pokemon_key.pokemon_id AND p.is_pokemon = 1)"
            " WHERE is_pokemon = 0 AND form_id = pokemon_id")
        fold_aliases(conn)
    if version < 6:
        # Before item_key/misc_key every row named a Pokémon (#416). One
        # transaction: a half-rebuilt table would lose preferences.
        conn.execute("BEGIN IMMEDIATE")
        try:
            columns = {r[1] for r in conn.execute("PRAGMA table_info(asset_key)")}
            if "domain" not in columns:
                conn.execute("ALTER TABLE asset_key ADD COLUMN domain TEXT NOT NULL DEFAULT 'pokemon'")
            for table in ("manual_key", "pref_rule", "pref_pin"):
                _add_domain_to_key(conn, table)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    conn.execute("UPDATE meta SET value = ? WHERE key = 'schema_version'", (str(SCHEMA_VERSION),))


def _create_sql(table: str) -> str:
    start = SCHEMA.index(f"CREATE TABLE IF NOT EXISTS {table} (")
    end = SCHEMA.index("\n);", start) + len("\n);")
    return SCHEMA[start:end]


def _add_domain_to_key(conn: sqlite3.Connection, table: str) -> None:
    """Rebuild ``table`` with schema 6's ``domain`` in its primary key; its
    rows are all Pokémon's."""
    columns = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    if "domain" in columns:
        return
    conn.execute(f"ALTER TABLE {table} RENAME TO {table}_v5")
    conn.execute(_create_sql(table))
    names = ", ".join(columns)
    conn.execute(f"INSERT INTO {table} ({names}) SELECT {names} FROM {table}_v5")
    conn.execute(f"DROP TABLE {table}_v5")


def aliases(conn: sqlite3.Connection) -> dict[str, str]:
    """Alias → its Pokémon's key (``unown-a`` → ``unown``, #390)."""
    return dict(conn.execute("SELECT key, alias_of FROM pokemon_key WHERE alias_of IS NOT NULL").fetchall())


def alias_labels(conn: sqlite3.Connection) -> dict[str, str]:
    """Pokémon key → the name the admin UI shows: its default form's name
    (``unown`` → ``unown-a``). A Pokémon whose forms all alias it (Mothim)
    keeps its own name."""
    by_base: dict[str, list[str]] = {}
    for alias, base in aliases(conn).items():
        by_base.setdefault(base, []).append(alias)
    return {base: names[0] for base, names in by_base.items() if len(names) == 1}


def normalize_key(key: str) -> str:
    """A key as the API received it → the index's form: PokéAPI names are
    lowercase, so ``Pikachu`` and `` pikachu `` both mean ``pikachu``."""
    return key.strip().lower()


def canonical_key(conn: sqlite3.Connection, key: str) -> str:
    """``key``, or its Pokémon's key when ``key`` is an alias."""
    row = conn.execute("SELECT alias_of FROM pokemon_key WHERE key = ?", (key,)).fetchone()
    return row[0] if row is not None and row[0] else key


def fold_aliases(conn: sqlite3.Connection) -> None:
    """Re-key every file and hand-made assignment from an alias to its
    Pokémon (#390)."""
    for table in ("asset_key", "manual_key"):
        # A schema 5 index has no domain column yet: every row is a Pokémon's.
        only = " AND domain = 'pokemon'" if "domain" in {
            r[1] for r in conn.execute(f"PRAGMA table_info({table})")} else ""
        conn.execute(
            f"UPDATE OR IGNORE {table} SET pokemon_key = (SELECT k.alias_of FROM pokemon_key k"
            f" WHERE k.key = {table}.pokemon_key)"
            f" WHERE pokemon_key IN (SELECT key FROM pokemon_key WHERE alias_of IS NOT NULL){only}")
        conn.execute(f"DELETE FROM {table} WHERE pokemon_key IN"
                     f" (SELECT key FROM pokemon_key WHERE alias_of IS NOT NULL){only}")
