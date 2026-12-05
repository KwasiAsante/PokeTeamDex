"""OpenAPI helpers (#405): what /docs shows for the service's parameters.

``WithJsonSchema`` only changes the published schema, so a fixed list of
values renders as a dropdown while validation stays exactly as the route
wrote it (an unknown ``target`` is still the route's own 404, not a 422).
Use them in ``Annotated[...]`` next to the ``Query``/``Path``/``Form``.
"""

from fastapi.security import APIKeyHeader
from pydantic import WithJsonSchema

from app.importers.custom_import import KINDS
from app.index.build import QUEUE_STATUSES
from app.lookup.prefs import DOMAIN_TARGETS, FIELDS, MISC, SCOPES, SPRITE, TARGETS

GENS = list(range(1, 10))

DESCRIPTION = """\
Self-hosted Pokémon sprites and artwork for PokeTeamDex.

The service has three parts:

| Part | Path | Who uses it |
|---|---|---|
| Files | `/files/<source>/<revision>/<path>` | Anyone: the images themselves, cached forever |
| Lookup API | `/v1/...` | The backend: which file fills each image field |
| Admin API | `/v1/admin/...` | Scripts and the admin UI at `/admin`: preferences, pins, imports |

**Keys.** A Pokémon is named by its PokéAPI Pokémon or form name: `pikachu`,
`giratina-origin`, `shellos-east`, `unown-b`; not case-sensitive (`Pikachu`
works). A Pokémon's default form name (`unown-a`) means the Pokémon itself
(`unown`).

**Fields.** Each image is one of 16 `SpriteUrlsFull` fields: a *slot*
(`official_artwork`, `home`, `game_front`, `icon`) plus optional `_female`
and `_shiny` (e.g. `home_female_shiny`).

**How a file is chosen.** For each field, a pin for the Pokémon wins. Else
the field's *rules*: an ordered list of candidates per *target* (a slot or
one field) and *scope* (`any`, `none` for the Pokédex, or a gen `1`–`9`).
The first candidate that has a file wins. Add `?explain=true` to
`GET /v1/pokemon/{key}/resolved` to see which rule chose each file.

**Admin access.** Click **Authorize** and enter the server's
`ADMIN_SECRET` as *AdminSecret*. With no `ADMIN_SECRET` set, the admin
API answers 403.
"""

TAGS = [
    {"name": "lookup", "description": "Read-only and public. Which file fills each image field for a Pokémon, an item "
                                  "or a misc entry (ribbons, marks, type icons…)."},
    {"name": "admin: preferences",
     "description": "The rules and pins that choose the files. Every change flushes the backend's image "
                    "cache (`cache_flush` in the response says how that went; a failed flush doesn't undo "
                    "the change)."},
    {"name": "admin: files",
     "description": "Files no Pokémon, item or misc name was found for, and assigning or ignoring them by hand."},
    {"name": "admin: imports", "description": "Download the image sources and rebuild the index."},
    {"name": "admin: items and misc",
     "description": "Rules and pins for item sprites and misc images (ribbons, marks, type icons, #418). "
                    "One field, `sprite`, and one scope, `any`. Item changes report `cache_flush: "
                    "skipped: items are not cached`; misc changes flush the backend's misc copy."},
    {"name": "admin: custom art", "description": "Upload, credit and delete hand-picked art (the `custom` source)."},
    {"name": "health", "description": "Liveness probe."},
]

admin_secret = APIKeyHeader(
    name="X-Admin-Secret", auto_error=False, scheme_name="AdminSecret",
    description="The server's ADMIN_SECRET.",
)


def enum_schema(values, default=None, *, type_: str = "string") -> WithJsonSchema:
    """A value from a fixed list, shown as a dropdown."""
    schema: dict = {"type": type_, "enum": list(values)}
    if default is not None:
        schema["default"] = default
    return WithJsonSchema(schema)


def gen_schema(*, every: bool = False) -> WithJsonSchema:
    """A generation, 1–9 (with 0 = every gen when ``every``)."""
    return enum_schema(([0] if every else []) + GENS, 0 if every else None, type_="integer")


TARGET_SCHEMA = enum_schema(TARGETS)
SCOPE_SCHEMA = enum_schema(SCOPES)
FIELD_SCHEMA = enum_schema(FIELDS)
KIND_SCHEMA = enum_schema(KINDS)
# Items and misc (#418): one field, one scope; misc global rules are per category.
SPRITE_SCHEMA = enum_schema((SPRITE,))
ANY_SCHEMA = enum_schema(("any",))
MISC_CATEGORY_SCHEMA = enum_schema(DOMAIN_TARGETS[MISC])
DOMAIN_SCHEMA = enum_schema(("pokemon", "item", "misc"))
STATUS_SCHEMA = enum_schema(QUEUE_STATUSES)


def install_body_schemas(app, models) -> None:
    """Add request-body models to components/schemas (#405).

    The admin routes take plain ``dict``/``list`` bodies and validate them
    themselves; their published schema points at these models instead
    (``app.schemas.body_schema``), so FastAPI wouldn't list them otherwise.
    """
    from fastapi.openapi.utils import get_openapi
    from pydantic.json_schema import models_json_schema

    def openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(title=app.title, version=app.version, description=app.description,
                             routes=app.routes, tags=app.openapi_tags)
        _, defs = models_json_schema([(m, "validation") for m in models],
                                     ref_template="#/components/schemas/{model}")
        components = schema.setdefault("components", {}).setdefault("schemas", {})
        for name, body in defs.get("$defs", {}).items():
            components.setdefault(name, body)
        app.openapi_schema = schema
        return schema

    app.openapi = openapi
