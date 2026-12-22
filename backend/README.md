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
│   ├── database.py       # Async engine (the state file's active database) + session factory; swap_engine (#559)
│   ├── routers/
│   │   ├── auth.py       # POST /auth/register, POST /auth/login
│   │   ├── teams.py      # Teams CRUD + slot endpoints
│   │   ├── folders.py    # Team folders CRUD
│   │   ├── instances.py  # Pokémon instance CRUD
│   │   ├── sync.py       # GET /sync/pull, POST /sync/push
│   │   ├── ps_data.py    # GET /ps-data/version, GET /ps-data/file/:name
│   │   ├── admin.py      # POST /admin/notify-update, GET /admin/version, DELETE /admin/cache/pokemon, /catalog, /misc, GET /admin/database (#558), POST /admin/database/switch (#559)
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
│   │   ├── meta.py       # HealthResponse, AppVersionResponse, PsDataVersionResponse (#405)
│   │   └── database.py   # DatabaseStatusResponse, DatabaseSwitchResponse for /admin/database (#558, #559)
│   ├── services/
│   │   ├── pokemon_resolver.py  # PokemonResolverService — PS data loader + aggregation logic
│   │   ├── sprite_service.py    # SpriteServiceClient — Pokémon (#358) and item (#420) sprite URLs, misc (#424) from the sprite service
│   │   ├── misc_service.py      # MiscService — /misc: 5-minute memory copy + last good answer in catalog_cache (#424)
│   │   ├── catalog_service.py   # CatalogService — moves/items/abilities PokéAPI+PS consolidation
│   │   ├── machine_data.py      # MachineData — TMs/HMs/TRs per game from shared/machines.json (#522), for the catalog and learnsets
│   │   ├── learnset_service.py  # LearnsetService — in-memory per-gen learnset index from shared/ps_data/
│   │   ├── neon_monitor.py      # NeonMonitor — Neon usage for the billing period, Discord alerts at 50%/90%, reset detection (#558); switches at 90% and back after the reset (#561)
│   │   ├── db_state.py          # DatabaseState — JSON file at DB_STATE_PATH: active database, alerts sent (#556); active_database_url()
│   │   ├── db_switch.py         # switch_database — pause writes, copy, migrate, swap the engine, save, notify (#559, #560)
│   │   ├── db_copy.py           # copy_database — pg_dump / pg_restore / exact row-count check between the two databases (#560)
│   │   ├── failover.py          # Neon quota error → move to the (stale) local copy: on a request, or before migrations at startup (#561)
│   │   ├── db_reconcile.py      # stale copy: id gap at the emergency switch, merge of Neon's later changes (POST /admin/database/reconcile, #569)
│   │   ├── notify.py            # Notifier — optional Discord webhook alerts (DISCORD_WEBHOOK_URL)
│   │   └── ribbon_ids.py        # normalize_ribbons — maps pre-#490 ribbon IDs (shared/ribbons.json) on every incoming slot/instance ribbon list (#491)
│   ├── static/           # Stale pre-migration snapshot — PS data now lives in shared/ps_data/ (project root); nothing reads this directory anymore
│   └── core/
│       ├── config.py     # Pydantic Settings — reads from .env
│       ├── security.py   # create_access_token, verify_token, get_password_hash
│       ├── deps.py       # get_current_user dependency (JWT → User)
│       ├── write_gate.py # WriteGate — pauses writes (503 + Retry-After) during a database switch (#559)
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
├── backup/               # Neon → local Postgres daily backup stack (see the docs site: Server operations → Backups)
│   ├── docker-compose.yml  # backup-db (postgres:18, no published port) + backup-runner (mounts the API state folder read-only)
│   ├── Dockerfile          # postgres:18 client tools + curl
│   ├── backup.sh           # dump (cache tables schema-only, #554) → restore → verify row counts → rotate; daily loop. While the API runs on backup-db (its state file, #562): dump backup-db only
│   └── .env.example
├── Dockerfile               # API image; includes the Postgres 18 client tools (PGDG) for database switches (#560)
├── docker-compose.yml       # Local: Postgres + API (:8009) + sprite service (:8010)
├── docker-compose.prod.yml  # Prod: API (:8000) + sprite service; Neon via DATABASE_URL
├── requirements.txt
└── start.sh              # failover check (#561) → alembic upgrade head → uvicorn
```

---

## Running Locally

`docker compose up -d` from this folder starts Postgres, the API (`localhost:8009`, interactive docs at `/docs`) and the sprite service. Details, `/docs` authorization and running without Docker: [Local setup](https://kwasiasante.github.io/PokeTeamDex/developing/local-setup/).

## Environment Variables

Every variable, with defaults and what it does: [Configuration](https://kwasiasante.github.io/PokeTeamDex/self-host/configuration/) in the docs site. Defined in `app/core/config.py` (`Settings`); `LOG_DIR`, `SHARED_DIR` and `PS_DATA_DIR` are read directly from the environment; the `Dockerfile` sets the last two to `/app/shared` and `/app/shared/ps_data`, where it copies `shared/`.

## Migrations

Alembic, run automatically by `start.sh` on every container start. Commands and how to write one: [Server migrations](https://kwasiasante.github.io/PokeTeamDex/database/migrations/).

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

## Endpoints

Every endpoint, with parameters, responses and the details that used to live here, is in the [Backend API reference](https://kwasiasante.github.io/PokeTeamDex/reference/backend/). It is generated from the app's OpenAPI schema (#403), so route docstrings and `summary=` are its source: document endpoint behaviour there.
