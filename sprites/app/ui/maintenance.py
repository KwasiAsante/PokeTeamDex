"""Admin UI maintenance pages (#359): the unmatched queue and imports. Like
every UI page they only read; assigning, ignoring and importing are the
page's script calling the admin API.

    GET /admin/unmatched?status=&source=&domain=
                                           files with no name: to do, expected, ignored, assigned;
                                           Pokémon, item or misc files (#419)
    GET /admin/imports                     per source: revisions, size, index counts; the last run
    GET /admin/imports/job                 the running or last import (htmx; polls while running)
    GET /admin/imports/{source}/diff       what the current revision changed from the previous one (htmx)
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

from fastapi import APIRouter, Request
from fastapi.responses import Response

from app.config import Settings
from app.importers import history
from app.importers.revisions import Diff, RevisionInfo, RevisionStore, diff_manifests
from app.importers.sources import CustomSource, GitSource, load_sources
from app.index.build import QUEUE_STATUSES, queue
from app.index.db import DOMAINS
from app.ui.defaults import cached
from app.ui.routes import PIXEL_SLOTS, _login_redirect, _no_index, _NoIndex, _open, _settings, render
from app.ui.session import current_admin

router = APIRouter(prefix="/admin", include_in_schema=False)

DOMAIN_LABELS = {"pokemon": "Pokémon", "item": "Items", "misc": "Misc"}
STATUS_LABELS = {"todo": "To do", "expected": "Expected extras", "ignored": "Ignored", "assigned": "Assigned by hand"}
DIFF_SAMPLE = 200  # paths listed per change type; the rest are counted


# ── unmatched queue ──────────────────────────────────────────────────────────


@router.get("/unmatched")
def unmatched_page(request: Request, status: str = "todo", source: str = "", domain: str = "") -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    status = status if status in QUEUE_STATUSES else "todo"
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        revisions = dict(conn.execute("SELECT id, revision FROM source ORDER BY id").fetchall())
        source = source if source in revisions else ""
        domain = domain if domain in DOMAINS else ""
        everything = queue(conn, domain=domain or None)
        counts = {s: len(rows) for s, rows in everything.items()}
        rows = [{
            "source": r["source_id"], "path": r["path"], "reason": r["reason"], "guess": r["guess"] or "",
            "note": r["note"] or "", "keys": sorted(r["keys"].split(",")) if r["keys"] else [],
            "url": settings.file_url(f"{r['source_id']}/{revisions[r['source_id']]}/{r['path']}"),
            "pixel": r["kind"] in PIXEL_SLOTS or r["domain"] == "item", "domain": r["domain"],
        } for r in everything[status] if not source or r["source_id"] == source]
        keys = cached(conn, "keys", compute=lambda: {
            "pokemon": [r[0] for r in conn.execute("SELECT key FROM pokemon_key ORDER BY key")],
            "item": [r[0] for r in conn.execute("SELECT key FROM item_key ORDER BY key")],
            "misc": [r[0] for r in conn.execute("SELECT key FROM misc_key ORDER BY key")]})
        # Key datalists only for the domains on the page.
        keys = {d: ks for d, ks in keys.items() if any(r["domain"] == d for r in rows)}
    finally:
        conn.close()
    # Expected extras come in a few big groups (CAP, eggs, …): one section per reason.
    groups = ([(reason, list(items)) for reason, items in groupby(
        sorted(rows, key=lambda r: (r["reason"], r["source"], r["path"])), key=lambda r: r["reason"])]
        if status == "expected" else [])
    query = f"?status={status}" + (f"&source={source}" if source else "") + (f"&domain={domain}" if domain else "")
    name = "_unmatched.html" if request.headers.get("HX-Request") else "unmatched.html"
    return render(request, name, state=status, source=source, sources=list(revisions), counts=counts,
                  labels=STATUS_LABELS, rows=rows, groups=groups, keys=keys, reload=f"/admin/unmatched{query}",
                  domain=domain, domain_labels=DOMAIN_LABELS)


# ── imports ──────────────────────────────────────────────────────────────────


@dataclass
class SourceView:
    name: str
    enabled: bool
    upstream: str  # where it comes from, for people
    current: RevisionInfo | None
    previous: RevisionInfo | None
    indexed: int | None  # files in the index (None: not indexed)
    todo: int
    is_names: bool  # pokeapi-data: names and dex data, not images


def _upstream(source) -> str:
    if isinstance(source, GitSource):
        return f"{source.repo} @ {source.ref}"
    if isinstance(source, CustomSource):
        return "<DATA_DIR>/custom/: uploads and files dropped there (#392)"
    return getattr(source, "base_url", "") or "Pokémon Showdown"


@router.get("/imports")
def imports_page(request: Request) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        sources = load_sources(settings.data_dir)
        problem = None
    except ValueError as exc:  # a broken sources.toml
        sources, problem = {}, str(exc)
    indexed: dict[str, int] = {}
    todo: dict[str, int] = {}
    built_at = None
    try:
        conn = _open(settings)
    except _NoIndex:
        conn = None
    if conn is not None:
        try:
            indexed = dict(conn.execute("SELECT id, asset_count FROM source").fetchall())
            for r in queue(conn)["todo"]:
                todo[r["source_id"]] = todo.get(r["source_id"], 0) + 1
            row = conn.execute("SELECT value FROM meta WHERE key = 'built_at'").fetchone()
            built_at = row[0] if row else None
        finally:
            conn.close()
    views = []
    for name, source in sources.items():
        state = RevisionStore(settings, name).load_state()
        views.append(SourceView(name=name, enabled=source.enabled, upstream=_upstream(source),
                                current=state.current, previous=state.previous, indexed=indexed.get(name),
                                todo=todo.get(name, 0), is_names=name == "pokeapi-data"))
    return render(request, "imports.html", sources=views, built_at=built_at, problem=problem,
                  job=_job(request))


def _job(request: Request) -> dict | None:
    """The running or last import: the admin API's job if one ran since the
    service started (it has the log), else the last recorded run."""
    job = request.app.state.import_jobs.current
    if job is not None:
        data = job.to_json()
        if data["result"]:
            data.update(data.pop("result"))
        data["trigger"] = "admin API"
        data["log"] = data["log"][-60:]
        return data
    return history.last_run(_settings(request))


@router.get("/imports/job")
def import_job(request: Request) -> Response:
    if not current_admin(request):
        return Response(status_code=401)
    return render(request, "_job.html", job=_job(request))


@router.get("/imports/{source}/diff")
def import_diff(request: Request, source: str) -> Response:
    if not current_admin(request):
        return Response(status_code=401)
    settings = _settings(request)
    try:
        names = load_sources(settings.data_dir)
    except ValueError:
        names = {}
    if source not in names:
        return Response(status_code=404)
    diff = _diff(settings, source)
    return render(request, "_diff.html", source=source, diff=diff, sample=DIFF_SAMPLE)


_DIFFS: dict[tuple, Diff | None] = {}


def _diff(settings: Settings, source: str) -> Diff | None:
    """Current vs previous revision, from their manifests (cached: they
    never change once written). None when there's no previous revision."""
    store = RevisionStore(settings, source)
    state = store.load_state()
    if state.current is None or state.previous is None:
        return None
    key = (str(settings.data_dir), source, state.current.revision, state.previous.revision)
    if key not in _DIFFS:
        if len(_DIFFS) > 32:
            _DIFFS.clear()
        old = store.load_manifest(state.previous.revision)
        new = store.load_manifest(state.current.revision)
        _DIFFS[key] = diff_manifests(old, new) if old and new else None
    return _DIFFS[key]
