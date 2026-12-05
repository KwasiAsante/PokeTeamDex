"""Admin API (#357, design doc §4.3): edit preferences, export/import them as
YAML, start imports and read the unmatched list. Every route needs the
``X-Admin-Secret`` header to equal ``ADMIN_SECRET`` (with no secret set
they answer 403), or a signed-in admin UI session (#359).

    GET    /v1/admin/preferences                          the preferences (YAML structure, as JSON)
    GET    /v1/admin/preferences/export                   as YAML
    PUT    /v1/admin/preferences/export                   replace them all with a YAML body
    POST   /v1/admin/preferences/preview                  what a change would do, without saving it
    POST   /v1/admin/preferences/reset                    replace them with the image's preferences.yaml
    PUT    /v1/admin/preferences/rules/{target}/{scope}   a global candidate list (JSON list body)
    DELETE /v1/admin/preferences/rules/{target}/{scope}
    PUT    /v1/admin/pokemon/{key}/rules/{target}/{scope} one Pokémon's own list
    DELETE /v1/admin/pokemon/{key}/rules/{target}/{scope}
    PUT    /v1/admin/pokemon/{key}/pins/{field}?gen=      pin a file ({"source", "path", "note"})
    DELETE /v1/admin/pokemon/{key}/pins/{field}?gen=
    GET    /v1/admin/unmatched?source=&known=&status=     files with no PokéAPI name (status: todo,
                                                          expected, ignored or assigned)
    PUT    /v1/admin/files/keys?source=&path=             give a file Pokémon by hand ({"keys": [...]};
                                                          [] removes them)
    PUT    /v1/admin/files/ignored?source=&path=          leave an unmatched file out of the queue ({"note"})
    DELETE /v1/admin/files/ignored?source=&path=
    POST   /v1/admin/import/{source}?force=               start an import (a source name or "all")
    GET    /v1/admin/import                               the running or last import
    GET    /v1/admin/custom                               every custom file (#392)
    POST   /v1/admin/custom                               upload one (multipart), import it, optionally pin it
    PUT    /v1/admin/custom/credit?path=                  change its credit
    DELETE /v1/admin/custom?path=                         delete it and its pins

Run the service and open /docs for each route's parameters, bodies and
answers (#405).

A preference change flushes the backend's cache: only the Pokémon's rows
for a per-Pokémon change, everything for a global one. Each response says
how the flush went (``cache_flush``); a failed flush doesn't undo the change.
"""

from __future__ import annotations

import copy
import hmac
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, Security, UploadFile
from fastapi import Path as FastAPIPath
from fastapi.responses import PlainTextResponse

from app.admin.backend import pokemon_ids
from app.config import Settings
from app.importers import custom_import
from app.importers.common import SourceImportError
from app.importers.run import resolve_names, run_imports
from app.index.build import QUEUE_STATUSES, queue_rows
from app.index.db import aliases, canonical_key, connect, index_path, normalize_key
from app.lookup import prefs as prefs_mod
from app.lookup.prefs import FIELDS, SCOPES, TARGETS, PreferenceError, Preferences
from app.lookup.preview import preview
from app.schemas import (Candidate, CreditBody, CustomFilesResponse, DeleteCustomResult, FileKeysBody,
                         FileKeysResult, ImportJob, ImportPreferencesResult, NoteBody, Ok, OkFlushed, PinBody,
                         PreferencesDocument, PreviewBody, PreviewResult, UnmatchedResponse, UploadResult,
                         body_schema)
from app.openapi import (FIELD_SCHEMA, KIND_SCHEMA, SCOPE_SCHEMA, STATUS_SCHEMA, TARGET_SCHEMA, admin_secret,
                         gen_schema)
from app.ui.session import UI_HEADER, current_admin


def require_admin(request: Request, x_admin_secret: str | None = Security(admin_secret)) -> None:
    """``X-Admin-Secret`` (scripts), or a signed-in admin UI session (#359).
    A session only counts with the UI's own header, so another site can't
    use the cookie to change anything."""
    x_admin_secret = x_admin_secret or ""
    settings = request.app.state.settings
    if request.headers.get(UI_HEADER) == "1" and current_admin(request):
        return
    if not settings.admin_secret:
        raise HTTPException(403, "admin endpoints are disabled: set ADMIN_SECRET")
    if not hmac.compare_digest(x_admin_secret.encode(), settings.admin_secret.encode()):
        raise HTTPException(401, "invalid X-Admin-Secret")


_AUTH_ERRORS = {
    401: {"description": "Wrong `X-Admin-Secret`."},
    403: {"description": "Admin API disabled: no `ADMIN_SECRET` set."},
}
router = APIRouter(prefix="/v1/admin", dependencies=[Depends(require_admin)], responses=_AUTH_ERRORS)

PREFS, FILES, IMPORTS, CUSTOM = (["admin: preferences"], ["admin: files"], ["admin: imports"],
                                 ["admin: custom art"])

# Parameter types, for /docs (#405). The fixed lists render as dropdowns; the
# routes still check the values themselves (an unknown target is a 404).
Target = Annotated[str, FastAPIPath(
    description="A slot (artwork, home, battle_front, icon: every field of it) or one SpriteUrlsFull field."),
    TARGET_SCHEMA]
Scope = Annotated[str, FastAPIPath(
    description="any (every gen), none (no gen: the Pokédex) or a gen 1–9."), SCOPE_SCHEMA]
FieldName = Annotated[str, FastAPIPath(description="A SpriteUrlsFull field."), FIELD_SCHEMA]
Key = Annotated[str, FastAPIPath(description="PokéAPI Pokémon or form name, e.g. 'unown', 'shellos-east'. "
                                             "Not case-sensitive.",
                                 examples=["pikachu"])]
PinGen = Annotated[int, Query(ge=0, le=9, description="The gen the pin is for; 0 or omitted: every gen."),
                   gen_schema(every=True)]
FileSource = Annotated[str, Query(description="The file's source, e.g. 'pokeapi', 'showdown', 'custom'.")]
FilePath = Annotated[str, Query(description="The file's path within its source, as /v1/admin/unmatched gives it.")]

_CANDIDATES_EXAMPLE = {
    "summary": "PokéAPI's main folder, then Showdown",
    "value": [{"source": "pokeapi", "game": ""}, {"source": "showdown"}],
}
_CANDIDATES_DOC = (
    "A JSON list of candidates, tried in order; the first with a file wins. Each needs one of `source`, "
    "`use` (another field's answer) or `same_as: non-totem`, and may filter by `kind`, `gen`, `game`, "
    "`style`, `for` (pokemon or forms), `of: species`, `distinct` and `authoritative`. "
    "See sprites/app/lookup/prefs.py for the meaning of each."
)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def index_conn(request: Request) -> Iterator[sqlite3.Connection]:
    path = index_path(_settings(request).data_dir)
    if not path.is_file():
        raise HTTPException(503, "no sprite index yet: import sources and build it (python -m app.index build)")
    conn = connect(path)
    try:
        prefs_mod.ensure_seeded(conn)
        yield conn
    finally:
        conn.close()


def _flush(request: Request, ids: list[int] | None) -> str:
    return request.app.state.flush_cache(ids)


def _check_target(target: str, scope: str) -> None:
    if target not in TARGETS:
        raise HTTPException(404, f"unknown target {target!r}: a slot or a SpriteUrlsFull field")
    if scope not in SCOPES:
        raise HTTPException(404, f"unknown scope {scope!r}: any, none or 1-9")


def _check_key(conn: sqlite3.Connection, key: str) -> str:
    """The key preferences and files are stored under: ``key``, or its
    Pokémon's key when ``key`` is the Pokémon's default form (``unown-a`` →
    ``unown``, #390). Not case-sensitive."""
    key = normalize_key(key)
    if conn.execute("SELECT 1 FROM pokemon_key WHERE key = ?", (key,)).fetchone() is None:
        raise HTTPException(404, f"{key!r} is not a PokéAPI Pokémon or form name")
    return canonical_key(conn, key)


def _candidates(body: object, where: str):
    try:
        return prefs_mod.parse_candidates(body, where)
    except PreferenceError as exc:
        raise HTTPException(422, str(exc)) from None


def _save(conn: sqlite3.Connection, prefs: Preferences) -> None:
    prefs_mod.save(conn, prefs)


def _pokemon_flush(request: Request, conn: sqlite3.Connection, key: str) -> str:
    return _flush(request, pokemon_ids(conn, key))


# ── preferences ──────────────────────────────────────────────────────────────


@router.get("/preferences", summary="The stored preferences", tags=PREFS,
             response_model=PreferencesDocument, response_model_exclude_unset=True)
def get_preferences(conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Every rule and pin, in the structure of preferences.yaml, as JSON:
    ``{"version", "rules": {target: {scope: [candidate, ...]}}, "pokemon":
    {key: {"rules": {...}, "pins": [...]}}}``."""
    return prefs_mod.to_doc(prefs_mod.load(conn))


@router.get("/preferences/export", response_class=PlainTextResponse, summary="The preferences as YAML",
            tags=PREFS, responses={200: {"content": {"application/yaml": {"schema": {"type": "string"}}}}})
def export_preferences(conn: sqlite3.Connection = Depends(index_conn)) -> PlainTextResponse:
    """Every rule and pin as a YAML document: the format of
    sprites/preferences.yaml, and what ``PUT`` on this path takes back."""
    return PlainTextResponse(prefs_mod.to_yaml(prefs_mod.load(conn)), media_type="application/yaml")


# The body is read raw (YAML, not JSON); this tells /docs what to send.
_YAML_BODY = {"requestBody": {"required": True, "content": {"application/yaml": {
    "schema": {"type": "string"},
    "example": "version: 1\nrules:\n  artwork:\n    any:\n    - {source: pokeapi, game: ''}\n",
}}}}


@router.put("/preferences/export", summary="Replace every preference with a YAML document", tags=PREFS,
            openapi_extra=_YAML_BODY, responses={422: {"description": "Not a valid preferences document."}},
             response_model=ImportPreferencesResult, response_model_exclude_unset=True)
async def import_preferences(request: Request, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Replaces every rule and pin with the YAML document in the body (as
    ``GET`` on this path exports it) and flushes the backend's whole image
    cache. ``warnings`` lists what was saved but does nothing yet: rules or
    pins for an unknown name, and pins to files the index doesn't have."""
    text = (await request.body()).decode("utf-8", errors="replace")
    try:
        prefs = prefs_mod.from_yaml(text)
    except PreferenceError as exc:
        raise HTTPException(422, str(exc)) from None
    warnings = _unusable(conn, prefs)
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _flush(request, None), "warnings": warnings}


def _unusable(conn: sqlite3.Connection, prefs: Preferences) -> list[str]:
    """What a valid document can still get wrong (#391): rules or pins for a
    name that isn't a Pokémon or form, and pins to files the index doesn't
    have. Both are saved, but do nothing until fixed (or until an import
    brings the file)."""
    out = []
    keys = {r[0] for r in conn.execute("SELECT key FROM pokemon_key")}
    for key in sorted(set(prefs.pokemon_rules) | set(prefs.pins)):
        if keys and key not in keys:
            out.append(f"{key}: not a PokéAPI Pokémon or form name, so its rules and pins do nothing")
    for key, pins in sorted(prefs.pins.items()):
        for p in pins:
            if not _in_index(conn, p.source, p.path):
                out.append(f"{key}: {p.field}{f' (gen {p.gen})' if p.gen else ''} pins {p.source}/{p.path},"
                           " which is not in the index")
    for name, table, section in (("items", "item_key", prefs.items), ("misc", "misc_key", prefs.misc)):
        if section is None:
            continue
        known = {r[0] for r in conn.execute(f"SELECT key FROM {table}")}
        for key in sorted(set(section.own_rules) | set(section.pins)):
            if known and key not in known:
                out.append(f"{name}: {key}: not a{'n item' if name == 'items' else ' misc'} name,"
                           " so its rules and pins do nothing")
        for key, pins in sorted(section.pins.items()):
            for p in pins:
                if not _in_index(conn, p.source, p.path):
                    out.append(f"{name}: {key}: pins {p.source}/{p.path}, which is not in the index")
    return out


def _in_index(conn: sqlite3.Connection, source: str, path: str) -> bool:
    return conn.execute("SELECT 1 FROM asset WHERE source_id = ? AND path = ?", (source, path)).fetchone() is not None


@router.post("/preferences/preview", summary="What a change would do to the app's images, without saving it",
             tags=PREFS,
             response_model=PreviewResult, response_model_exclude_unset=True)
def preview_preferences(request: Request, body: Annotated[dict, Body(openapi_examples={
                            "rule": {"summary": "Set a global rule",
                                     "value": {"rule": {"key": None, "target": "icon", "scope": "any",
                                                        "cands": [{"source": "showdown"}]}}},
                            "pokemon_rule": {"summary": "Delete one Pokémon's own rule",
                                             "value": {"rule": {"key": "unown", "target": "artwork",
                                                                "scope": "any", "cands": None}}},
                            "yaml": {"summary": "A whole YAML document",
                                     "value": {"yaml": "version: 1\nrules: {}\n"}},
                            "reset": {"summary": "Reset to the image's preferences.yaml",
                                      "value": {"reset": True}},
                        }), body_schema(PreviewBody)],
                        conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Body: one of ``{"rule": {"key": <Pokémon or null>, "target", "scope",
    "cands": [...] or null to delete}}``, ``{"yaml": "<document>"}`` or
    ``{"reset": true}`` (the image's preferences.yaml). Returns, per field,
    every Pokémon/form whose file would change, before and after (#391)."""
    old = prefs_mod.load(conn)
    if "yaml" in body:
        try:
            new = prefs_mod.canonicalize(prefs_mod.from_yaml(str(body["yaml"])), aliases(conn))
        except PreferenceError as exc:
            raise HTTPException(422, str(exc)) from None
    elif body.get("reset") is True:
        new = prefs_mod.from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8"))
    elif isinstance(body.get("rule"), dict):
        rule = body["rule"]
        target, scope, key = str(rule.get("target")), str(rule.get("scope")), rule.get("key")
        _check_target(target, scope)
        new = copy.deepcopy(old)
        if key:
            key = _check_key(conn, str(key))
            table = new.pokemon_rules.setdefault(key, {})
        else:
            table = new.rules
        if rule.get("cands") is None:
            table.get(target, {}).pop(scope, None)
        else:
            table.setdefault(target, {})[scope] = _candidates(rule["cands"], f"{key or ''} {target}.{scope}".strip())
    else:
        raise HTTPException(422, 'body must be {"rule": {...}}, {"yaml": "..."} or {"reset": true}')
    return preview(conn, old, new, _settings(request))


@router.post("/preferences/reset", summary="Replace every preference with the image's preferences.yaml",
             tags=PREFS,
             response_model=OkFlushed, response_model_exclude_unset=True)
def reset_preferences(request: Request, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Throws away every edit: the rules and pins become the ones shipped in
    the image's sprites/preferences.yaml. Flushes the backend's whole image
    cache."""
    _save(conn, prefs_mod.from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8")))
    return {"ok": True, "cache_flush": _flush(request, None)}


@router.put("/preferences/rules/{target}/{scope}", summary="Set a global candidate list", tags=PREFS,
            responses={404: {"description": "Unknown target or scope."},
                       422: {"description": "Not a valid candidate list."}},
             response_model=OkFlushed, response_model_exclude_unset=True)
def put_rule(target: Target, scope: Scope, request: Request,
             body: Annotated[list, Body(description=_CANDIDATES_DOC,
                                        openapi_examples={"artwork": _CANDIDATES_EXAMPLE}),
                             body_schema(array_of=Candidate)],
             conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Sets the candidate list every Pokémon uses for this target and scope
    (unless it has its own). Flushes the backend's whole image cache."""
    _check_target(target, scope)
    prefs = prefs_mod.load(conn)
    prefs.rules.setdefault(target, {})[scope] = _candidates(body, f"{target}.{scope}")
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _flush(request, None)}


@router.delete("/preferences/rules/{target}/{scope}", summary="Remove a global candidate list", tags=PREFS,
               responses={404: {"description": "Unknown target or scope, or no such rule."}},
             response_model=OkFlushed, response_model_exclude_unset=True)
def delete_rule(target: Target, scope: Scope, request: Request,
                conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Removes the global list: the field falls back to the next scope
    (a gen → ``any``). Flushes the backend's whole image cache."""
    _check_target(target, scope)
    prefs = prefs_mod.load(conn)
    if scope not in prefs.rules.get(target, {}):
        raise HTTPException(404, f"no global rule {target}.{scope}")
    del prefs.rules[target][scope]
    if not prefs.rules[target]:
        del prefs.rules[target]
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _flush(request, None)}


@router.put("/pokemon/{key}/rules/{target}/{scope}", summary="Set one Pokémon's own candidate list",
            tags=PREFS, responses={404: {"description": "Unknown key, target or scope."},
                                   422: {"description": "Not a valid candidate list."}},
             response_model=OkFlushed, response_model_exclude_unset=True)
def put_pokemon_rule(key: Key, target: Target, scope: Scope, request: Request,
                     body: Annotated[list, Body(description=_CANDIDATES_DOC,
                                                openapi_examples={"artwork": _CANDIDATES_EXAMPLE}),
                                     body_schema(array_of=Candidate)],
                     conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Gives the Pokémon its own list for this target and scope, used instead
    of the global one. Flushes only this Pokémon's cached images."""
    key = _check_key(conn, key)
    _check_target(target, scope)
    prefs = prefs_mod.load(conn)
    prefs.pokemon_rules.setdefault(key, {}).setdefault(target, {})[scope] = _candidates(
        body, f"{key}: {target}.{scope}")
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _pokemon_flush(request, conn, key)}


@router.delete("/pokemon/{key}/rules/{target}/{scope}", summary="Remove one Pokémon's own candidate list",
               tags=PREFS, responses={404: {"description": "Unknown target or scope, or no such rule."}},
             response_model=OkFlushed, response_model_exclude_unset=True)
def delete_pokemon_rule(key: Key, target: Target, scope: Scope, request: Request,
                        conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """The Pokémon goes back to the global list. Flushes only this
    Pokémon's cached images."""
    _check_target(target, scope)
    key = canonical_key(conn, normalize_key(key))
    prefs = prefs_mod.load(conn)
    own = prefs.pokemon_rules.get(key, {})
    if scope not in own.get(target, {}):
        raise HTTPException(404, f"no rule {target}.{scope} for {key!r}")
    del own[target][scope]
    if not own[target]:
        del own[target]
    if not own:
        del prefs.pokemon_rules[key]
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _pokemon_flush(request, conn, key)}


@router.put("/pokemon/{key}/pins/{field}", summary="Pin a file for one Pokémon's field", tags=PREFS,
            responses={404: {"description": "Unknown key or field."},
                       422: {"description": "Bad body, or the file isn't in the index."}},
             response_model=OkFlushed, response_model_exclude_unset=True)
def put_pin(key: Key, field: FieldName, request: Request,
            body: Annotated[dict, Body(openapi_examples={"pin": {"summary": "Pin a HOME render", "value": {
                "source": "pokeapi", "path": "sprites/pokemon/other/home/201.png", "note": "chosen by hand"}}}),
                            body_schema(PinBody)],
            gen: PinGen = 0,
            conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """The field always uses this file for the Pokémon (for one gen, or every
    gen), whatever the rules say. Replaces a pin for the same field and gen.
    Flushes only this Pokémon's cached images."""
    key = _check_key(conn, key)
    if field not in FIELDS:
        raise HTTPException(404, f"{field!r} is not a SpriteUrlsFull field")
    try:
        pin = prefs_mod.parse_pin({**body, "field": field, "gen": gen}, f"{key}: {field}")
    except PreferenceError as exc:
        raise HTTPException(422, str(exc)) from None
    if conn.execute("SELECT 1 FROM asset WHERE source_id = ? AND path = ?",
                    (pin.source, pin.path)).fetchone() is None:
        raise HTTPException(422, f"{pin.source}/{pin.path} is not in the index")
    prefs = prefs_mod.load(conn)
    pins = [p for p in prefs.pins.get(key, []) if not (p.field == field and p.gen == gen)]
    prefs.pins[key] = pins + [pin]
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _pokemon_flush(request, conn, key)}


@router.delete("/pokemon/{key}/pins/{field}", summary="Remove a pin", tags=PREFS,
               responses={404: {"description": "No such pin."}},
             response_model=OkFlushed, response_model_exclude_unset=True)
def delete_pin(key: Key, field: FieldName, request: Request,
               gen: PinGen = 0,
               conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """The field goes back to its rules. ``gen`` must match the pin's (0 for
    an every-gen pin). Flushes only this Pokémon's cached images."""
    key = canonical_key(conn, normalize_key(key))
    prefs = prefs_mod.load(conn)
    pins = prefs.pins.get(key, [])
    kept = [p for p in pins if not (p.field == field and p.gen == gen)]
    if len(kept) == len(pins):
        raise HTTPException(404, f"no pin for {key!r} {field}" + (f" at gen {gen}" if gen else ""))
    if kept:
        prefs.pins[key] = kept
    else:
        del prefs.pins[key]
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _pokemon_flush(request, conn, key)}


# ── index ────────────────────────────────────────────────────────────────────


@router.get("/unmatched", summary="Files no PokéAPI name was found for", tags=FILES,
            responses={422: {"description": "Unknown status."}},
             response_model=UnmatchedResponse, response_model_exclude_unset=True)
def unmatched(source: str | None = Query(default=None, description="Only this source's files."),
              known: bool = Query(default=False, description="true: the expected extras (eggs, CAP, …) instead"),
              status: Annotated[str | None, Query(
                  description="todo (the queue), expected (eggs, CAP, …), ignored, or assigned (given "
                              "Pokémon by hand). Overrides known."), STATUS_SCHEMA] = None,
              conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """``{"count", "files": [{"source", "path", "reason", "guess"}, ...]}``:
    why the matcher gave up on each file, and its best guess. Ignored files
    add their ``note``; assigned files their ``keys``."""
    status = status or ("expected" if known else "todo")
    if status not in QUEUE_STATUSES:
        raise HTTPException(422, f"unknown status {status!r}: one of {', '.join(QUEUE_STATUSES)}")
    rows = queue_rows(conn, status, source=source)
    files = []
    for r in rows:
        f = {"source": r["source_id"], "path": r["path"], "reason": r["reason"], "guess": r["guess"]}
        if status == "ignored":
            f["note"] = r["note"]
        if status == "assigned":
            f["keys"] = sorted(r["keys"].split(",")) if r["keys"] else []
        files.append(f)
    return {"count": len(rows), "files": files}


def _asset_id(conn: sqlite3.Connection, source: str, path: str) -> int | None:
    row = conn.execute("SELECT id FROM asset WHERE source_id = ? AND path = ?", (source, path)).fetchone()
    return row[0] if row else None


@router.put("/files/keys", summary="Give a file Pokémon/forms by hand", tags=FILES,
            responses={404: {"description": "A key isn't a Pokémon or form name."},
                       422: {"description": "Bad body, or the file isn't in the index."}},
             response_model=FileKeysResult, response_model_exclude_unset=True)
def put_file_keys(request: Request, source: FileSource, path: FilePath,
                  body: Annotated[dict, Body(openapi_examples={
                      "assign": {"summary": "Assign two forms", "value": {"keys": ["unown-b", "unown-c"]}},
                      "clear": {"summary": "Remove the hand-made keys", "value": {"keys": []}},
                  }), body_schema(FileKeysBody)],
                  conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Replace the file's hand-made keys (``{"keys": []}`` removes them).
    Takes effect at once and survives rebuilds (manual_key). Keys the
    matcher found for the file stay. Flushes the cached images of every
    Pokémon that gained or lost the file."""
    raw = body.get("keys")
    if not isinstance(raw, list) or not all(isinstance(k, str) for k in raw):
        raise HTTPException(422, 'body must be {"keys": ["pokemon-or-form-name", ...]}')
    keys = list(dict.fromkeys(_check_key(conn, k) for k in raw if k.strip()))
    asset_id = _asset_id(conn, source, path)
    if asset_id is None and keys:
        raise HTTPException(422, f"{source}/{path} is not in the index")
    old = [r[0] for r in conn.execute(
        "SELECT pokemon_key FROM manual_key WHERE source_id = ? AND path = ? AND domain = 'pokemon'",
        (source, path))]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM manual_key WHERE source_id = ? AND path = ? AND domain = 'pokemon'",
                     (source, path))
        conn.executemany("INSERT INTO manual_key (source_id, path, pokemon_key, domain)"
                         " VALUES (?, ?, ?, 'pokemon')", [(source, path, k) for k in keys])
        if asset_id is not None:
            conn.execute("DELETE FROM asset_key WHERE asset_id = ? AND match = 'manual'", (asset_id,))
            conn.executemany("INSERT OR IGNORE INTO asset_key (asset_id, pokemon_key, match, domain)"
                             " VALUES (?, ?, 'manual', 'pokemon')",
                             [(asset_id, k) for k in keys])
            if keys:  # an assigned file is in use, not ignored
                conn.execute("DELETE FROM ignored_file WHERE source_id = ? AND path = ?", (source, path))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    ids = sorted({i for k in set(old) | set(keys) for i in pokemon_ids(conn, k)})
    return {"ok": True, "keys": keys, "cache_flush": _flush(request, ids)}


@router.put("/files/ignored", summary="Leave an unmatched file out of the queue", tags=FILES,
            responses={409: {"description": "The file is used by a Pokémon."},
                       422: {"description": "The file isn't in the index."}},
             response_model=Ok, response_model_exclude_unset=True)
def put_file_ignored(source: FileSource, path: FilePath,
                     body: Annotated[dict, Body(openapi_examples={
                         "note": {"summary": "With a note", "value": {"note": "a trainer sprite, not a Pokémon"}},
                     }), body_schema(NoteBody)] = {},
                     conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Moves the file to the ignored list, with an optional ``note`` saying
    why. A file some Pokémon uses can't be ignored."""
    asset_id = _asset_id(conn, source, path)
    if asset_id is None:
        raise HTTPException(422, f"{source}/{path} is not in the index")
    if conn.execute("SELECT 1 FROM asset_key WHERE asset_id = ?", (asset_id,)).fetchone():
        raise HTTPException(409, f"{source}/{path} is used by a Pokémon; remove its keys first")
    note = str(body.get("note") or "").strip()
    conn.execute("INSERT OR REPLACE INTO ignored_file VALUES (?, ?, ?)", (source, path, note))
    return {"ok": True}


@router.delete("/files/ignored", summary="Put an ignored file back in the queue", tags=FILES,
               responses={404: {"description": "The file isn't ignored."}},
             response_model=Ok, response_model_exclude_unset=True)
def delete_file_ignored(source: FileSource, path: FilePath,
                        conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    if conn.execute("DELETE FROM ignored_file WHERE source_id = ? AND path = ?", (source, path)).rowcount == 0:
        raise HTTPException(404, f"{source}/{path} is not ignored")
    return {"ok": True}


# ── imports ──────────────────────────────────────────────────────────────────


@router.post("/import/{source}", status_code=202, summary="Start an import in the background", tags=IMPORTS,
             responses={404: {"description": "Unknown source."},
                        409: {"description": "An import is already running."}},
             response_model=ImportJob, response_model_exclude_unset=True)
def start_import(source: Annotated[str, FastAPIPath(
                     description="A source name from sources.toml (pokeapi, koenig, showdown, custom), "
                                 "or 'all' for every enabled source.", examples=["all"])],
                 request: Request,
                 force: bool = Query(default=False,
                                     description="Import even when the source's revision hasn't changed.")) -> dict:
    """Downloads the source(s), publishes new revisions and rebuilds the
    index, in the background; then flushes the backend's whole image cache.
    Returns the job, as ``GET /v1/admin/import`` does: poll that for its
    ``status``, ``log`` and ``result``."""
    settings = _settings(request)
    try:
        names = resolve_names(settings, None if source == "all" else [source])
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None
    try:
        job = request.app.state.import_jobs.start(names, force=force)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from None
    return job.to_json()


@router.get("/import", summary="The running or last import", tags=IMPORTS,
            responses={404: {"description": "No import has run since the service started."}},
             response_model=ImportJob, response_model_exclude_unset=True)
def import_status(request: Request) -> dict:
    """``{"sources", "force", "status", "started_at", "finished_at",
    "result": {"imported", "up_to_date", "failed", "index"}, "error",
    "cache_flush", "log"}``."""
    job = request.app.state.import_jobs.current
    if job is None:
        raise HTTPException(404, "no import has run since the service started")
    return job.to_json()


# ── custom art (#392) ────────────────────────────────────────────────────────

MAX_UPLOAD = 20 * 1024 * 1024
# kind → the SpriteUrlsFull field prefix it fills
_KIND_FIELD = {"artwork": "official_artwork", "home": "home", "battle_front": "game_front", "icon": "icon"}
_MAGIC = {".png": (b"\x89PNG\r\n\x1a\n",), ".gif": (b"GIF87a", b"GIF89a"), ".webp": (b"RIFF",)}


def field_for(kind: str, shiny: bool, female: bool) -> str:
    """The SpriteUrlsFull field a custom file of this kind and variant fills."""
    return _KIND_FIELD[kind] + ("_female" if female else "") + ("_shiny" if shiny else "")


def _custom_pins(prefs: Preferences, path: str) -> list[dict]:
    return [{"key": key, "field": p.field, "gen": p.gen}
            for key, pins in sorted(prefs.pins.items()) for p in pins
            if p.source == "custom" and p.path == path]


def _reimport_custom(settings: Settings) -> str:
    """Publish the custom folder and rebuild the index; returns the index
    outcome. An import already running holds the locks: 409."""
    try:
        result = run_imports(settings, ["custom"], trigger="admin custom art", log=lambda *_a, **_k: None)
    except SourceImportError as exc:
        raise HTTPException(409, f"couldn't import the custom files: {exc}") from None
    if result.failed:
        raise HTTPException(409, f"couldn't import the custom files: {result.failed['custom']}")
    return result.index


@router.get("/custom", summary="Every custom file: what it is, its credit, where it's pinned", tags=CUSTOM,
             response_model=CustomFilesResponse, response_model_exclude_unset=True)
def list_custom(request: Request, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """``{"files": [...], "folder"}``: per file, what its name says (kind,
    shiny, female, gen, style, the field it fills), whether it's indexed (or
    the ``problem``), its URL, its credit and the pins that use it."""
    settings = _settings(request)
    return {"files": custom_files(conn, settings), "folder": str(custom_import.folder(settings))}


def custom_files(conn: sqlite3.Connection, settings: Settings) -> list[dict]:
    """Every file in the custom folder (#392): what its name says, whether
    it's indexed (or why not), its URL, credit and the pins that use it.
    Also the admin UI's Custom art tab."""
    credits = custom_import.credits_for(settings)
    prefs = prefs_mod.load(conn)
    out = []
    for path in custom_import.images(settings):
        if custom_import.domain_of(path) != "pokemon":
            continue  # item and misc art: indexed, listed by the item/misc admin (#418)
        key, _, name = path.partition("/")
        parsed = custom_import.parse_name(name)
        row = conn.execute(
            "SELECT a.id, s.revision FROM asset a JOIN source s ON s.id = a.source_id"
            " WHERE a.source_id = 'custom' AND a.path = ?", (path,)).fetchone()
        keys = [r[0] for r in conn.execute("SELECT pokemon_key FROM asset_key WHERE asset_id = ?",
                                           (row[0],))] if row else []
        reason = conn.execute("SELECT reason FROM unmatched WHERE asset_id = ?", (row[0],)).fetchone() if row else None
        out.append({
            "path": path, "key": canonical_key(conn, key), "name": name,
            "kind": parsed.kind if parsed else None, "shiny": parsed.shiny if parsed else False,
            "female": parsed.female if parsed else False, "gen": parsed.gen if parsed else None,
            "style": parsed.style if parsed else "",
            "field": field_for(parsed.kind, parsed.shiny, parsed.female) if parsed else None,
            "indexed": bool(keys), "keys": keys,
            "problem": reason[0] if reason else (None if row else "not imported yet: Import → custom"),
            "url": settings.file_url(f"custom/{row[1]}/{path}") if row else None,
            "credit": credits.get(path, {}), "used_by": _custom_pins(prefs, path),
        })
    return out


@router.post("/custom", summary="Upload a custom file, import it, and optionally pin it", tags=CUSTOM,
             responses={409: {"description": "Saved, but the import failed or the file couldn't be pinned."},
                        413: {"description": "Larger than 20 MB."},
                        422: {"description": "Bad form field, or the file isn't the image its extension says."}},
             response_model=UploadResult, response_model_exclude_unset=True)
async def upload_custom(
    request: Request,
    file: Annotated[UploadFile, File(description="A PNG, GIF or WebP image, at most 20 MB.")],
    key: Annotated[str, Form(description="PokéAPI Pokémon or form name it's for.")],
    kind: Annotated[str, Form(description="What kind of picture it is."), KIND_SCHEMA],
    shiny: bool = Form(False),
    female: bool = Form(False),
    gen: Annotated[int | None, Form(description="The gen of a battle_front sprite (battle sprites only)."),
                   gen_schema()] = None,
    style: str = Form("", description="Optional label to tell two files of the same kind apart."),
    artist: str = Form("", description="Who made it (required)."),
    link: str = Form("", description="Where it's from."),
    note: str = Form("", description="e.g. the licence or permission."),
    pin_field: Annotated[str, Form(description="Pin it to this field of the Pokémon; leave empty not to pin."),
                         FIELD_SCHEMA] = "",
    pin_gen: Annotated[int, Form(description="The gen for the pin; 0: every gen."),
                       gen_schema(every=True)] = 0,
    conn: sqlite3.Connection = Depends(index_conn),
) -> dict:
    """Saves ``file`` as ``<key>/<kind>[-flags].<ext>`` in the custom folder
    (replacing the same kind and variant), with its credit (``artist``
    required), then imports the source and rebuilds the index. With
    ``pin_field``, pins it to that field of ``key`` (every gen, or
    ``pin_gen``)."""
    settings = _settings(request)
    key = _check_key(conn, key)
    if pin_field and pin_field not in FIELDS:
        raise HTTPException(422, f"{pin_field!r} is not a SpriteUrlsFull field")
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, f"a custom file can be at most {MAX_UPLOAD // (1024 * 1024)} MB")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix in _MAGIC and not content.startswith(_MAGIC[suffix]):
        raise HTTPException(422, f"that file isn't a {suffix[1:].upper()} image")
    try:
        path = custom_import.write_upload(
            settings, key=key, kind=kind, shiny=shiny, female=female, gen=gen, style=style.strip().lower(),
            content=content, suffix=suffix, credit={"artist": artist, "link": link, "note": note})
    except ValueError as exc:  # CreditError too
        raise HTTPException(422, str(exc)) from None
    index = _reimport_custom(settings)
    pinned = None
    if pin_field:
        if conn.execute("SELECT 1 FROM asset WHERE source_id = 'custom' AND path = ?", (path,)).fetchone() is None:
            raise HTTPException(409, f"saved {path}, but it isn't in the index ({index}), so it wasn't pinned")
        prefs = prefs_mod.load(conn)
        pins = [p for p in prefs.pins.get(key, []) if not (p.field == pin_field and p.gen == pin_gen)]
        credit = artist.strip()
        prefs.pins[key] = pins + [prefs_mod.Pin(field=pin_field, source="custom", path=path, gen=pin_gen,
                                                note=f"Custom art by {credit}" if credit else "Custom art")]
        _save(conn, prefs)
        pinned = pin_field
    return {"ok": True, "path": path, "pinned": pinned, "index": index,
            "cache_flush": _pokemon_flush(request, conn, key)}


@router.put("/custom/credit", summary="Change a custom file's credit", tags=CUSTOM,
            responses={404: {"description": "No such custom file."},
                       422: {"description": "No artist."}},
             response_model=Ok, response_model_exclude_unset=True)
def put_custom_credit(request: Request,
                      path: Annotated[str, Query(
                          description="The file's path in the custom folder, e.g. 'unown/artwork.png'.")],
                      body: Annotated[dict, Body(openapi_examples={"credit": {"summary": "A credit", "value": {
                          "artist": "Someone", "link": "https://example.com/art", "note": "used with permission"}}}),
                          body_schema(CreditBody)],
                      ) -> dict:
    """Replaces the file's credit: ``artist`` (required), ``link`` and
    ``note``. Doesn't publish a new revision."""
    settings = _settings(request)
    if path not in custom_import.images(settings):
        raise HTTPException(404, f"no custom file {path!r}")
    try:
        custom_import.set_credit(settings, path, body)
    except custom_import.CreditError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"ok": True}


@router.delete("/custom", summary="Delete a custom file (and the pins that use it)", tags=CUSTOM,
               responses={404: {"description": "No such custom file."},
                          409: {"description": "Deleted, but the import failed."}},
             response_model=DeleteCustomResult, response_model_exclude_unset=True)
def delete_custom(request: Request,
                  path: str = Query(description="The file's path in the custom folder, e.g. 'unown/artwork.png'."),
                  conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Deletes the file and every pin that uses it (``unpinned``), then
    imports the custom source again and flushes the affected Pokémon."""
    settings = _settings(request)
    if not custom_import.delete_file(settings, path):
        raise HTTPException(404, f"no custom file {path!r}")
    prefs = prefs_mod.load(conn)
    unpinned = _custom_pins(prefs, path)
    if unpinned:
        for key in {u["key"] for u in unpinned}:
            kept = [p for p in prefs.pins[key] if not (p.source == "custom" and p.path == path)]
            if kept:
                prefs.pins[key] = kept
            else:
                del prefs.pins[key]
        _save(conn, prefs)
    index = _reimport_custom(settings)
    ids = sorted({i for u in unpinned for i in pokemon_ids(conn, u["key"])}) or None
    return {"ok": True, "unpinned": unpinned, "index": index, "cache_flush": _flush(request, ids)}
