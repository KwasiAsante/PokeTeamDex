# Backend — FastAPI

Stateless REST API for PokeTeamDex. Stores team data in PostgreSQL and exposes a bidirectional sync API that the Flutter app uses to push and pull changes.

**API version:** 2.0.0 (set in `app/main.py`, shown in `/docs`). Bumped to 2.0.0 with app v1.2.0, when every image URL moved to the sprite service. The app's own release version is separate: CI sends it to `POST /admin/notify-update` on each release.

---

## Stack

| Layer | Technology |
|-------|-----------|
| Framework | FastAPI 0.138 |
| Runtime | Python 3.12 |
| ORM | SQLAlchemy 2.0 (async) |
| DB | PostgreSQL — 16 locally (compose), 18 in production (Neon) |
| Migrations | Alembic |
| Auth | JWT (HS256) via `PyJWT`, bcrypt password hashing |
| Server | Uvicorn |
| Container | Docker + Docker Compose |

---

## Structure

```
backend/
├── app/
│   ├── main.py           # FastAPI app, CORS, exception handler, GET /health
│   ├── database.py       # Async engine + session factory
│   ├── routers/
│   │   ├── auth.py       # POST /auth/register, POST /auth/login
│   │   ├── teams.py      # Teams CRUD + slot endpoints
│   │   ├── folders.py    # Team folders CRUD
│   │   ├── instances.py  # Pokémon instance CRUD
│   │   ├── sync.py       # GET /sync/pull, POST /sync/push
│   │   ├── ps_data.py    # GET /ps-data/version, GET /ps-data/file/:name
│   │   ├── admin.py      # POST /admin/notify-update, GET /admin/version, DELETE /admin/cache/pokemon, /catalog, /misc
│   │   ├── logs.py       # POST /logs/device — forwards Flutter device logs to Loki
│   │   ├── pokemon.py    # GET /pokemon/{id}/resolved, /varieties, /forms, /smogon, /moves, /flavor-text
│   │   ├── catalog.py    # GET /moves, /items, /abilities (list + single-entry)
│   │   └── misc.py       # GET /misc, /misc/{category}, /misc/{category}/{name} (#424)
│   ├── models/
│   │   ├── user.py       # User ORM model
│   │   ├── team.py       # Tag, Team, TeamSlot, TeamFolder, PokemonInstance ORM models
│   │   ├── pokemon_resolved.py  # PokemonResolved cache table
│   │   └── catalog_cache.py     # CatalogCache table (moves/items/abilities, last good /misc answers)
│   ├── schemas/
│   │   ├── auth.py       # RegisterRequest, LoginRequest, TokenResponse
│   │   ├── team.py       # SyncOp variants, SyncPushRequest, SyncPushResponse,
│   │   │                 # SyncPullResponse, TagResponse, TeamResponse, SlotResponse
│   │   ├── pokemon_resolved.py  # PokemonResolvedResponse, VarietiesResponse, FormsResponse,
│   │   │   # SmogonResponse, MovesResponse, FlavorTextResponse, SmogonSet, EventMove, SpriteUrls
│   │   ├── catalog.py    # MoveEntry, ItemEntry, AbilityEntry + their paginated list responses
│   │   ├── misc.py       # MiscEntry, MiscCategoryResponse, MiscCategoriesResponse (#424)
│   │   └── meta.py       # HealthResponse, AppVersionResponse, PsDataVersionResponse (#405)
│   ├── services/
│   │   ├── pokemon_resolver.py  # PokemonResolverService — PS data loader + aggregation logic
│   │   ├── sprite_service.py    # SpriteServiceClient — Pokémon (#358) and item (#420) sprite URLs, misc (#424) from the sprite service
│   │   ├── misc_service.py      # MiscService — /misc: 5-minute memory copy + last good answer in catalog_cache (#424)
│   │   ├── catalog_service.py   # CatalogService — moves/items/abilities PokéAPI+PS consolidation
│   │   ├── machine_data.py      # MachineData — TMs/HMs/TRs per game from shared/machines.json (#522), for the catalog and learnsets
│   │   ├── learnset_service.py  # LearnsetService — in-memory per-gen learnset index from shared/ps_data/
│   │   └── ribbon_ids.py        # normalize_ribbons — maps pre-#490 ribbon IDs (shared/ribbons.json) on every incoming slot/instance ribbon list (#491)
│   ├── static/           # Stale pre-migration snapshot — PS data now lives in shared/ps_data/ (project root); nothing reads this directory anymore
│   └── core/
│       ├── config.py     # Pydantic Settings — reads from .env
│       ├── security.py   # create_access_token, verify_token, get_password_hash
│       ├── deps.py       # get_current_user dependency (JWT → User)
│       ├── logging.py    # JSON stdout, rotating file (LOG_DIR), Loki push
│       ├── loki.py       # Loki push client
│       └── openapi.py    # /docs helpers: gen / fixed-value dropdowns that don't change validation (#405)
├── alembic/
│   ├── env.py
│   └── versions/
│       ├── 0001_initial_schema.py
│       ├── 0002_nullable_folder_user_on_team.py
│       ├── 0003_add_is_deleted.py
│       ├── 0004_pokemon_instances.py
│       ├── 0005_full_slot_config.py
│       ├── 0006_add_format_label_to_teams.py
│       ├── 0007_add_tera_type_to_slots.py
│       ├── 0008_add_sort_order_and_is_box.py
│       ├── 0009_add_pokemon_resolved.py
│       ├── 0010_add_catalog_cache.py
│       ├── 0011_add_tags.py  # tags table; tag_ids INTEGER[] on teams + team_folders (#462)
│       └── 0012_ribbon_ids.py  # data: pre-#490 ribbon IDs → today's, retired ones dropped (#491)
├── backup/               # Neon → local Postgres daily backup stack (see SETUP.md → Backups)
│   ├── docker-compose.yml  # backup-db (postgres:18, no published port) + backup-runner
│   ├── Dockerfile          # postgres:18 client tools + curl
│   ├── backup.sh           # dump → restore → verify row counts → rotate; daily loop
│   └── .env.example
├── Dockerfile
├── docker-compose.yml       # Local: Postgres + API (:8009) + sprite service (:8010)
├── docker-compose.prod.yml  # Prod: API (:8000) + sprite service; Neon via DATABASE_URL
├── requirements.txt
└── start.sh              # alembic upgrade head → uvicorn
```

---

## Running Locally

```bash
# Start PostgreSQL + API + sprite service
docker compose up -d

# Check health (the local compose file maps the API to port 8009)
curl http://localhost:8009/health
# → {"status": "ok"}

# View interactive API docs (only served when DEBUG=true, which the local compose file sets)
open http://localhost:8009/docs
```

In `/docs`, click **Authorize** to send credentials with every request: *HTTPBearer* takes the `access_token` from `POST /auth/login`, *AdminSecret* / *NotifySecret* take `NOTIFY_UPDATE_SECRET` for the `/admin` endpoints. `gen` parameters are 1–9 dropdowns. `/redoc` and `/openapi.json` follow the same `DEBUG` switch.

## Environment Variables

| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@host:5432/db` |
| `DEBUG` | `true` serves the API docs (`/docs`, `/redoc`, `/openapi.json`); off by default, so production hides them |
| `SECRET_KEY` | JWT signing secret (use `openssl rand -hex 32` for production) |
| `ALGORITHM` | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `43200` = 30 days |
| `PUBLIC_BASE_URL` | Public scheme + host, e.g. `https://poketeamdex.duckdns.org`. Prefix of the `/pokemon` navigation URLs (`moves_url`, `resolved_url`, …); set it behind a TLS-terminating proxy, or they come out as `http://`. Empty = taken from the request (local dev). |
| `SPRITE_SERVICE_URL` | The sprite service (#358), e.g. `http://sprites:8010` (both compose files set this). When set, `/resolved`, `/varieties` and `/forms` take every `sprite_urls` set (and forms' `front_sprite_url`) from it, per response, and `/items` and `/items/{id_or_name}` each item's `sprite` (#420). Empty or unreachable = the URLs built here (upstream GitHub/Showdown) and PokéAPI's item URLs. |
| `SPRITE_SERVICE_TIMEOUT` | Seconds to wait for the sprite service per request (default 2). After a failure it's skipped for 30 s. |
| `NOTIFY_UPDATE_SECRET` | Secret for `POST /admin/notify-update` (`X-Notify-Secret`) and the other `/admin` endpoints (`X-Admin-Secret`); the sprite service uses it as `BACKEND_ADMIN_SECRET` to flush caches. Empty = those endpoints refuse every request. |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Firebase service account JSON for the `app-updates` push sent by `/admin/notify-update`. Default `{}` = no push. |
| `APP_VERSION` | Latest app version reported by `GET /admin/version` until the first `notify-update` after a restart (default `1.0.0`). |
| `LOKI_URL` | Loki push URL for the API's logs (default `http://loki:3100`); logs also go to stdout and `LOG_DIR`. |
| `LOG_DIR` | Folder for the rotating log file (default `./logs`). |
| `SHARED_DIR` / `PS_DATA_DIR` | The repo's `shared/` and `shared/ps_data/` (`/app/shared`, `/app/shared/ps_data` in Docker; `../shared`, `../shared/ps_data` by default). |

## Migrations

```bash
alembic upgrade head      # Apply all
alembic downgrade -1      # Roll back one
alembic revision --autogenerate -m "description"  # Generate new migration
```

## Tests

```bash
python -m pytest tests
```

CI runs the whole suite on every PR touching `backend/` or `shared/` (`.github/workflows/backend-check.yml`, #477), with a throwaway Postgres for the test below.

`tests/test_sync_tags.py` (tag sync, #462) and the migration test in `tests/test_ribbon_ids.py` (#491) need a real PostgreSQL and are skipped unless `TEST_DATABASE_URL` is set. It drops and recreates every table, so only point it at a database whose data can be lost. The local compose Postgres (`poketeamdex`) is for testing, so use that:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://dev:dev@localhost:5432/poketeamdex python -m pytest tests/test_sync_tags.py
```

This wipes everything the local app has synced, and the test rows stay afterwards: sign up again in the app before testing sync against the local API. Never point it at production (Neon).

## Key Endpoints

### POST /sync/push

Accepts a batch of typed operations. Operations within the same batch can reference each other via `client_local_id` — the server resolves references and returns remoteId mappings.

Supported op types: `tag_create`, `tag_update`, `tag_delete`, `folder_create`, `folder_update`, `folder_delete`, `team_create`, `team_update`, `team_delete`, `instance_create`, `instance_update`, `slot_upsert`, `slot_delete`.

Tags (#462):

- Tag ops run **first** in a batch, so folder/team ops can reference a new tag through `tag_client_local_ids`.
- Folders and teams carry `tag_ids` (server tag ids) + `tag_client_local_ids`. Create ops always apply them; update ops only when `update_tag_ids` is true. Ids the user doesn't own, or of deleted tags, are dropped.
- Tag names are unique per user, ignoring case (partial unique index on live tags). A `tag_create` whose name already exists reuses that tag and returns its id; a `tag_update` rename onto another tag's name is skipped.
- `tag_delete` soft-deletes the tag and removes its id from every team and folder, bumping their `updated_at` so other devices pull the change.

### GET /sync/pull?since=\<ISO8601\>

Returns all entities belonging to the authenticated user that were updated after `since`: `tags`, `folders`, `teams`, `instances`, `slots` (merge tags first: folders and teams refer to them by id). Includes soft-deleted entities (so clients can hard-delete locally).

### GET /ps-data/version

Returns SHA-256 hashes of the PS data files in `shared/ps_data/`; `GET /ps-data/file/:name` serves one file. The app no longer calls either (since #299 it gets PS data merged into the backend's responses and uses its bundled copy offline); nothing in this repo calls them now.

### GET /pokemon/{name_or_id}/resolved?gen=N&includes=varieties,forms,smogon

Aggregates PokéAPI + Showdown event learnsets + Smogon competitive data for one Pokémon.

- `name_or_id` — PokéAPI **pokemon** name or ID. Form variants have their own names/IDs (e.g. Rotom-Wash = `rotom-wash` / 10009). A species name PokéAPI's `/pokemon` doesn't know resolves to the species' default variety (`mimikyu` → `mimikyu-disguised` / 778, #351); the same applies to every `{name_or_id}` endpoint below.
- `gen` — generation to resolve for (1–9). When omitted, types/base stats use gen 9 accuracy and `game_front` uses the plain PokéAPI front sprite instead of a versioned game directory.
- `includes` — comma-separated list of fields to expand inline: `varieties`, `forms`, `smogon`. Omitted by default to keep the response slim and avoid extra API calls; use the dedicated sub-endpoints below instead, or pass `includes` when you need everything in one round trip.

Results are cached in `pokemon_resolved` (PostgreSQL, 7-day TTL), one row per Pokémon and gen. No `gen` (the Pokédex) uses the gen-9 row, which also stores the no-gen `sprite_urls` (PokéAPI's root sprites, not Scarlet/Violet's) under `sprite_urls_no_gen`, so each request gets its own (#376); a gen-9 row without that key predates the fix and is fetched again. **Sprite service (#358):** with `SPRITE_SERVICE_URL` set, every response's `sprite_urls` (the Pokémon's, its varieties' and its forms') and forms' `front_sprite_url` are replaced by the sprite service's choices for the request's gen, in one `POST /v1/resolve` per response. The cache holds the URLs built here, never the sprite service's, so a preference change or an import shows up on the next request, and when the service is down (or answers 503) responses carry the built URLs, as before: the service is skipped for 30 s after a failure, which is logged once (and its recovery). A field the service leaves empty (no such file) stays empty. The rest of this paragraph describes the built URLs. `sprite_urls.icon` is a pinned PokeSprite (Gen 1–8) / bamq (Gen 9) box icon from `shared/pokesprite_icons.json` (loaded by `load_ps_data()`, #332), falling back to the PokéAPI icon folders for names the map doesn't cover. `icon_shiny` / `icon_female` / `icon_female_shiny` come from the same map's `shiny/` and `female/` icons (#334); `icon_shiny` falls back to `game_front_shiny`, and `icon_female` uses PokéAPI's female icon only for names the map lacks. **TM numbers in learnsets (#522):** a `machine` learn detail built from PokéAPI carries `machine`, the item that teaches the move in that version group (`tm24`; label and disc on `/items/{name}`), from `shared/machines.json`. Showdown supplement rows only know a gen, so theirs is null. Rows cached before #522 have none until flushed (`DELETE /admin/cache/pokemon?all=true`). After changing the icon map or icon logic (including bumping a pinned icon SHA — see [scripts/README.md](../scripts/README.md#updating-a-pinned-sha)), flush cached rows: `DELETE /admin/cache/pokemon?all=true`. `smogon_analyses` is `null` while the background Smogon preload is in progress (~15 s after cold start) or when the Pokémon has no data in any loaded competitive format.

**Navigation links:** `moves_url`, `smogon_url`, `varieties_url`, `forms_url` and `flavor_text_url` are the resource routes below (`/pokemon/moves/{id}`, …), and each variety's `resolved_url` is its own `/pokemon/{id}/resolved`. `test_pokemon_resolver.py` checks every link against the app's real routes (#531). The links are stored in the cached row with the host, so a change to how they're built (or to `PUBLIC_BASE_URL`) needs `DELETE /admin/cache/pokemon?all=true` after deploying.

No authentication required.

### GET /pokemon/varieties/{name_or_id}?gen=N

Returns all non-default varieties for a species (Mega evolutions, regional forms, Gigantamax, battle-state forms) with fully expanded types/base_stats/abilities/sprite_urls. Cached alongside the full resolved data.

### GET /pokemon/forms/{name_or_id}?gen=N

Returns all cosmetic form-entries for a Pokémon (Unown letters, Shellos East/West, Burmy cloaks, Alcremie decorations) with full sprite data per form. These share types/stats/abilities with the base — only the visuals differ.

### GET /pokemon/smogon/{name_or_id}?gen=N

Returns Smogon competitive analyses. Omit `gen` for every format across every generation; pass `gen` (1–9) to scope to that generation's formats (e.g. `gen=5` → `gen5ou`, `gen5uu`, `gen5ubers`, ...).

### GET /pokemon/moves/{name_or_id}?gen=N

Returns the moves list for a Pokémon. Without `gen`, all version groups from PokéAPI are returned, plus Showdown learnset supplement moves (event/egg/tutor moves absent from PokéAPI) for every generation. With `gen=N`, moves are filtered to that generation's version groups, with the same PS supplement applied. Served from the PostgreSQL cache when available; triggers a full resolve on miss.

### GET /pokemon/flavor-text/{name_or_id}?lang=en

Returns Pokédex flavor text entries. Omit `lang` for every language.

### POST /admin/notify-update

Called by `release.yml`'s `notify-backend` job after a tagged release finishes building. Requires `X-Notify-Secret` header (`NOTIFY_UPDATE_SECRET`). Updates the in-memory "latest version" the app's update checker reads via `GET /admin/version`, and sends an FCM push to the `app-updates` topic if Firebase is configured.

### GET /moves, GET /items, GET /abilities

Paginated catalogs (`page`/`page_size`, default 50/max 1000), consolidated from PokéAPI + Pokémon Showdown. PokéAPI's list defines which entries exist (#298); Showdown's data (`shared/ps_data/{moves,items,abilities}.json`) enriches the entries it has, and its entries with no PokéAPI page (Z-moves, Max moves, a few items) are added on top.

**Item gen and name (#522):** PokéAPI items have no `generation` field. `gen` is Showdown's when it has the item; else the first game with a machine for it (TMs/HMs/TRs, from `shared/machines.json`); else the lowest generation in PokéAPI's `game_indices`; else 1. `display_name` is Showdown's name, else PokéAPI's English name (`TM02`, not `Tm02`). `is_battle_relevant` still means "has a Showdown entry" (so TRs are, TMs aren't).

**Machines (#522):** `shared/machines.json` (generated by `scripts/sync_machines.py`, loaded at startup by `machine_data`) gives each TM/HM/TR item `machine_kind` (`tm`/`hm`/`tr`) and `machines`: `[{version_group, gen, label, move, type, sprite}]` in release order, where `type` is the move's type in that game (`unknown` for ???). Each move gets `machines`: `[{version_group, gen, item, label}]`. `sprite` is the sprite service's disc for that game (#524, see *Machine discs* below). Machine fields are refreshed from the file on every start, so a newer `machines.json` needs no catalog rebuild; nothing calls PokéAPI's `/machine`.

A one-time background task fetches PokéAPI detail for every entry at startup (same idea as the Smogon preload above). List endpoints return `503` for a short window after a cold start while this is in progress. Single-entry endpoints (`GET /moves/{id_or_name}`, `/items/{id_or_name}`, `/abilities/{id_or_name}`) are always available — they fall back to a live PokéAPI fetch when an entry isn't in the in-memory catalog yet.

- `GET /moves?gen=9&damage_class=physical&is_z_move=false` — filters: `gen`, `damage_class` (physical/special/status), `contest_type`, `is_z_move`, `is_max_move`.
- `GET /items?category=mega-stones&is_berry=true` — filters: `gen`, `category` (PokéAPI item-category name), `is_mega_stone`, `is_z_crystal`, `is_berry`, `is_plate`, `is_memory`, `is_battle_relevant`.
- `GET /abilities?pokemon=pikachu` — with `pokemon` (name or Pokédex species number), ignores pagination/`gen` and returns that Pokémon's abilities directly with `slot` (1, 2, or 3=hidden) populated. Without it, paginated by `gen`.

**Item icons (#420):** with `SPRITE_SERVICE_URL` set, `GET /items` and `GET /items/{id_or_name}` replace each returned item's `sprite` with the sprite service's choice, in one `POST /v1/items/resolve` per response (the page's items only; batches of 500). An item the service has no file for keeps PokéAPI's URL; an item name the service doesn't know keeps it too and is logged once. The in-memory catalog and `catalog_cache` keep PokéAPI's URL, the fallback while the service is down. Pokémon and items share one client (`sprite_client`), so a failure on either skips both for 30 s. **Machine discs (#524):** a TM, HM or TR's `machines[].sprite` is the sprite service's disc for that game's key, `<item>@<version_group>` (`tm02@scarlet-violet`, #523), asked for in the same call; the item's own `sprite` is its default (newest) game's disc. A game's `sprite` is null while the service is down or has no file for it, and when the service's index has no per-game keys (built before #523; logged once per item).

No authentication required. Backed by the `catalog_cache` PostgreSQL table (`kind`, `name`, `pokeapi_id`, `data` JSONB, `fetched_at`, `ttl_days` — 7-day TTL, same pattern as `pokemon_resolved`): on startup `CatalogService.load_from_db()` populates the in-memory maps from any fresh cached rows before falling back to a full PokéAPI+PS preload, and `preload_and_persist()` batch-upserts newly resolved entries back to the table. Each row is stamped with `_catalog_version` (`CATALOG_VERSION` in `catalog_service.py`); rows from another version make `load_from_db()` rebuild everything, so bump it whenever merged fields change meaning.

### DELETE /admin/cache/pokemon?ids=6&ids=10034&all=false

Evicts rows from the `pokemon_resolved` cache table by ID (repeatable `ids` query param) or entirely (`?all=true`). Requires `X-Admin-Secret` header. Use after fixing a sprite/registry override so the fix is visible immediately instead of waiting out the 7-day TTL.

### DELETE /admin/cache/catalog?kinds=move&kinds=item&all=false

Evicts rows from the `catalog_cache` table by kind (repeatable `kinds` query param: `move`/`item`/`ability`) or every catalog row (`?all=true`; the `misc` rows below are kept); resets the matching in-memory state and kicks off a background re-preload. Requires `X-Admin-Secret` header. Use after running `sync_ps_data.py` with updated move/item/ability data, or after fixing a catalog-affecting bug (e.g. gen-derivation logic), so it's reflected immediately instead of waiting out the 7-day TTL.

### GET /misc, GET /misc/{category}?q=, GET /misc/{category}/{name}

Ribbons, marks, origin marks, special attributes, type icons and logos, body styles and move-category seals (#424), from the sprite service's `/v1/misc`: the category list with counts, every entry of a category (`q` keeps entries whose name or key contains it, case ignored), or one entry (404 for an unknown category or name). Each entry has `key` (`ribbon/champion-ribbon`), English `name`, `names`, `description`, `origin_gen`, `extra` (the category's other data), `sprite` (the sprite service's choice, admin pins included) and `variants` (every image by variant). No authentication.

`MiscService` keeps each answer in memory for 5 minutes and stores the last good one in `catalog_cache` (kind `misc`; the list as `_categories`, each category under its name). While the sprite service is down (same client and 30 s cooldown as the sprite overlays), the last answer is served: from memory, else the stored copy, so a restart during an outage still answers. With nothing known at all, `503` with `Retry-After: 30`.

### DELETE /admin/cache/misc

Drops `MiscService`'s memory copy so the next request asks the sprite service again; the stored copy stays as the outage fallback. Returns `deleted` = answers dropped. Requires `X-Admin-Secret`. The sprite service calls it after a misc preference or file change (`BACKEND_URL` and `BACKEND_ADMIN_SECRET` in its env).
