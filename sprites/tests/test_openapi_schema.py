"""The generated API reference (#403) is built from app.openapi(): every route
must be in it, with an explicit summary."""

from fastapi.routing import APIRoute

from app.main import create_app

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


def test_every_route_is_in_schema(settings):
    app = create_app(settings)
    schema = app.openapi()
    assert schema["info"]["title"] == "PokeTeamDex Sprite Service"
    checked = _assert_routes_in_schema(app, schema["paths"])
    assert checked >= 30  # 31 schema paths today; guards the walk itself


def test_only_admin_ui_pages_are_hidden_from_the_reference(settings):
    # The /admin web UI's HTML pages are the only routes left out of the schema;
    # an API route (/v1/..., /health) hidden by mistake would vanish from the reference.
    hidden = [path for path, _, in_schema in _api_routes(create_app(settings).routes) if not in_schema]
    assert hidden, "expected the admin UI pages to be hidden"
    assert all(p == "/admin" or p.startswith("/admin/") for p in hidden), hidden
