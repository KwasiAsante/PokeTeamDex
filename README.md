# PokeTeamDex

A full-featured Pokémon team builder and Pokédex browser built with Flutter. Supports offline-first team management with cloud sync, competitive format validation, Pokémon Showdown import/export, and deep Pokémon data browsing across all nine generations.

---

## Table of Contents

1. [Feature Overview](#feature-overview)
2. [Data Sources](#data-sources)
3. [Architecture Overview](#architecture-overview)
4. [Frontend — Flutter App](#frontend--flutter-app)
   - [Navigation & Routing](#navigation--routing)
   - [State Management](#state-management)
   - [Local Database (Drift)](#local-database-drift)
   - [Feature Modules](#feature-modules)
   - [Services Layer](#services-layer)
   - [Format Engine](#format-engine)
5. [Backend — FastAPI](#backend--fastapi)
   - [API Endpoints](#api-endpoints)
   - [Database Models](#database-models)
   - [Authentication](#authentication)
6. [Sync System](#sync-system)
   - [Push Phase](#push-phase)
   - [Pull Phase](#pull-phase)
   - [Conflict Resolution](#conflict-resolution)
7. [Data Flow Diagrams](#data-flow-diagrams)
8. [Local Development Setup](#local-development-setup)
9. [Deploying the Backend](#deploying-the-backend)
10. [Deploying the Frontend](#deploying-the-frontend)
11. [Testing](#testing)
12. [Project Structure](#project-structure)

---

## Feature Overview

| Area | Features |
|------|----------|
| **Pokédex** | Browse all 1000+ Pokémon, search/filter by gen/type/game, base stats, evolutions, forms, moves, abilities, locations, type effectiveness matrix |
| **Team Builder** | Create/edit teams in folder hierarchy; search, filter, sort and tag teams; 6-slot configuration with full stat preview, EV/IV grids, drag-reorder, format picker; responsive overflow menu for reorder actions on mobile; Save All Teams saves every team/box in a folder in one action with a live progress dialog |
| **Slot Config** | Ability, nature, held item, 4 moves (generation-aware), EV/IV, level, shiny, gender, friendship, ribbons, Mega/Dynamax/Gigantamax, contest stats, Pokémon identity chains |
| **Reference** | Moves, Items, Abilities, Types, Natures, Locations browsers; TM/HM/TR numbers per game on items, moves and learnsets |
| **Sync** | Offline-first — all data local; bidirectional push/pull sync to PostgreSQL backend |
| **Format Engine** | Pokémon Showdown learnset validation, generation-specific mechanics, 32 competitive formats |
| **PS Integration** | Import teams from `.txt`, export Showdown-format text, write to local PS teams directory |
| **Desktop** | System tray, native window management, persistent nav drawer |
| **Platforms** | iOS, Android, macOS, Windows, Linux, Web |

---

## Data Sources

| Source | What we use it for |
|--------|-------------------|
| [PokéAPI](https://pokeapi.co/docs/v2) | Pokémon species, base stats, types, abilities, moves, evolutions, locations, and all other Pokédex data |
| [PokéAPI Sprites](https://github.com/PokeAPI/sprites) | Front/back sprites and official artwork for every Pokémon and form, item icons and TM/HM/TR discs |
| [Pokémon Showdown data](https://play.pokemonshowdown.com/data/) | Learnsets, move stats, item data, ability data, and competitive format definitions |
| [Smogon/pokemon-showdown](https://github.com/smogon/pokemon-showdown) | Source repository for the PS data files pulled by `scripts/sync_ps_data.py` |
| [Smogon Sprites](https://github.com/smogon/sprites) | Animated and generation-specific sprites used in the team builder and slot config |
| [pkmn/smogon](https://github.com/pkmn/smogon) | Smogon competitive sets and analyses, fetched by the backend into the resolved Pokémon data |
| [PokéSprite](https://github.com/msikma/pokesprite) | 68×56 box icons (regular, shiny, female) for Generations 1–8, incl. Megas, Gigantamax and cosmetic forms. Sprite images © Nintendo/Creatures Inc./GAME FREAK Inc. (shiny box icons are community-made); code and data under the MIT License |
| [bamq/pokemon-sprites](https://github.com/bamq/pokemon-sprites) | Generation 9 box icons, from the [National Pokédex Version Delta Icon Dex](https://www.deviantart.com/mbcmechachu/art/National-Pokedex-Icon-Dex-824897934) by mbcmechachu and [its contributors](https://docs.google.com/spreadsheets/d/1kI_PDXnbghxjN2LBvxA6Pz-QqMYlVGN3Z1EivXOYwNY/edit?gid=0#gid=0), resized to PokéSprite's 68×56 canvas |

**Images** are served by the self-hosted sprite service (`sprites/`, #244), which imports these sources and picks one file per field; the backend puts its URLs in every response (`SpriteUrlsFull`, item `sprite`, `/misc`), and the app never builds an image URL itself except in the offline fallback (#360). See [`sprites/README.md`](sprites/README.md).

**Icons** come from PokéSprite (Gen 1–8) → bamq/pokemon-sprites (Gen 9) → PokéAPI's icon folders as a fallback for the few forms neither repo has (Legends Z-A Megas and the like). Both icon repos are hotlinked from raw.githubusercontent.com at a pinned commit SHA, via the name → icon map `shared/pokesprite_icons.json` generated by `scripts/build_icon_map.py` (see [scripts/README.md](scripts/README.md#build_icon_mappy) for the update procedure). bamq/pokemon-sprites has no licence file; using it is an accepted risk, and the app credits its artists in Settings → About → *Credits & data sources* (#231).

PS data is downloaded and trimmed by `scripts/sync_ps_data.py` and bundled into `shared/ps_data/` at the project root — the single source both the Flutter app and the backend read from (backend directly off disk via `PS_DATA_DIR`, Flutter from the bundled asset). The app doesn't download PS data at runtime: the backend merges it into its responses, and the bundled copy is only used for offline fallbacks, so a data update reaches the app with the next backend deploy (and the bundled copy with the next app release).

**TMs, HMs and TRs** (each machine's move and type per game) come from PokéAPI's CSVs at a pinned commit, built into `shared/machines.json` by `scripts/sync_machines.py` (see [scripts/README.md](scripts/README.md#sync_machinespy)). The backend reads it, the sprite service files a disc per game from it, and the app bundles it as an asset for its offline catalog and learnsets (#538), so nothing calls PokéAPI's `/machine`.

---

## Architecture Overview

```mermaid
graph TB
    subgraph Flutter App
        UI[Feature Screens]
        RV[Riverpod Providers]
        DB[(Drift / SQLite)]
        HIVE[(Hive caches)]
        SS[SyncService]
        WBF[withBackendFallback]
        PA[PokeApiRepository]
        PSD[PsDataService\nbundled shared/ data]
        AC[ApiClient]
    end

    subgraph Server["Server (Docker Compose)"]
        API[FastAPI backend]
        SPR[Sprite service]
    end

    PG[(PostgreSQL\nNeon in prod)]

    subgraph External
        POKEAPI[pokeapi.co]
        PS[Showdown / Smogon data]
        GIT[Sprite repos\nPokeAPI, PokeSprite, Showdown, …]
    end

    UI --> RV
    RV --> DB
    RV --> WBF
    WBF -->|backend first| AC
    WBF --> HIVE
    WBF -->|offline fallback| PA
    WBF -->|offline fallback| PSD
    PA --> HIVE
    PA --> POKEAPI

    SS --> DB
    SS --> AC
    AC --> API
    API --> PG
    API --> POKEAPI
    API --> PS
    API -->|image URLs| SPR
    SPR -->|imports| GIT
    UI -->|loads images| SPR
```

Pokémon, move, item and ability data come from the backend first (`withBackendFallback`: backend → Hive cache → offline rebuild from PokéAPI + bundled data). Teams live in Drift and sync to PostgreSQL through `SyncService`. See [`docs/architecture/data-flow.md`](docs/architecture/data-flow.md) for each screen's providers.

---

## Frontend — Flutter App

### Navigation & Routing

The app uses **GoRouter 18** with a `StatefulShellRoute` for persistent bottom navigation. The shell adapts to screen width automatically.

```mermaid
graph LR
    subgraph Shell["Adaptive Shell (ScaffoldWithNavBar)"]
        direction TB
        CN["< 600dp\nBottomNavigationBar"]
        MN["600–840dp\nNavigationRail"]
        EN["> 840dp\nNavigationDrawer"]
    end

    Shell --> B1["/pokedex\nPokédex"]
    Shell --> B2["/moves\nMoves"]
    Shell --> B3["/items\nItems"]
    Shell --> B4["/reference\nReference Hub"]
    Shell --> B5["/teams\nMy Teams"]

    B1 --> PD["/pokedex/:id\nPokémon Detail"]
    B2 --> MD["/moves/:name\nMove Detail"]
    B3 --> ID["/items/:name\nItem Detail"]
    B4 --> REF["Locations / Abilities\nTypes / Natures"]
    B5 --> TG["/teams/tags\nManage Tags"]
    B5 --> TD["/teams/:teamId\nTeam Detail"]
    TD --> SP["/teams/:teamId/pick/:slot\nSlot Picker"]
    TD --> SC["/teams/:teamId/config/:slot\nSlot Config"]
```

**Auth redirect**: GoRouter redirect guard checks `authTokenProvider`. Unauthenticated users can browse everything locally; sync-requiring actions redirect to `/login`.

### State Management

All state flows through **Riverpod 3**. Providers are composed hierarchically:

```mermaid
graph TD
    AP[appDatabaseProvider\nAppDatabase]
    AC[apiClientProvider\nDio]
    AK[authTokenProvider\nString?]
    IP[isOnlineProvider\nStream bool]

    AP --> TR[teamRepositoryProvider]
    AP --> SR[slotRepositoryProvider]
    AP --> SQ[syncQueueProvider]

    TR --> TP[teamListProvider\nStream-List-Team]
    SR --> SLP[slotListProvider\nStream-List-Slot]

    AC --> AKC[authApiClient]
    AC --> TSA[teamSyncApiProvider]

    AK --> SYNC[syncServiceProvider]
    IP --> SYNC
    TSA --> SYNC

    AP --> FMT[formatServiceProvider\nFormatService]
    FMT --> AFP[allFormatsProvider\nFuture-List-GameFormat]
    FMT --> SVP[slotValidationProvider\nFuture-SlotValidation]
```

Key provider patterns used:
- **`StreamProvider`** — live DB queries via Drift (team list, slot list, folders)
- **`FutureProvider`** — one-shot async data (format lists, learnsets, PokéAPI calls)
- **`FutureProvider.autoDispose.family`** — per-slot/per-Pokémon data that disposes when not in view
- **`Notifier`** — mutable state (pending sync count, connectivity status)

### Local Database (Drift)

Drift provides a type-safe SQLite ORM with code generation. The database uses **schema v14** with 10 tables.

```mermaid
erDiagram
    TeamFolders {
        int id PK
        string name
        string remoteId
        int sortOrder
        string tagIds
        bool isDeleted
        string syncStatus
        datetime createdAt
        datetime updatedAt
    }

    Teams {
        int id PK
        int folderId FK
        string name
        string remoteId
        string formatLabel
        bool isBox
        int sortOrder
        string tagIds
        bool isDeleted
        string syncStatus
        datetime createdAt
        datetime updatedAt
    }

    Tags {
        int id PK
        string name
        string remoteId
        int color
        int sortOrder
        datetime createdAt
        datetime updatedAt
    }

    TeamSlots {
        int id PK
        int teamId FK
        int instanceId FK
        int slot
        int pokemonId
        string nickname
        string formName
        int level
        string gender
        bool isShiny
        int friendship
        string abilityName
        string natureName
        string heldItemName
        string move1
        string move2
        string move3
        string move4
        int evHp
        int evAtk
        int evDef
        int evSpa
        int evSpd
        int evSpe
        int ivHp
        int ivAtk
        int ivDef
        int ivSpa
        int ivSpd
        int ivSpe
        string ribbons
        bool isMegaEvolved
        bool hasGigantamax
        bool gigantamaxEnabled
        bool isAlpha
        string teraType
        int contestCool
        int contestBeautiful
        int contestCute
        int contestClever
        int contestTough
        int contestSheen
        bool isDeleted
        string syncStatus
        datetime createdAt
        datetime updatedAt
    }

    PokemonInstances {
        int id PK
        int pokemonId
        int parentInstanceId FK
        string nicknameAliases
        string inheritedRibbons
        string remoteId
        datetime createdAt
        datetime updatedAt
    }

    PendingSyncOps {
        int id PK
        string operation
        string entityType
        string entityId
        string payload
        int attempts
        datetime createdAt
    }

    Favorites {
        int id PK
        int pokemonId
    }

    Meta {
        string key PK
        string value
    }

    AppConfigs {
        string key PK
        string value
    }

    TeamFolders ||--o{ Teams : "contains"
    Tags }o--o{ Teams : "tagIds"
    Tags }o--o{ TeamFolders : "tagIds"
    Teams ||--o{ TeamSlots : "has"
    PokemonInstances ||--o{ TeamSlots : "linked to"
    PokemonInstances ||--o{ PokemonInstances : "parent of"
```

**Migrations** run in sequence inside `AppDatabase`:

| Version | Change |
|---------|--------|
| v1 | Initial: Teams, TeamSlots, TeamFolders, PendingSyncOps, Meta |
| v2 | Slot form + sprite config columns |
| v3 | `is_deleted`, `sync_status` on all entities; `format_label`, `sort_order` on teams |
| v4 | PS import tracking fields |
| v5 | AppConfigs table |
| v6 | Favorites table |
| v7 | Contest stat columns (6×) on TeamSlots |
| v8 | Ribbons JSON column; Mega/Dynamax/Alpha booleans |
| v9 | PokemonInstances table; `instance_id` FK on TeamSlots |
| v10 | `gigantamax_enabled` on TeamSlots |
| v11 | `is_box` on Teams |
| v12 | `tera_type` on TeamSlots |
| v13 | Tags table; `tag_ids` on Teams and TeamFolders (#463) |
| v14 | Stored ribbon IDs rewritten to the #490 catalog (data only, #491) |

### Feature Modules

Each feature lives in `lib/features/<name>/` with a consistent internal structure:

```
lib/features/<name>/
├── presentation/          # Screens + widgets
│   ├── <name>_screen.dart
│   └── widgets/
├── providers/             # Riverpod providers (business logic)
└── data/                  # Static data / models (where applicable)
```

| Feature | Key Screens | Notes |
|---------|-------------|-------|
| `pokedex` | `PokedexScreen`, `PokemonDetailScreen` | Tabs: Overview, Stats, Abilities, Moves, Evolutions, Forms, Locations; Hero animation on sprite |
| `teams` | `TeamsScreen`, `TeamDetailScreen`, `SlotPickerScreen`, `SlotConfigScreen`, `ManageTagsScreen` | Full team builder; team list search/filter/sort/tags; wide layout shows slot config panel inline; move picker shows the format's TM numbers |
| `moves` | `MovesScreen`, `MoveDetailScreen` | Type filter, damage class filter, Z/Max/G-Max chips; TMs/HMs/TRs per game |
| `items` | `ItemsScreen`, `ItemDetailScreen` | Pocket filter, Gen filter, machine type filter, search by move taught, sort toggle |
| `abilities` | `AbilitiesScreen`, `AbilityDetailScreen` | Gen filter |
| `types` | `TypesScreen` | 18×18 effectiveness matrix |
| `locations` | `LocationsScreen`, `LocationDetailScreen` | Region browser, version filter |
| `natures` | `NaturesScreen` | 25 natures table |
| `reference` | `ReferenceHubScreen` | Hub for Locations, Abilities, Types, Natures |
| `auth` | `LoginScreen`, `RegisterScreen` | JWT, keyboard submit, sync on login |
| `settings` | `SettingsScreen`, `SyncMonitorScreen` | Theme, accent colour, API URL, sync history |

### Services Layer

```
lib/services/
├── api/
│   ├── api_client.dart          # Dio instance + auth header; base URL kept in memory; /pokemon/* request limit
│   ├── auth_api.dart            # login / register HTTP calls
│   └── team_sync_api.dart       # push / pull endpoint wrappers
├── connectivity/
│   └── connectivity_provider.dart  # Stream<bool> via connectivity_plus
├── firebase/
│   └── fcm_service.dart         # Push notifications for app updates (Android, iOS, macOS)
├── format/
│   ├── format_service.dart      # Loads assets/data/ps/formats.json; format lookup
│   ├── format_models.dart       # GameFormat, GenerationMechanics, PsMoveEntry…, machine helpers
│   ├── format_providers.dart    # Riverpod providers for formats + slot validation
│   └── slot_validator.dart      # SlotValidation — move/item/ability legality flags
├── pokeapi/
│   ├── poke_api_client.dart     # Dio for pokeapi.co
│   ├── poke_api_repository.dart # fetchPokemon, fetchSpecies, fetchEncounters, fetchMove/fetchItem (memoized)…
│   ├── poke_api_cache.dart      # Hive TTL cache (24h lists, 7d details)
│   ├── poke_api_providers.dart  # Riverpod providers
│   └── models/                  # PokemonEntry, PokemonSpeciesEntry, MoveEntry, ItemEntry, …
├── pokemon_resolved/             # Backend-resolved Pokémon data infra: repository + models
│   ├── models.dart              # AbilityInfo, MoveSummary, SpriteUrlsFull, PokemonResolvedBackendResponse
│   ├── pokemon_backend_repository.dart   # HTTP calls to GET /pokemon/{id}/resolved + sub-endpoints + catalog fetches
│   ├── pokemon_resolved_providers.dart   # lazy moves/varieties/forms/flavor-text providers (each via withBackendFallback)
│   ├── self_hosted_sprites.dart # Sprite service URL → upstream fallback URL
│   └── sprite_url_builder.dart  # Offline-only sprite URL builder (mirrors the backend's)
│                                  # (resolvedPokemonProvider itself lives in features/pokedex/providers/)
├── catalog/                      # Dart models for GET /moves, /items, /abilities, /misc
│   ├── catalog_models.dart      # BackendMoveEntry, BackendItemEntry (+ machines), BackendAbilityEntry, BackendMiscEntry
│   ├── catalog_offline_merge.dart  # Client-side replication of CatalogService's PokéAPI+PS merge for offline fallback
│   └── misc_providers.dart      # /misc/{category} + ribbon sprites
├── util/
│   └── backend_provider_utils.dart  # withBackendFallback<T>() — backend/cache/offline-fallback contract + stale-while-revalidate
├── ps_data/
│   ├── ps_data_service.dart     # Raw shared/ps_data/ (and shared/machines.json) access for offline fallbacks
│   └── ps_data_providers.dart   # psDataServiceProvider
├── sync/
│   ├── sync_service.dart        # Push + pull orchestration
│   ├── sync_providers.dart      # Riverpod wrappers + sync trigger helper
│   ├── background_sync.dart     # One sync run for the Android WorkManager task
│   └── sync_status.dart         # SyncResult, SyncPhase enums
├── tray/
│   └── tray_service.dart        # System tray icon + menu (desktop only)
├── update/
│   ├── update_service.dart      # GitHub releases API check + semver compare
│   ├── update_info.dart         # UpdateInfo data class (version + per-platform URLs)
│   └── update_provider.dart     # updateCheckProvider FutureProvider<UpdateInfo?> (null on web)
└── logs/
    └── logs_server_output.dart  # Buffered log forwarder → backend /logs/device
```

### Format Engine

The format engine validates team slots against competitive Pokémon Showdown rules across all nine generations.

- **`FormatService`** loads the 32 hand-curated formats from `assets/data/ps/formats.json` and maps each to a generation and, for game formats, a version group.
- **Learnsets and legality** come from the backend: `GET /pokemon/moves/{id}?gen=N` already merges PokéAPI and Showdown learnsets (event, egg, tutor and prior-evolution moves), and `slotValidationProvider` checks moves, ability and item against it and the gen-filtered catalogs.
- **Offline**, `PsDataService` (`lib/services/ps_data/`) reads the same Showdown files bundled with the app and rebuilds those responses client-side. Nothing is downloaded at runtime: the bundled copy changes with an app release.

**PS Data files** (in `shared/ps_data/` at the project root, populated by `scripts/sync_ps_data.py`, plus `assets/data/ps/formats.json` which is manually curated):

| File | Contents |
|------|----------|
| `learnset_1.json` … `learnset_9.json` | Per-generation, per-Pokémon move lists (method, level, `via_prevo`) |
| `pokedex.json` / `pokedex-gen-overrides.json` | Species/variety base data + per-gen stat/type/ability overrides |
| `moves.json` | All move stats (type, power, accuracy, PP, Z/Max data) |
| `items.json` | All items (generation introduced, Mega stone / Z-crystal mapping) |
| `abilities.json` | All abilities (name, generation introduced) |
| `formats-data.json` | Per-format tier/banlist data |
| `version.json` | SHA-256 of each file (served by `GET /ps-data/version`) |
| `assets/data/ps/formats.json` | 32 competitive format definitions (manually curated, not PS-generated) |

**Generation mechanics** enforced by `GenerationMechanics.forGen(n)`:

| Gen | No Abilities | No Held Items | DVs (max 15) | 5 Stats | Stat Exp | No Shiny |
|-----|:-----------:|:-------------:|:------------:|:-------:|:--------:|:--------:|
| 1   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| 2   | ✓ | — | ✓ | — | ✓ | — |
| 3+  | — | — | — | — | — | — |

---

## Backend — FastAPI

The backend is a stateless FastAPI service. It stores nothing beyond what the client sends — all team data is owned by the client and synced to PostgreSQL.

### API Endpoints

```mermaid
graph LR
    subgraph Auth
        A1["POST /auth/register"]
        A2["POST /auth/login"]
    end

    subgraph Folders
        F1["GET /folders"]
        F2["POST /folders"]
        F3["PATCH /folders/:id"]
        F4["DELETE /folders/:id"]
    end

    subgraph Teams
        T1["GET /teams"]
        T2["POST /teams"]
        T3["GET /teams/:id"]
        T4["PATCH /teams/:id"]
        T5["DELETE /teams/:id"]
        T6["GET /teams/:id/slots"]
        T7["GET / PUT / DELETE /teams/:id/slots/:n"]
        T8["GET /slots/:id"]
    end

    subgraph Sync["Sync — primary"]
        S1["GET /sync/pull?since="]
        S2["POST /sync/push"]
    end

    subgraph PSData["PS Data"]
        P1["GET /ps-data/version"]
        P2["GET /ps-data/file/:name"]
    end

    subgraph Instances
        I1["GET /instances"]
        I2["GET /instances/:id"]
        I3["PATCH /instances/:id"]
        I4["DELETE /instances/:id"]
    end

    subgraph Pokemon["Pokémon Data Resolution"]
        PR1["GET /pokemon/:id/resolved"]
        PR2["GET /pokemon/varieties/:id"]
        PR3["GET /pokemon/forms/:id"]
        PR4["GET /pokemon/smogon/:id"]
        PR5["GET /pokemon/moves/:id?gen="]
        PR6["GET /pokemon/flavor-text/:id"]
    end

    subgraph Catalog["Catalog — moves/items/abilities"]
        C1["GET /moves"]
        C2["GET /moves/:id_or_name"]
        C3["GET /items"]
        C4["GET /items/:id_or_name"]
        C5["GET /abilities"]
        C6["GET /abilities/:id_or_name"]
    end

    subgraph Misc["Misc — ribbons, marks, …"]
        M1["GET /misc"]
        M2["GET /misc/:category"]
        M3["GET /misc/:category/:name"]
    end

    subgraph Logs
        L1["POST /logs/device"]
    end

    subgraph Admin
        AD1["POST /admin/notify-update"]
        AD2["GET /admin/version"]
        AD3["DELETE /admin/cache/pokemon"]
        AD4["DELETE /admin/cache/catalog"]
        AD5["DELETE /admin/cache/misc"]
    end

    subgraph Health
        H1["GET /health"]
    end
```

Every endpoint, with request and response schemas, is described in [`backend/README.md`](backend/README.md#key-endpoints) and in the API's own `/docs` (served when `DEBUG=true`).

**POST /sync/push** is the primary write endpoint. It accepts a batch of operations that can cross-reference each other by `client_local_id`:

```json
{
  "ops": [
    { "type": "folder_create", "client_local_id": "folder-abc", "name": "Competitive" },
    { "type": "team_create",   "client_local_id": "team-xyz",
      "folder_client_local_id": "folder-abc", "name": "Rain Team", "format_label": "gen9vgc2024" },
    { "type": "slot_upsert",   "team_client_local_id": "team-xyz",
      "slot": 1, "pokemon_id": 6, "level": 50 }
  ]
}
```

Response resolves `client_local_id` → `remote_id` mappings so the app can update its local records:

```json
{
  "created": [
    { "entity_type": "folder", "client_local_id": "folder-abc", "remote_id": 42 },
    { "entity_type": "team",   "client_local_id": "team-xyz",   "remote_id": 17 }
  ]
}
```

**GET /sync/pull?since=2026-01-01T00:00:00Z** returns all entities changed after the given timestamp:

```json
{
  "tags":    [...],
  "folders": [...],
  "teams":   [...],
  "instances": [...],
  "slots":   [...]
}
```

### Database Models

```mermaid
erDiagram
    User {
        int id PK
        string email UK
        string hashed_password
        datetime created_at
    }

    Tag {
        int id PK
        int user_id FK
        string name
        int color
        int sort_order
        bool is_deleted
        datetime updated_at
    }

    TeamFolder {
        int id PK
        int user_id FK
        string name
        int sort_order
        int_array tag_ids
        bool is_deleted
        datetime created_at
        datetime updated_at
    }

    Team {
        int id PK
        int user_id FK
        int folder_id FK
        string name
        string format_label
        int sort_order
        bool is_box
        int_array tag_ids
        bool is_deleted
        datetime created_at
        datetime updated_at
    }

    TeamSlot {
        int id PK
        int team_id FK
        int instance_id FK
        int slot
        int pokemon_id
        string nickname
        string form_name
        int level
        string ability_name
        string nature_name
        string held_item_name
        string move1_to_move4
        int ev_hp_to_ev_spe
        int iv_hp_to_iv_spe
        string ribbons
        bool is_mega_evolved
        bool gigantamax_enabled
        string tera_type
        int contest_cool_to_sheen
        bool is_deleted
        datetime updated_at
    }

    PokemonInstance {
        int id PK
        int user_id FK
        int parent_instance_id FK
        int pokemon_id
        string nickname_aliases
        string inherited_ribbons
        bool is_deleted
        datetime updated_at
    }

    User ||--o{ Tag : owns
    User ||--o{ TeamFolder : owns
    User ||--o{ Team : owns
    User ||--o{ PokemonInstance : owns
    TeamFolder ||--o{ Team : groups
    Team ||--o{ TeamSlot : contains
    PokemonInstance ||--o{ TeamSlot : "linked to"
    PokemonInstance ||--o{ PokemonInstance : "parent of"
```

Two cache tables sit beside these: `pokemon_resolved` (`/pokemon/{id}/resolved` per Pokémon and gen) and `catalog_cache` (moves, items, abilities and the last good `/misc` answers), both JSONB with a 7-day TTL.

### Authentication

JWT-based auth using `PyJWT` (HS256) with bcrypt password hashing:

```mermaid
sequenceDiagram
    participant App
    participant API
    participant DB

    App->>API: POST /auth/register {email, password}
    API->>DB: INSERT user (bcrypt hash)
    API-->>App: {access_token, token_type}

    App->>API: POST /auth/login {email, password}
    API->>DB: SELECT user WHERE email=?
    API->>API: bcrypt.verify(password, hash)
    API-->>App: {access_token, token_type}

    App->>API: Any protected route\nAuthorization: Bearer <token>
    API->>API: JWT decode + user_id extraction
    API-->>App: Response data
```

Token lifetime: **30 days** (configurable via `ACCESS_TOKEN_EXPIRE_MINUTES`).

---

## Sync System

The sync system is **offline-first**: every mutation writes to local Drift DB first and enqueues a `PendingSyncOp`. The engine drains the queue whenever connectivity is available.

```mermaid
flowchart TD
    MUT[User mutates data\ncreate / update / delete]
    DB[(Local Drift DB)]
    Q[(PendingSyncOps\nqueue)]
    TRIG{Sync trigger}
    PUSH[Push Phase\n_drain]
    PULL[Pull Phase\n_pull]
    API["POST /sync/push"]
    PUAPI["GET /sync/pull"]
    REMAP[Update remoteIds\nin local DB]
    MERGE[Merge remote changes\ninto local DB]
    META[Update Meta\nlast_pull_at]

    MUT --> DB
    MUT --> Q

    TRIG -->|connectivity restored| PUSH
    TRIG -->|15-min in-process timer| PUSH
    TRIG -->|WorkManager 1-hr, Android| PUSH
    TRIG -->|foreground resume| PUSH
    TRIG -->|manual Sync Now| PUSH

    PUSH --> API
    API -->|created remoteId mappings| REMAP
    REMAP --> PULL
    PULL --> PUAPI
    PUAPI -->|tags + folders + teams + instances + slots| MERGE
    MERGE --> META
```

### Push Phase

```mermaid
flowchart TD
    FETCH[Fetch all PendingSyncOps]
    FILTER[Discard ops with\nattempts >= 5]
    HEAL[Heal orphans:\nenqueue missing creates]
    BUILD[Build op dicts\nresolve client_local_ids]
    SEND["POST /sync/push"]
    OK{200 OK?}
    REMAP[Apply remoteId\nmappings to local entities]
    DELETE[Delete completed\nops from queue]
    INCR[Increment attempts\nkeep in queue for retry]

    FETCH --> FILTER --> HEAL --> BUILD --> SEND
    SEND --> OK
    OK -->|yes| REMAP --> DELETE
    OK -->|network error| INCR
    OK -->|malformed op| DELETE
```

**Orphan healing**: if a `slot_upsert` is in the queue but the parent team already has a `remoteId` (create already pushed), the slot op references the `remoteId` directly. If the team create is still pending, both ops travel in the same batch and cross-reference via `client_local_id`.

### Pull Phase

```mermaid
flowchart TD
    LAST[Read last_pull_at\nfrom Meta table]
    REQ["GET /sync/pull?since=last_pull_at"]
    TAGS[Merge tags\nfolders and teams refer to them]
    FOLDERS[Merge folders\nlast-write-wins on updated_at]
    TEAMS[Merge teams\nlast-write-wins]
    INST[Merge instances\nresolve parent chain]
    SLOTS[Merge slots\nlink instance records]
    UPDATE[Update Meta\nlast_pull_at = now]

    LAST --> REQ
    REQ --> TAGS --> FOLDERS --> TEAMS --> INST --> SLOTS --> UPDATE
```

### Conflict Resolution

| Scenario | Resolution |
|----------|-----------|
| Same entity edited locally and remotely | Remote wins if `remote.updated_at > local.updated_at` |
| Entity deleted remotely, edited locally | Remote deletion wins — local entity hard-deleted |
| Entity created locally, not yet on remote | Stays local; next push will create it |
| Entity deleted locally, edited remotely | Local deletion in queue takes precedence |
| Folder deleted remotely with teams inside | Cascade: local teams + slots hard-deleted |

---

## Data Flow Diagrams

### Opening a Team

```mermaid
sequenceDiagram
    participant User
    participant TeamsScreen
    participant Riverpod
    participant Drift
    participant SyncService

    User->>TeamsScreen: Navigate to My Teams tab
    TeamsScreen->>Riverpod: watch(teamListProvider)
    Riverpod->>Drift: SELECT * FROM teams WHERE is_deleted=0
    Drift-->>Riverpod: Stream of List-Team
    Riverpod-->>TeamsScreen: Re-render with teams

    User->>TeamsScreen: Pull to refresh
    TeamsScreen->>SyncService: run(token)
    SyncService->>SyncService: push pending ops + pull remote changes
    SyncService->>Drift: Upsert remote changes
    Drift-->>Riverpod: Stream emits updated list
    Riverpod-->>TeamsScreen: Re-render
```

### Configuring a Slot

```mermaid
sequenceDiagram
    participant User
    participant SlotConfig
    participant Riverpod
    participant Backend
    participant Drift
    participant SyncService

    User->>SlotConfig: Open slot config screen
    SlotConfig->>Riverpod: watch(resolvedPokemonProvider(id, gen))
    Riverpod->>Backend: GET /pokemon/{id}/resolved?gen (or Hive cache)
    Backend-->>Riverpod: types, stats, abilities, SpriteUrlsFull
    SlotConfig->>Riverpod: watch(pokemonMovesProvider(id, gen))
    Riverpod->>Backend: GET /pokemon/moves/{id}?gen — PS learnset already merged
    Backend-->>Riverpod: Legal moves (+ TM numbers per game)
    SlotConfig->>Riverpod: watch(slotValidationProvider)
    Riverpod-->>SlotConfig: Move/ability/item violations

    User->>SlotConfig: Edit EVs, moves, nature, etc.
    User->>SlotConfig: Tap Save
    SlotConfig->>Drift: UPDATE team_slots SET ...
    SlotConfig->>Drift: INSERT pending_sync_ops (slot_upsert)
    Drift-->>Riverpod: Stream emits updated slot
    SlotConfig->>SyncService: trigger background sync
```

### Pokémon Data Loading

```mermaid
flowchart TD
    REQ["resolvedPokemonProvider(id, gen)"]
    FRESH{Fresh Hive entry?\nbackend_fallback_cache}
    BG["Return it; once per session\nrefresh from the backend\nin the background"]
    API["GET /pokemon/{id}/resolved"]
    OK{Backend OK?}
    STORE[Cache 7 days]
    STALE{"Cached entry\n≤ 24 h past expiry?"}
    ONLINE{Online?}
    OFF["Rebuild from PokéAPI +\nbundled PS data; cache 24 h"]
    ERR[BackendUnavailableException]
    RETURN[Return to the widget]

    REQ --> FRESH
    FRESH -->|yes| BG --> RETURN
    FRESH -->|no| API --> OK
    OK -->|yes| STORE --> RETURN
    OK -->|no| STALE
    STALE -->|yes| RETURN
    STALE -->|no| ONLINE
    ONLINE -->|yes| OFF --> RETURN
    ONLINE -->|no| ERR
```

Every catalog and resolver provider uses this contract (`withBackendFallback`, `lib/services/util/`); only `resolvedPokemonProvider`, `pokemonVarietiesProvider` and `pokemonFormsProvider` use the background refresh (#496), which is what keeps the team screens from re-fetching every slot on each start.

---

## Local Development Setup

### Prerequisites

- Flutter **3.50.1** (the version CI pins; `pubspec.lock` is resolved with it), Dart ≥ 3.11.5
- Docker + Docker Compose
- Python 3.12+ (for the PS data sync script)

### 1. Clone and install Flutter dependencies

```bash
git clone https://github.com/KwasiAsante/PokeTeamDex.git
cd poke_team_dex
flutter pub get
```

### 2. Start the backend

```bash
cd backend
cp .env.example .env          # Fill in SECRET_KEY (any random string for dev)
docker compose up -d          # PostgreSQL on :5432, FastAPI on :8009, sprite service on :8010
```

The `start.sh` entrypoint runs `alembic upgrade head` automatically before starting uvicorn.

### 3. Populate PS data (one-time)

```bash
pip install -r scripts/requirements.txt
python scripts/sync_ps_data.py
```

This downloads trimmed Pokémon Showdown JSON files into `shared/ps_data/` — read directly by the backend and bundled into the Flutter app. The files are committed, so this is only needed to refresh them. `shared/machines.json` (TMs/HMs/TRs) is refreshed the same way with `python scripts/sync_machines.py`.

### 4. Regenerate Drift code after schema changes

```bash
dart run build_runner build --delete-conflicting-outputs
```

### 5. Run the app

```bash
flutter run                    # Auto-selects connected device / emulator
flutter run -d chrome          # Web
flutter run -d macos           # macOS desktop
```

Point the app at your local backend: **Settings → API Base URL** → `http://localhost:8009`.

### Environment Variables (backend)

| Variable | Description | Example |
|----------|-------------|---------|
| `DATABASE_URL` | Async PostgreSQL connection string | `postgresql+asyncpg://dev:dev@db:5432/poketeamdex` |
| `SECRET_KEY` | JWT signing secret — use a long random string in production | `openssl rand -hex 32` |
| `ALGORITHM` | JWT algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Token lifetime | `43200` (30 days) |
| `PUBLIC_BASE_URL` | Public scheme + host for `/pokemon` navigation URLs; set it behind a TLS-terminating proxy (empty = from the request) | `https://poketeamdex.duckdns.org` |
| `SPRITE_SERVICE_URL` | The sprite service; empty = upstream URLs built by the backend | `http://sprites:8010` |
| `NOTIFY_UPDATE_SECRET` | Secret for the `/admin` endpoints and the release notify call | random string |

The full list is in [`backend/README.md`](backend/README.md#environment-variables).

---

## Deploying the Backend

The backend is a stateless FastAPI service that can be deployed anywhere Docker runs.

### Docker Compose (self-hosted / VPS)

`start.sh` runs `alembic upgrade head` automatically before uvicorn starts — **you never need to run migrations manually**. The production compose file (`docker-compose.prod.yml`) runs the API container and the self-hosted sprite service (`sprites/`, see [`sprites/README.md`](sprites/README.md)); PostgreSQL is an external service configured via `DATABASE_URL` in `.env.prod`. Production uses [Neon](https://neon.com). See [`backend/SETUP.md`](backend/SETUP.md) for the connection-string format and dump/restore steps.

```bash
cd backend
# First deploy: copy and fill in the env file
cp .env.prod.example .env.prod   # set DATABASE_URL, SECRET_KEY, etc.

# Every deploy (first or subsequent):
docker compose -f docker-compose.prod.yml down
docker compose -f docker-compose.prod.yml up -d

# Verify
curl http://localhost:8000/health
# → {"status": "ok"}
```

> **Local dev** uses `docker-compose.yml` (no suffix), which also spins up a `postgres:16` container so no external DB is needed.

### Railway / Render / Fly.io

1. Point the platform at the `backend/` directory (it has a `Dockerfile`)
2. Set the environment variables in the platform dashboard:
   - `SECRET_KEY`
   - `DATABASE_URL` (the platform's managed PostgreSQL URL)
3. `start.sh` runs migrations then starts the server automatically — no extra step needed:

```bash
# backend/start.sh (runs automatically on container start)
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
```

### Alembic Migrations

| Migration | Description |
|-----------|-------------|
| `0001_initial_schema` | Users, teams, folders, slots |
| `0002_nullable_folder` | `folder_id` nullable on teams |
| `0003_add_is_deleted` | Soft-delete + sync status columns |
| `0004_pokemon_instances` | PokemonInstances table |
| `0005_full_slot_config` | All slot config columns (ribbons, contest stats, gimmicks) |
| `0006_add_format_label_to_teams` | `format_label` column on teams |
| `0007_add_tera_type_to_slots` | `tera_type` column on TeamSlots |
| `0008_add_sort_order_and_is_box` | `sort_order` on Teams/TeamFolders; `is_box` on Teams |
| `0009_add_pokemon_resolved` | `pokemon_resolved` cache table (server-side aggregation cache, 7-day TTL) |
| `0010_add_catalog_cache` | `catalog_cache` table — same JSONB + 7-day TTL pattern, for `GET /moves`/`/items`/`/abilities` |
| `0011_add_tags` | `tags` table; `tag_ids` on teams and team folders (#462) |
| `0012_ribbon_ids` | Stored ribbon IDs rewritten to the #490 catalog (data only, #491) |

```bash
cd backend
alembic upgrade head      # Apply all pending migrations
alembic downgrade -1      # Roll back one step
alembic history           # Show applied migrations
alembic current           # Show current revision
```

### Updating PS Data

When Pokémon Showdown releases format updates, run:

```bash
python scripts/sync_ps_data.py
git add shared/ps_data/
git commit -m "chore: update PS data"
# Redeploy the backend: it serves the new data at once. The app's bundled
# copy (offline fallback only) updates with the next app release.
```

---

## Deploying the Frontend

Web, Android, Windows, and Linux release builds are fully automated via GitHub Actions — no manual steps needed after pushing a version tag.

### Web — Firebase Hosting

Deployed automatically to **https://poketeamdex.web.app** on every push to `main` and on every `v*.*.*` tag (`deploy-web.yml`).

### Android — APK

Built and uploaded to the GitHub Release automatically on every version tag. Signed with the keystore stored in GitHub Secrets.

```bash
# Manual build (if needed)
flutter build apk --release
# Output: build/app/outputs/flutter-apk/app-release.apk
```

### Windows — MSI + EXE

Both installers built on every version tag and uploaded to the GitHub Release automatically (`release.yml`).

> **Known issue #96**: the MSI "Launch after Finish" checkbox does not start the app. Use the EXE installer as the primary Windows download.

### Linux — tar.gz, AppImage, Flatpak

Three artifacts are built and uploaded to every GitHub Release automatically (`release.yml`). To build manually:

#### Prerequisites

```bash
sudo apt-get install -y \
  clang cmake ninja-build pkg-config libgtk-3-dev libx11-dev libxi-dev liblzma-dev \
  libfuse2 flatpak flatpak-builder

flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user --noninteractive flathub org.freedesktop.Platform//24.08 org.freedesktop.Sdk//24.08
```

#### 1. Build the Flutter bundle

```bash
flutter build linux --release
```

The system tray comes from `tray_manager` 0.9, built on `nativeapi`: its C++ is compiled during this build against GTK 3, X11 and Xi (the `-dev` packages above), and the tray icon is a StatusNotifierItem over D-Bus. Nothing extra is bundled. GNOME shows it only with the AppIndicator extension (enabled on Ubuntu); KDE and most other desktops show it as-is.

#### 2. Package tar.gz

Includes a `.desktop` file, app icon, and `install.sh` for desktop integration.

```bash
TAG=v1.0.8   # replace with actual tag
BUNDLE=build/linux/x64/release/bundle
cp linux/flatpak/io.github.KwasiAsante.PokeTeamDex.desktop "$BUNDLE/"
cp assets/images/app_icon.png "$BUNDLE/io.github.KwasiAsante.PokeTeamDex.png"
cp linux/install.sh "$BUNDLE/install.sh"
chmod +x "$BUNDLE/install.sh"
cd "$BUNDLE" && tar -czf ~/PokeTeamDex-$TAG-linux-x64.tar.gz . && cd -
```

After extracting, users run `./install.sh` once to register the app in their launcher.

#### 3. Build AppImage

Requires `libfuse2`. Run `appimagetool` with `APPIMAGE_EXTRACT_AND_RUN=1` if FUSE is unavailable.

```bash
TAG=v1.0.8
wget -q "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage" \
  -O /tmp/appimagetool
chmod +x /tmp/appimagetool

mkdir -p /tmp/PokeTeamDex.AppDir
cp -r build/linux/x64/release/bundle/. /tmp/PokeTeamDex.AppDir/

printf '#!/bin/bash\nSELF=$(readlink -f "$0")\nHERE=$(dirname "$SELF")\nexec "$HERE/poke_team_dex" "$@"\n' \
  > /tmp/PokeTeamDex.AppDir/AppRun
chmod +x /tmp/PokeTeamDex.AppDir/AppRun

printf '[Desktop Entry]\nName=PokeTeamDex\nExec=poke_team_dex\nIcon=io.github.KwasiAsante.PokeTeamDex\nType=Application\nCategories=Game;\n' \
  > /tmp/PokeTeamDex.AppDir/io.github.KwasiAsante.PokeTeamDex.desktop
cp assets/images/app_icon.png /tmp/PokeTeamDex.AppDir/io.github.KwasiAsante.PokeTeamDex.png
ln -sf io.github.KwasiAsante.PokeTeamDex.png /tmp/PokeTeamDex.AppDir/.DirIcon

APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 /tmp/appimagetool \
  /tmp/PokeTeamDex.AppDir ~/PokeTeamDex-$TAG-x86_64.AppImage
```

To run: `chmod +x PokeTeamDex-*.AppImage && ./PokeTeamDex-*.AppImage`. Double-click in a file manager requires `libfuse2` installed on the host.

#### 4. Build Flatpak

The manifest packages the bundle from step 1 into the `org.freedesktop.Platform` 24.08 runtime; there are no extra modules to build. For the tray it grants `--talk-name=org.kde.StatusNotifierWatcher` and `--own-name=org.kde.StatusNotifierItem-2-1` (the app is PID 2 in the sandbox).

```bash
TAG=v1.0.8

# Route all output through /tmp (ext4) so rofiles-fuse overlay works correctly.
# Required when the project directory is on NTFS/exFAT/FUSE-mounted storage.
flatpak-builder --user --force-clean \
  --state-dir=/tmp/poke-flatpak-state \
  --repo=/tmp/poke-flatpak-repo \
  /tmp/poke-flatpak-build \
  linux/flatpak/manifest.yml
flatpak build-bundle /tmp/poke-flatpak-repo ~/PokeTeamDex-$TAG.flatpak \
  io.github.KwasiAsante.PokeTeamDex

# Clean up build artefacts
rm -rf /tmp/poke-flatpak-state /tmp/poke-flatpak-repo /tmp/poke-flatpak-build
```

To install: `flatpak install PokeTeamDex-*.flatpak`  
To run: `flatpak run io.github.KwasiAsante.PokeTeamDex`

> **Note**: if your project directory is on a native ext4/btrfs filesystem, you can omit the `--state-dir`/`--repo` overrides and build in-place using `--disable-rofiles-fuse` instead.

#### 5. Upload to GitHub Release

```bash
TAG=v1.0.8
gh release upload $TAG \
  ~/PokeTeamDex-$TAG-linux-x64.tar.gz \
  ~/PokeTeamDex-$TAG-x86_64.AppImage \
  ~/PokeTeamDex-$TAG.flatpak \
  --clobber
```

### macOS / iOS

Not automated — build and distribute manually:

```bash
flutter build macos --release
flutter build ios --release     # requires macOS + Xcode + provisioning profile
```

### Platform summary

| Platform | Distribution | CI automated |
|----------|-------------|:---:|
| Web | Firebase Hosting (`poketeamdex.web.app`) | ✓ push to main + tags |
| Android | APK on GitHub Releases | ✓ tags only |
| Windows | MSI + EXE on GitHub Releases | ✓ tags only |
| Linux | tar.gz + AppImage + Flatpak on GitHub Releases | ✓ tags only |
| macOS | Manual | — |
| iOS | Manual | — |

---

## Testing

```
test/
├── unit/                 # Pure Dart logic: stats, Showdown import/export, sync, forms, formats, icons, team list view
├── widget/               # Widget tests with an in-memory Drift DB: teams, team detail, slot config, Pokémon detail, items, machines
├── integration/          # Multi-layer tests against a real Drift DB: CRUD, sync conflicts, tag sync, migrations v13/v14
├── services/             # API client, backend repository + models, catalog, PS data, withBackendFallback, sprite URLs
├── features/             # Per-feature providers (moves, items, abilities) and the credits sheet
├── fixtures/             # Recorded backend responses
└── helpers/
    ├── test_app.dart     # pumpTestApp() — ProviderScope + GoRouter wrapper
    └── test_database.dart  # openTestDatabase() — NativeDatabase.memory()
```

Backend (`backend/tests/`), sprite service (`sprites/tests/`) and script (`scripts/tests/`) tests are pytest suites; CI runs each on PRs that touch them.

```bash
# Run everything
flutter test

# Run by layer
flutter test test/unit/
flutter test test/widget/
flutter test test/integration/

# With coverage report
flutter test --coverage
genhtml coverage/lcov.info -o coverage/html
open coverage/html/index.html
```

See [`test/README.md`](test/README.md) for the full per-file test breakdown.

---

## Project Structure

```
poke_team_dex/
├── lib/
│   ├── main.dart                    # Entry point; Firebase, Hive, registry, WorkManager, tray, lifecycle
│   ├── router/
│   │   └── app_router.dart          # GoRouter config + adaptive shell
│   ├── database/
│   │   ├── app_database.dart        # Drift DB class + v1–v14 migrations
│   │   ├── database_providers.dart  # Riverpod providers for DB + repositories
│   │   ├── tables/                  # One file per Drift table definition
│   │   └── repositories/            # Data access objects (query + mutation methods)
│   ├── features/
│   │   ├── pokedex/                 # Pokémon browser + detail
│   │   ├── teams/                   # Team builder, slot config, PS export
│   │   ├── moves/                   # Moves browser
│   │   ├── items/                   # Items browser
│   │   ├── abilities/               # Abilities browser
│   │   ├── types/                   # Type effectiveness grid
│   │   ├── locations/               # Locations browser
│   │   ├── natures/                 # Natures table
│   │   ├── reference/               # Reference hub screen
│   │   ├── settings/                # Settings + sync monitor
│   │   └── auth/                    # Login / register
│   ├── data/
│   │   ├── pokemon_data_resolver.dart  # PokemonDataResolver — unified sprite/form resolution
│   │   └── pokemon_data_registry.dart  # PokemonDataRegistry — loads shared/pokemon_registry.json, icons, ribbons
│   ├── services/
│   │   ├── api/                     # HTTP clients (Dio wrappers)
│   │   ├── connectivity/            # Network status stream
│   │   ├── firebase/                # Push notifications for app updates
│   │   ├── format/                  # PS format engine
│   │   ├── pokeapi/                 # PokéAPI client + Hive cache
│   │   ├── pokemon_resolved/        # Backend-resolved Pokémon data: cache, repository, providers
│   │   ├── catalog/                 # Dart models for GET /moves, /items, /abilities, /misc + offline merge
│   │   ├── util/                    # withBackendFallback<T>() — shared backend/cache/offline-fallback contract
│   │   ├── ps_data/                 # Raw shared/ps_data/ + machines.json access for offline fallbacks
│   │   ├── sync/                    # Bidirectional sync engine
│   │   ├── tray/                    # Desktop system tray
│   │   ├── update/                  # GitHub release update checker
│   │   └── logs/                    # Remote log forwarding
│   ├── utils/                       # App-level utilities (AppLogger)
│   └── shared/
│       ├── theme/                   # Material 3 theme + accent colour swatches
│       ├── widgets/                 # Reusable UI components
│       ├── providers/               # Global app-level providers
│       └── utils/                   # Stat calculator, snackbar helper, etc.
│
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app + CORS
│   │   ├── database.py              # Async SQLAlchemy session
│   │   ├── routers/                 # auth, teams, folders, instances, sync, ps_data, admin, logs, pokemon, catalog, misc
│   │   ├── models/                  # SQLAlchemy ORM models (user, tag, team, slot, folder, instance, pokemon_resolved, catalog_cache)
│   │   ├── schemas/                 # Pydantic request/response models
│   │   ├── services/                # pokemon_resolver, learnset_service, catalog_service, machine_data, misc_service, sprite_service, ribbon_ids
│   │   └── core/                    # config.py, security.py, deps.py, logging.py, openapi.py
│   ├── alembic/
│   │   └── versions/                # 0001–0012 migrations
│   ├── Dockerfile
│   ├── backup/                      # Neon → local Postgres daily backup stack
│   ├── docker-compose.yml           # Local: Postgres + API + sprite service
│   ├── docker-compose.prod.yml      # Prod: API + sprite service (Neon via DATABASE_URL)
│   ├── requirements.txt
│   └── start.sh                     # alembic upgrade head + uvicorn
│
├── sprites/                         # Self-hosted sprite service (#244): files, importers, index, lookup API, admin UI
│   ├── app/                         # FastAPI app: importers/, index/, lookup/, admin/, ui/
│   ├── tests/
│   └── Dockerfile                   # ghcr.io/kwasiasante/poketeamdex-sprites
│
├── assets/
│   └── data/ps/formats.json         # Manually-curated format definitions (only current file left here)
│
├── shared/
│   ├── ps_data/                     # Canonical PS data (moves/items/abilities/pokedex/per-gen learnsets) — bundled into the app AND read directly by the backend
│   ├── pokemon_registry.json        # Canonical form/label registry — same deal, one copy for both sides
│   ├── pokesprite_icons.json        # Name → PokeSprite/bamq box icon map (scripts/build_icon_map.py)
│   ├── machines.json                # TMs/HMs/TRs per game (scripts/sync_machines.py)
│   └── ribbons.json                 # Ribbon picker catalog (#490): misc-name IDs, categories, gens, pre-#490 ID map
│
├── scripts/                         # Data generators (sync_ps_data, sync_machines, build_icon_map, …); see scripts/README.md
│
├── docs/                            # Architecture notes, investigations, PRD
│
└── test/                            # Unit, widget, and integration tests
```
