# lib/database/

Local persistence layer built on [Drift](https://drift.simonbinder.eu/) — a type-safe SQLite ORM with code generation.

---

## Files

| File | Purpose |
|------|---------|
| `app_database.dart` | `AppDatabase` class — registers all tables, defines v1–v14 migrations |
| `ribbon_id_migration.dart` | Schema 14 (#491): frozen copy of `shared/ribbons.json`'s old → new ribbon ID map and retired IDs; `normalizeRibbonIds` / `normalizeRibbonJson` (also used by `RibbonCatalog`) and the step that rewrites stored ribbon lists |
| `database_providers.dart` | Riverpod providers: `appDatabaseProvider`, repository providers |
| `tables/` | One Dart file per Drift table definition; `int_list_converter.dart` stores `List<int>` columns (`tagIds`) as JSON text |
| `repositories/` | Data access objects — typed query + mutation methods |

---

## Tables

### Core entities

| Table | Key columns | Notes |
|-------|-------------|-------|
| `Teams` | id, folderId, name, remoteId, formatLabel, sortOrder, tagIds | Soft-deleted via `isDeleted`. `tagIds` = local tag ids (JSON list) |
| `TeamSlots` | id, teamId, slot (1–6), pokemonId, 40+ config cols | All EV/IV/moves/ribbons/gimmicks |
| `TeamFolders` | id, name, remoteId, sortOrder, tagIds | Organizes teams. `tagIds` = local tag ids (JSON list) |
| `Tags` | id, name, remoteId, color (ARGB, nullable), sortOrder | Labels for teams and folders (#433). Name unique ignoring case (enforced by `TagRepository`) |
| `PokemonInstances` | id, pokemonId, parentInstanceId (self-ref) | Cross-team Pokémon identity |

### Sync infrastructure

| Table | Purpose |
|-------|---------|
| `PendingSyncOps` | Queue of unsynced mutations (op type, payload JSON, attempt count) |
| `Meta` | Key-value store (`last_pull_at`, `device_id`) |

### App state

| Table | Purpose |
|-------|---------|
| `AppConfigs` | Persistent per-device settings, never synced (API base URL, theme, box size, `remember_team_list_view` + saved `team_list_view` JSON (#461)) |
| `Favorites` | Starred Pokémon IDs |

---

## Schema Migrations

Migrations live in `app_database.dart` as a `MigrationStrategy`:

```
v1  Initial schema
v2  Form + sprite config columns on TeamSlots
v3  is_deleted + sync_status on all entities; format_label + sort_order on Teams
v4  PS import tracking fields
v5  AppConfigs table
v6  Favorites table
v7  6 contest stat columns on TeamSlots
v8  ribbons JSON + isMegaEvolved + hasGigantamax + isAlpha on TeamSlots
v9  PokemonInstances table + instance_id FK on TeamSlots
v10 gigantamax_enabled column on TeamSlots
v11 is_box boolean on Teams
v12 tera_type on TeamSlots
v13 Tags table + tag_ids on Teams and TeamFolders (#463)
v14 Ribbon IDs rewritten: pre-#490 IDs → today's, retired ones dropped (#491; data only)
```

---

## Repositories

Each repository wraps typed Drift queries:

| Repository | Methods |
|-----------|---------|
| `TeamRepository` | `watchAll()`, `watchById()`, `insert()`, `update()`, `softDelete()` |
| `TeamSlotRepository` | `watchForTeam()`, `upsert()`, `softDelete()` |
| `PokemonInstanceRepository` | `getChain()`, `getDirectChildren()`, CRUD |
| `SyncQueueRepository` | `enqueue()`, `fetchPending()`, `incrementAttempts()`, `delete()` |
| `TeamFolderRepository` | `watchAll()`, `getByRemoteId()`, `insert()`, `update()` (writes only the fields given), `delete()` |
| `TagRepository` | `watchAll()`, `findByName()`, `create()` (reuses a name ignoring case), `rename()` (false on a clash), `setColor()`, `reorder()`, `delete()` (strips the tag from every team and folder), `setTeamTags()`, `setFolderTags()`. Queues its own sync ops |

---

## Code Generation

After changing any table definition, regenerate Drift code:

```bash
dart run build_runner build --delete-conflicting-outputs
```

Generated files (`.g.dart`) are committed to the repo so no build step is needed to run the app.
