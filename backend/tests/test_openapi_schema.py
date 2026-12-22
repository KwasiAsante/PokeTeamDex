"""The generated API reference (#403) is built from app.openapi(): every route
must be in it, with an explicit summary."""

from fastapi.routing import APIRoute

from app.main import app

_SKIP_METHODS = {"HEAD", "OPTIONS"}


def _api_routes(routes, prefix="", visible=True):
    """(path, route, in_schema) for every APIRoute, walking into included
    routers: FastAPI 0.138 wraps each include_router() in an _IncludedRouter
    instead of copying its routes onto the app."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield prefix + route.path_format, route, visible and route.include_in_schema
        elif hasattr(route, "original_router"):
            ctx = route.include_context
            yield from _api_routes(route.original_router.routes, prefix + ctx.prefix,
                                   visible and ctx.include_in_schema)


def _assert_routes_in_schema(app, paths):
    checked = 0
    for path, route, in_schema in _api_routes(app.routes):
        if not in_schema:
            continue
        checked += 1
        assert path in paths, path
        for method in route.methods - _SKIP_METHODS:
            assert method.lower() in paths[path], f"{method} {path}"
        # FastAPI invents a summary from the function name, so check the
        # route's own summary= rather than the schema's.
        assert route.summary, f"{path} has no summary="
    return checked


def test_every_route_is_in_schema():
    checked = _assert_routes_in_schema(app, app.openapi()["paths"])
    assert checked >= 45  # 46 router routes + /health today; guards the walk itself


# The endpoints backend/README.md used to document at length (#403): their
# prose now lives in the route docstrings, which the reference shows.
KEY_ENDPOINTS = [
    ("post", "/sync/push"),
    ("get", "/sync/pull"),
    ("get", "/ps-data/version"),
    ("get", "/pokemon/{name_or_id}/resolved"),
    ("get", "/pokemon/varieties/{name_or_id}"),
    ("get", "/pokemon/forms/{name_or_id}"),
    ("get", "/pokemon/smogon/{name_or_id}"),
    ("get", "/pokemon/moves/{name_or_id}"),
    ("get", "/pokemon/flavor-text/{name_or_id}"),
    ("post", "/admin/notify-update"),
    ("get", "/moves"),
    ("get", "/items"),
    ("get", "/abilities"),
    ("delete", "/admin/cache/pokemon"),
    ("delete", "/admin/cache/catalog"),
    ("get", "/misc"),
    ("get", "/misc/{category}"),
    ("get", "/misc/{category}/{name}"),
    ("delete", "/admin/cache/misc"),
    ("get", "/admin/version"),
    ("get", "/admin/database"),
    ("post", "/admin/database/switch"),
    ("post", "/admin/database/reconcile"),
]


# Facts backend/README.md held that the reference must carry (#403).
KEY_FACTS = {
    ("post", "/sync/push"): ["tag_delete", "update_tag_ids", "ignoring case"],
    ("get", "/sync/pull"): ["soft-deleted"],
    ("get", "/ps-data/version"): ["#299"],
    ("get", "/pokemon/{name_or_id}/resolved"): ["SPRITE_SERVICE_URL", "mimikyu",
                                                "DELETE /admin/cache/pokemon?all=true",
                                                "No authentication"],
    ("post", "/admin/notify-update"): ["release.yml", "GET /admin/version"],
    ("get", "/admin/version"): ["GitHub Releases"],
    ("get", "/moves"): ["damage_class", "machines"],
    ("get", "/items"): ["is_mega_stone", "shared/machines.json"],
    ("delete", "/admin/cache/pokemon"): ["X-Admin-Secret", "all=true"],
    ("delete", "/admin/cache/catalog"): ["X-Admin-Secret", "misc"],
    ("get", "/misc"): ["Retry-After"],
    ("get", "/misc/{category}"): ["`q`"],
    ("get", "/misc/{category}/{name}"): ["404"],
    ("delete", "/admin/cache/misc"): ["X-Admin-Secret"],
    ("get", "/admin/database"): ["X-Admin-Secret", "NEON_API_KEY", "DISCORD_WEBHOOK_URL", "refresh=true"],
    ("post", "/admin/database/switch"): ["X-Admin-Secret", "copy=false&force=true", "Retry-After", "row-count", "stale"],
    ("post", "/admin/database/reconcile"): ["X-Admin-Secret", "apply=true", "updated_at", "switch?to=neon"],
}


def test_key_endpoints_have_descriptions():
    paths = app.openapi()["paths"]
    for method, path in KEY_ENDPOINTS:
        assert path in paths, path
        description = paths[path][method].get("description") or ""
        assert len(description) >= 40, f"{method.upper()} {path}: {description!r}"
        for fact in KEY_FACTS.get((method, path), []):
            assert fact in description, f"{method.upper()} {path} lacks {fact!r}"


def test_docs_do_not_claim_the_app_reads_admin_version():
    # The app checks GitHub Releases itself (lib/services/update/update_service.dart).
    paths = app.openapi()["paths"]
    for method, path in [("post", "/admin/notify-update"), ("get", "/admin/version")]:
        description = paths[path][method].get("description") or ""
        assert "update checker reads" not in description, path
        assert "Polled by the Flutter app" not in description, path


def test_no_route_is_hidden_from_the_reference():
    hidden = [path for path, _, in_schema in _api_routes(app.routes) if not in_schema]
    assert hidden == []
