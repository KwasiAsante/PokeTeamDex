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

## Endpoints

Every endpoint, with parameters, responses and the details that used to live here, is in the [Backend API reference](https://kwasiasante.github.io/PokeTeamDex/reference/backend/). It is generated from the app's OpenAPI schema (#403), so route docstrings and `summary=` are its source: document endpoint behaviour there.
