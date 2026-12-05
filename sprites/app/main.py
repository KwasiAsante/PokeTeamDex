"""PokeTeamDex sprite service (#244).

Serves self-hosted Pokémon images at /files/<path>, and the lookup API at
/v1 (#357): which file fills each SpriteUrlsFull field, and the admin API at
/v1/admin (preferences, imports; needs ADMIN_SECRET or a UI session), and
the admin web UI at /admin (#359; PokeTeamDex accounts in ADMIN_EMAILS).

Deliberately proxy-agnostic: the service serves its own files and builds
public URLs from PUBLIC_BASE_URL, so any reverse proxy (Caddy, nginx,
Traefik, a tunnel) only needs to forward a hostname to the container port.
"""

import logging
import mimetypes
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from app.admin import backend as backend_cache
from app.admin.api import router as admin_router
from app.admin.jobs import ImportJobs
from app.config import Settings
from app.logs import install_request_log, setup_logging
from app.lookup.api import router as lookup_router
from app.openapi import DESCRIPTION, TAGS, install_body_schemas
from app.schemas import BODY_MODELS, HealthResponse
from app.ui.client_logs import router as client_logs_router
from app.ui.domain_pages import router as domain_pages_router
from app.ui.routes import UI_DIR
from app.ui.routes import router as ui_router
from app.ui.maintenance import router as maintenance_router
from app.ui.rule_pages import router as rule_pages_router
from app.ui.session import Sessions

logger = logging.getLogger(__name__)

# File paths include the source revision (files/<source>/<revision>/...), so a
# URL never changes meaning and can be cached forever by browsers and devices.
IMMUTABLE_CACHE = "public, max-age=31536000, immutable"

# python:3.12-slim has no /etc/mime.types and Python 3.12's built-in table
# lacks .webp, so the animated-PNG WebP copies went out as
# application/octet-stream.
mimetypes.add_type("image/webp", ".webp")


class SpriteFiles(StaticFiles):
    """StaticFiles plus the headers image consumers need.

    - CORS: the Flutter web build loads images cross-origin.
    - Long-lived caching on hits only; a 404 must stay re-checkable so a
      file added by a later import shows up.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            # StaticFiles raises for 404/405; answer directly so the error
            # also carries CORS (the web build then sees a clean 404).
            response = PlainTextResponse(exc.detail, status_code=exc.status_code)
        response.headers["Access-Control-Allow-Origin"] = "*"
        if response.status_code in (200, 304):
            response.headers["Cache-Control"] = IMMUTABLE_CACHE
        return response


class AdminStatic(StaticFiles):
    """The admin UI's script and styles: always revalidated (ETag), so a
    browser never keeps running an old admin.js after a deploy (#391)."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    # StaticFiles refuses to start on a missing directory; a fresh data
    # volume has nothing in it until the first import.
    settings.files_dir.mkdir(parents=True, exist_ok=True)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        on = lambda flag: "on" if flag else "off"  # noqa: E731
        logger.info("Sprite service started (admin API %s, admin UI %s, cache flush %s, Discord %s, Loki %s)",
                    on(settings.admin_secret), on(settings.admin_email_set and settings.backend_url),
                    on(settings.backend_url and settings.backend_admin_secret),
                    on(settings.discord_webhook_url), on(settings.loki_url))
        yield
        logger.info("Sprite service shutting down")

    app = FastAPI(
        lifespan=lifespan,
        title="PokeTeamDex Sprite Service",
        version="0.1.0",
        description=DESCRIPTION,
        openapi_tags=TAGS,
    )
    app.state.settings = settings
    # Flush the backend's /resolved cache: a list of Pokémon IDs, or None for all.
    app.state.flush_cache = lambda ids: backend_cache.flush(settings, ids)
    # The backend's misc copy (#418); item sprites aren't cached there.
    app.state.flush_misc = lambda: backend_cache.flush_misc(settings)
    app.state.import_jobs = ImportJobs(settings, flush=lambda: app.state.flush_cache(None),
                                       flush_misc=lambda: app.state.flush_misc())
    app.state.sessions = Sessions(settings)

    @app.get("/health", summary="Health check", tags=["health"], response_model=HealthResponse)
    async def health() -> dict:
        """200 when the service is up. ``files_dir`` is false when the files
        directory is missing."""
        return {"status": "ok", "files_dir": settings.files_dir.is_dir()}

    app.include_router(lookup_router)
    app.include_router(admin_router)
    app.mount("/admin/static", AdminStatic(directory=UI_DIR / "static"), name="admin-static")
    app.include_router(ui_router)
    app.include_router(domain_pages_router)
    app.include_router(rule_pages_router)
    app.include_router(maintenance_router)
    app.include_router(client_logs_router)
    app.mount("/files", SpriteFiles(directory=settings.files_dir), name="files")
    install_body_schemas(app, BODY_MODELS)
    install_request_log(app)

    return app


_settings = Settings()
setup_logging(_settings)
app = create_app(_settings)
