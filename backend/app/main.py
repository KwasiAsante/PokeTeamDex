import asyncio
import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.logging import setup_logging
from app.database import AsyncSessionLocal
from app.routers import admin, auth, folders, instances, logs, ps_data, sync, teams
from app.routers.catalog import router as catalog_router
from app.routers.misc import router as misc_router
from app.routers.pokemon import router as pokemon_router
from app.routers.teams import slots_router
from app.schemas.meta import HealthResponse
from app.services.catalog_service import catalog_service
from app.core.write_gate import write_gate
from app.services.db_reconcile import ensure_id_gap
from app.services.failover import report_quota_error
from app.services.machine_data import machine_data
from app.services.neon_monitor import neon_monitor
from app.services.pokemon_resolver import pokemon_resolver_service

setup_logging(settings.loki_url)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="PokeTeamDex API",
    version="2.0.0",
    description=(
        "Backend for the PokeTeamDex Flutter app.\n\n"
        "Provides Pokémon data aggregation (PokéAPI + Pokémon Showdown + Smogon), "
        "team/folder/slot CRUD, cross-device sync, and PS data distribution.\n\n"
        "**Authentication**: JWT bearer tokens — obtain one via `POST /auth/login` "
        "or `POST /auth/register`, then pass `Authorization: Bearer <token>` on "
        "all protected endpoints. In these docs, click **Authorize** and paste the "
        "`access_token` into *HTTPBearer*; the admin secrets go in *AdminSecret* / "
        "*NotifySecret* the same way.\n\n"
        "**Pokémon names**: endpoints that take `name_or_id` accept a PokéAPI "
        "Pokémon name (`charizard`, `charizard-mega-x`) or its numeric ID (`6`, "
        "`10034`). `gen` is a generation from 1 to 9.\n\n"
        "**Images**: every `sprite_urls` field comes from the sprite service, which "
        "chooses one file per field (admin pins included)."
    ),
    openapi_tags=[
        {"name": "health", "description": "Liveness probe — no auth required."},
        {"name": "auth", "description": "Register, log in, and identify the current user."},
        {"name": "teams", "description": "Create and manage Pokémon teams and their metadata."},
        {"name": "slots", "description": "Read or write individual Pokémon slots within a team."},
        {"name": "folders", "description": "Organise teams into named folders."},
        {
            "name": "instances",
            "description": (
                "Pokémon instances — individual caught/bred Pokémon that carry "
                "lineage, nickname aliases, and ribbon history across teams."
            ),
        },
        {
            "name": "sync",
            "description": (
                "Bidirectional offline-first sync. Pull returns the full server state "
                "(optionally delta-filtered by `since`). Push applies a batch of typed "
                "ops (create/update/delete) atomically and returns server-assigned IDs."
            ),
        },
        {
            "name": "pokemon",
            "description": (
                "Aggregate Pokémon data from PokéAPI, Pokémon Showdown, and Smogon "
                "with 7-day PostgreSQL caching. Covers resolved details, varieties, "
                "cosmetic forms, competitive analyses, moves, and Pokédex flavor text."
            ),
        },
        {
            "name": "ps-data",
            "description": (
                "Serve versioned Pokémon Showdown data files (moves, learnsets, items, "
                "abilities) so the Flutter client can refresh its local cache on demand."
            ),
        },
        {
            "name": "catalog",
            "description": (
                "Standalone move/item/ability catalog — paginated lists and single-entry "
                "lookups, consolidated from PokéAPI + Pokémon Showdown. Backed by a "
                "7-day PostgreSQL cache; loaded from DB on warm starts to eliminate the "
                "startup 503 window."
            ),
        },
        {
            "name": "misc",
            "description": (
                "Ribbons, marks, origin marks, type icons and the other misc art, from the "
                "sprite service (its choice, admin pins included). Kept for 5 minutes; the last "
                "answer is stored and served while the sprite service is down."
            ),
        },
        {
            "name": "logs",
            "description": "Ingest structured log lines from Flutter devices and forward to Loki.",
        },
        {
            "name": "admin",
            "description": (
                "Internal admin operations, authenticated by a shared secret, not a JWT: "
                "`notify-update` needs `X-Notify-Secret` and the cache endpoints need "
                "`X-Admin-Secret`, both equal to the server's `NOTIFY_UPDATE_SECRET`. "
                "`GET /admin/version` is public."
            ),
        },
    ],
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    openapi_url="/openapi.json" if settings.debug else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

app.include_router(auth.router)
app.include_router(folders.router)
app.include_router(instances.router)
app.include_router(teams.router)
app.include_router(slots_router)
app.include_router(sync.router)
app.include_router(ps_data.router)
app.include_router(admin.router)
app.include_router(logs.router)
app.include_router(pokemon_router)
app.include_router(catalog_router)
app.include_router(misc_router)


@app.middleware("http")
async def _quota_failover(request: Request, call_next):
    # Neon refusing a connection over its quota starts the move to the local
    # copy (#561); the request gets 503 + Retry-After, and the app retries.
    try:
        return await call_next(request)
    except Exception as exc:
        if not report_quota_error(exc):
            raise
        logger.error("%s %s: Neon is over its quota", request.method, request.url.path)
        return JSONResponse(
            status_code=503,
            content={"detail": "The database is over its quota; moving to the backup copy. Retry shortly."},
            headers={"Retry-After": "30", "Access-Control-Allow-Origin": "*"},
        )


@app.middleware("http")
async def _write_gate(request: Request, call_next):
    # Pauses writes during a database switch (#559). Registered before
    # _log_requests, so it runs inside it and its 503s are logged.
    return await write_gate.middleware(request, call_next)


@app.middleware("http")
async def _log_requests(request: Request, call_next):
    # Skip health-check and CORS preflight to keep logs clean.
    if request.url.path == "/health" or request.method == "OPTIONS":
        return await call_next(request)
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    level = logging.WARNING if response.status_code >= 400 else logging.INFO
    logger.log(level, "%s %s → %d (%.0fms)", request.method, request.url.path, response.status_code, ms)
    return response


@app.on_event("startup")
async def _on_startup():
    logger.info("PokeTeamDex backend started (version=%s)", settings.app_version)
    await ensure_id_gap()  # a stale local copy's id gap, if startup moved the API there (#569)
    machine_data.load()  # shared/machines.json: TMs/HMs/TRs for the catalog and learnsets (#522)
    pokemon_resolver_service.load_ps_data()
    asyncio.create_task(pokemon_resolver_service.load_smogon_data())
    catalog_service.load_ps_data()
    try:
        async with AsyncSessionLocal() as db:
            loaded = await catalog_service.load_from_db(db)
    except Exception as exc:
        if not report_quota_error(exc):  # Neon over quota: move to the local copy (#561)
            raise
        loaded = False
    if not loaded:
        asyncio.create_task(catalog_service.preload_and_persist())
    neon_monitor.start()  # Neon usage alerts (#558); off without NEON_API_KEY


@app.on_event("shutdown")
async def _on_shutdown():
    logger.info("PokeTeamDex backend shutting down")
    await neon_monitor.stop()


# Ensure CORS headers are present on all error responses.
# Starlette's CORSMiddleware sometimes omits them on auth errors (403/401)
# raised before the route handler runs, which causes browsers to report
# a misleading "connection error" instead of the actual HTTP status.
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers={
            **(exc.headers or {}),  # e.g. Retry-After on /misc's 503 (#424)
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "*",
            "Access-Control-Allow-Methods": "*",
        },
    )


@app.get("/health", summary="Health check", tags=["health"], response_model=HealthResponse)
async def health() -> dict:
    """Returns 200 OK when the server is up. Used by load balancers and uptime monitors."""
    return {"status": "ok"}
