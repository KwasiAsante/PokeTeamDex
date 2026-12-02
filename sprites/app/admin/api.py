"""Admin API (#357, design doc §4.3): edit preferences, export/import them as
YAML, start imports and read the unmatched list. Every route needs the
``X-Admin-Secret`` header to equal ``ADMIN_SECRET`` (with no secret set
they answer 403), or a signed-in admin UI session (#359).

    GET    /v1/admin/preferences                          the preferences (YAML structure, as JSON)
    GET    /v1/admin/preferences/export                   as YAML
    PUT    /v1/admin/preferences/export                   replace them all with a YAML body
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

from fastapi import APIRouter, Body, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import PlainTextResponse

from app.admin.backend import pokemon_ids
from app.config import Settings
from app.importers import custom_import
from app.importers.common import SourceImportError
from app.importers.run import resolve_names, run_imports
from app.index.build import QUEUE_STATUSES, queue_rows
from app.index.db import aliases, canonical_key, connect, index_path
from app.lookup import prefs as prefs_mod
from app.lookup.prefs import FIELDS, SCOPES, TARGETS, PreferenceError, Preferences
from app.lookup.preview import preview
from app.ui.session import UI_HEADER, current_admin


def require_admin(request: Request, x_admin_secret: str = Header(default="")) -> None:
    """``X-Admin-Secret`` (scripts), or a signed-in admin UI session (#359).
    A session only counts with the UI's own header, so another site can't
    use the cookie to change anything."""
    settings = request.app.state.settings
    if request.headers.get(UI_HEADER) == "1" and current_admin(request):
        return
    if not settings.admin_secret:
        raise HTTPException(403, "admin endpoints are disabled: set ADMIN_SECRET")
    if not hmac.compare_digest(x_admin_secret.encode(), settings.admin_secret.encode()):
        raise HTTPException(401, "invalid X-Admin-Secret")


router = APIRouter(prefix="/v1/admin", tags=["admin"], dependencies=[Depends(require_admin)])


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
    ``unown``, #390)."""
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


@router.get("/preferences", summary="The stored preferences")
def get_preferences(conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    return prefs_mod.to_doc(prefs_mod.load(conn))


@router.get("/preferences/export", response_class=PlainTextResponse, summary="The preferences as YAML")
def export_preferences(conn: sqlite3.Connection = Depends(index_conn)) -> PlainTextResponse:
    return PlainTextResponse(prefs_mod.to_yaml(prefs_mod.load(conn)), media_type="application/yaml")


@router.put("/preferences/export", summary="Replace every preference with a YAML document")
async def import_preferences(request: Request, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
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
            if conn.execute("SELECT 1 FROM asset WHERE source_id = ? AND path = ?",
                            (p.source, p.path)).fetchone() is None:
                out.append(f"{key}: {p.field}{f' (gen {p.gen})' if p.gen else ''} pins {p.source}/{p.path},"
                           " which is not in the index")
    return out


@router.post("/preferences/preview", summary="What a change would do to the app's images, without saving it")
def preview_preferences(request: Request, body: dict = Body(...),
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


@router.post("/preferences/reset", summary="Replace every preference with the image's preferences.yaml")
def reset_preferences(request: Request, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    _save(conn, prefs_mod.from_yaml(prefs_mod.DEFAULT_YAML.read_text(encoding="utf-8")))
    return {"ok": True, "cache_flush": _flush(request, None)}


@router.put("/preferences/rules/{target}/{scope}", summary="Set a global candidate list")
def put_rule(target: str, scope: str, request: Request, body: list = Body(...),
             conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    _check_target(target, scope)
    prefs = prefs_mod.load(conn)
    prefs.rules.setdefault(target, {})[scope] = _candidates(body, f"{target}.{scope}")
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _flush(request, None)}


@router.delete("/preferences/rules/{target}/{scope}", summary="Remove a global candidate list")
def delete_rule(target: str, scope: str, request: Request,
                conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    _check_target(target, scope)
    prefs = prefs_mod.load(conn)
    if scope not in prefs.rules.get(target, {}):
        raise HTTPException(404, f"no global rule {target}.{scope}")
    del prefs.rules[target][scope]
    if not prefs.rules[target]:
        del prefs.rules[target]
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _flush(request, None)}


@router.put("/pokemon/{key}/rules/{target}/{scope}", summary="Set one Pokémon's own candidate list")
def put_pokemon_rule(key: str, target: str, scope: str, request: Request, body: list = Body(...),
                     conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    key = _check_key(conn, key)
    _check_target(target, scope)
    prefs = prefs_mod.load(conn)
    prefs.pokemon_rules.setdefault(key, {}).setdefault(target, {})[scope] = _candidates(
        body, f"{key}: {target}.{scope}")
    _save(conn, prefs)
    return {"ok": True, "cache_flush": _pokemon_flush(request, conn, key)}


@router.delete("/pokemon/{key}/rules/{target}/{scope}", summary="Remove one Pokémon's own candidate list")
def delete_pokemon_rule(key: str, target: str, scope: str, request: Request,
                        conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    _check_target(target, scope)
    key = canonical_key(conn, key)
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


@router.put("/pokemon/{key}/pins/{field}", summary="Pin a file for one Pokémon's field")
def put_pin(key: str, field: str, request: Request, body: dict = Body(...),
            gen: int = Query(default=0, ge=0, le=9, description="0 or omitted: every gen"),
            conn: sqlite3.Connection = Depends(index_conn)) -> dict:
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


@router.delete("/pokemon/{key}/pins/{field}", summary="Remove a pin")
def delete_pin(key: str, field: str, request: Request,
               gen: int = Query(default=0, ge=0, le=9),
               conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    key = canonical_key(conn, key)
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


@router.get("/unmatched", summary="Files no PokéAPI name was found for")
def unmatched(source: str | None = None,
              known: bool = Query(default=False, description="true: the expected extras (eggs, CAP, …) instead"),
              status: str | None = Query(default=None, description="todo, expected, ignored or assigned;"
                                                                     " overrides known"),
              conn: sqlite3.Connection = Depends(index_conn)) -> dict:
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


@router.put("/files/keys", summary="Give a file Pokémon/forms by hand")
def put_file_keys(request: Request, source: str, path: str, body: dict = Body(...),
                  conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    """Replace the file's hand-made keys (``{"keys": []}`` removes them).
    Takes effect at once and survives rebuilds (manual_key). Keys the
    matcher found for the file stay."""
    raw = body.get("keys")
    if not isinstance(raw, list) or not all(isinstance(k, str) for k in raw):
        raise HTTPException(422, 'body must be {"keys": ["pokemon-or-form-name", ...]}')
    keys = list(dict.fromkeys(_check_key(conn, k.strip().lower()) for k in raw if k.strip()))
    asset_id = _asset_id(conn, source, path)
    if asset_id is None and keys:
        raise HTTPException(422, f"{source}/{path} is not in the index")
    old = [r[0] for r in conn.execute(
        "SELECT pokemon_key FROM manual_key WHERE source_id = ? AND path = ?", (source, path))]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM manual_key WHERE source_id = ? AND path = ?", (source, path))
        conn.executemany("INSERT INTO manual_key VALUES (?, ?, ?)", [(source, path, k) for k in keys])
        if asset_id is not None:
            conn.execute("DELETE FROM asset_key WHERE asset_id = ? AND match = 'manual'", (asset_id,))
            conn.executemany("INSERT OR IGNORE INTO asset_key VALUES (?, ?, 'manual')",
                             [(asset_id, k) for k in keys])
            if keys:  # an assigned file is in use, not ignored
                conn.execute("DELETE FROM ignored_file WHERE source_id = ? AND path = ?", (source, path))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    ids = sorted({i for k in set(old) | set(keys) for i in pokemon_ids(conn, k)})
    return {"ok": True, "keys": keys, "cache_flush": _flush(request, ids)}


@router.put("/files/ignored", summary="Leave an unmatched file out of the queue")
def put_file_ignored(source: str, path: str, body: dict = Body(default={}),
                     conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    asset_id = _asset_id(conn, source, path)
    if asset_id is None:
        raise HTTPException(422, f"{source}/{path} is not in the index")
    if conn.execute("SELECT 1 FROM asset_key WHERE asset_id = ?", (asset_id,)).fetchone():
        raise HTTPException(409, f"{source}/{path} is used by a Pokémon; remove its keys first")
    note = str(body.get("note") or "").strip()
    conn.execute("INSERT OR REPLACE INTO ignored_file VALUES (?, ?, ?)", (source, path, note))
    return {"ok": True}


@router.delete("/files/ignored", summary="Put an ignored file back in the queue")
def delete_file_ignored(source: str, path: str, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
    if conn.execute("DELETE FROM ignored_file WHERE source_id = ? AND path = ?", (source, path)).rowcount == 0:
        raise HTTPException(404, f"{source}/{path} is not ignored")
    return {"ok": True}


# ── imports ──────────────────────────────────────────────────────────────────


@router.post("/import/{source}", status_code=202, summary="Start an import in the background")
def start_import(source: str, request: Request, force: bool = False) -> dict:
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


@router.get("/import", summary="The running or last import")
def import_status(request: Request) -> dict:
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


@router.get("/custom", summary="Every custom file: what it is, its credit, where it's pinned")
def list_custom(request: Request, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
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


@router.post("/custom", summary="Upload a custom file, import it, and optionally pin it")
async def upload_custom(
    request: Request,
    file: UploadFile = File(...),
    key: str = Form(...),
    kind: str = Form(...),
    shiny: bool = Form(False),
    female: bool = Form(False),
    gen: int | None = Form(None),
    style: str = Form(""),
    artist: str = Form(""),
    link: str = Form(""),
    note: str = Form(""),
    pin_field: str = Form(""),
    pin_gen: int = Form(0),
    conn: sqlite3.Connection = Depends(index_conn),
) -> dict:
    """Saves ``file`` as ``<key>/<kind>[-flags].<ext>`` in the custom folder
    (replacing the same kind and variant), with its credit (``artist``
    required), then imports the source and rebuilds the index. With
    ``pin_field``, pins it to that field of ``key`` (every gen, or
    ``pin_gen``)."""
    settings = _settings(request)
    key = _check_key(conn, key.strip().lower())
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


@router.put("/custom/credit", summary="Change a custom file's credit")
def put_custom_credit(request: Request, path: str, body: dict = Body(...)) -> dict:
    settings = _settings(request)
    if path not in custom_import.images(settings):
        raise HTTPException(404, f"no custom file {path!r}")
    try:
        custom_import.set_credit(settings, path, body)
    except custom_import.CreditError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"ok": True}


@router.delete("/custom", summary="Delete a custom file (and the pins that use it)")
def delete_custom(request: Request, path: str, conn: sqlite3.Connection = Depends(index_conn)) -> dict:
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
