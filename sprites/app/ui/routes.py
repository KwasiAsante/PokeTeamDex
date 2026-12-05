"""Admin web UI (#359, design doc §4.5): server-rendered pages (Jinja2 +
HTMX) under /admin.

The pages only read. Every change (pins, preferences, imports) is a call
from the page's script to the admin API (/v1/admin), so the UI can't do
anything the API can't.

    GET  /admin                          → the Pokémon list
    GET  /admin/login, POST /admin/login sign in with a PokeTeamDex account in ADMIN_EMAILS
    POST /admin/logout
    GET  /admin/pokemon?q=&gen=&game=&type=&sort=&forms=
                                         every Pokémon in dex order, with the app Pokédex's filters
    GET  /admin/pokemon/{key}?gen=&species=
                                         every file per SpriteUrlsFull field; click one to pin it
    GET  /admin/pokemon/{key}/icon       redirect to the key's icon (the list loads them lazily)
    GET  /admin/pins                     every pin, by Pokémon; then item and misc pins (#419)

Items and misc have their own pages: app/ui/domain_pages.py.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.config import Settings
from app.importers import custom_import
from app.index.db import alias_labels, connect, index_path
from app.lookup import prefs as prefs_mod
from app.lookup.chooser import Asset, Chooser, Choice, IndexOutdated
from app.lookup.prefs import FIELDS, SCOPES, SLOTS, TARGETS
from app.ui.defaults import describe
from app.ui.listing import Filters, forms_of, listing
from app.ui.session import SignInError, current_admin, sign_in

logger = logging.getLogger(__name__)

UI_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=UI_DIR / "templates")

router = APIRouter(prefix="/admin", include_in_schema=False)

GENS = tuple(range(1, 10))
SLOT_LABELS = {"artwork": "Official artwork", "home": "HOME", "battle_front": "Battle sprite", "icon": "Icon"}
# Asset kinds shown under each slot: a candidate's `kind` can pick
# Dream World art for the artwork fields.
SLOT_KINDS = {"artwork": ("artwork", "dream_world"), "home": ("home",),
              "battle_front": ("battle_front",), "icon": ("icon",)}
# Small pixel art is scaled up without blurring.
PIXEL_SLOTS = {"battle_front", "icon"}
PIXEL_KINDS = {"battle_front", "icon"}  # asset kinds drawn pixel-sharp
SCOPE_LABELS = {"any": "every gen and the Pokédex", "none": "Pokédex (no gen)",
                **{str(g): f"gen {g}" for g in range(1, 10)}}


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _csp(settings: Settings) -> str:
    img = "'self' data:"
    if settings.public_base_url:
        origin = urlparse(settings.public_base_url)
        img += f" {origin.scheme}://{origin.netloc}"
    return (f"default-src 'self'; img-src {img}; script-src 'self'; style-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


def render(request: Request, name: str, status: int = 200, **context) -> HTMLResponse:
    response = templates.TemplateResponse(request, name, {"admin": current_admin(request), **context},
                                          status_code=status)
    response.headers["Content-Security-Policy"] = _csp(_settings(request))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _login_redirect(request: Request) -> Response:
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if request.headers.get("HX-Request"):
        # An expired session in the middle of a page: send the whole page there.
        return Response(status_code=204, headers={"HX-Redirect": f"/admin/login?next={quote(target)}"})
    return RedirectResponse(f"/admin/login?next={quote(target)}", status_code=303)


def _safe_next(target: str | None) -> str:
    # Only paths in this UI, never another host.
    if target and target.startswith("/admin") and not target.startswith("//"):
        return target
    return "/admin/pokemon"


# ── sign-in ──────────────────────────────────────────────────────────────────


@router.get("")
def home(request: Request) -> Response:
    return RedirectResponse("/admin/pokemon", status_code=303)


@router.get("/login")
def login_page(request: Request, next: str | None = None) -> Response:
    if current_admin(request):
        return RedirectResponse(_safe_next(next), status_code=303)
    settings = _settings(request)
    disabled = None
    if not settings.admin_email_set:
        disabled = "Sign-in is disabled: set ADMIN_EMAILS."
    elif not settings.backend_url:
        disabled = "Sign-in is unavailable: BACKEND_URL is not set."
    return render(request, "login.html", next=_safe_next(next), error=disabled, disabled=bool(disabled))


@router.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...),
          next: str = Form(default="/admin/pokemon")) -> Response:
    try:
        account = sign_in(_settings(request), email.strip(), password,
                          transport=getattr(request.app.state, "auth_transport", None))
    except SignInError as exc:
        logger.warning("admin UI sign-in refused for %s: %s", email.strip(), exc)
        return render(request, "login.html", status=401, next=_safe_next(next), error=str(exc),
                      email=email, disabled=False)
    logger.info("admin UI sign-in: %s", account)
    response = RedirectResponse(_safe_next(next), status_code=303)
    request.app.state.sessions.set_cookie(response, account)
    return response


@router.post("/logout")
def logout(request: Request) -> Response:
    logger.info("admin UI sign-out: %s", current_admin(request) or "(no session)")
    response = RedirectResponse("/admin/login", status_code=303)
    request.app.state.sessions.clear_cookie(response)
    return response


# ── Pokémon browser ──────────────────────────────────────────────────────────


class _NoIndex(Exception):
    pass


def _open(settings: Settings):
    path = index_path(settings.data_dir)
    if not path.is_file():
        raise _NoIndex()
    conn = connect(path)
    prefs_mod.ensure_seeded(conn)
    return conn


def _no_index(request: Request) -> HTMLResponse:
    return render(request, "message.html", status=503, title="No sprite index yet",
                  message="Import the sources and build the index first: python -m app.index build")


@router.get("/pokemon")
def pokemon_index(request: Request, q: str = "", gen: str = "", game: str = "",
                  type: str = "", sort: str = "dex", forms: bool = False) -> Response:
    # The filter form sends every field, so "All" arrives as an empty value.
    if not current_admin(request):
        return _login_redirect(request)
    try:
        conn = _open(_settings(request))
    except _NoIndex:
        return _no_index(request)
    filters = Filters(q=q.strip(), gen=_gen(gen), game=game or None, type=type or None, sort=sort, forms=forms)
    try:
        result = listing(conn, filters)
    finally:
        conn.close()
    name = "_results.html" if request.headers.get("HX-Request") else "pokemon_index.html"
    return render(request, name, f=result.filters, result=result)


def _gen(value: str) -> int | None:
    """1-9, or None for empty or anything else (no 422 page for a bad URL)."""
    return int(value) if value.isdigit() and 1 <= int(value) <= 9 else None


@router.get("/pokemon/{key}/icon")
def pokemon_icon(request: Request, key: str) -> Response:
    """The key's Pokédex icon, as a redirect, so the list renders at once
    and each row's icon loads when it scrolls into view."""
    if not current_admin(request):
        return Response(status_code=401)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return Response(status_code=503)
    try:
        chooser = Chooser(conn, prefs_mod.load(conn))
        try:
            icon = chooser.choose(key, None, fields=("icon",))["icon"] if chooser.is_key(key) else None
        except IndexOutdated:
            icon = None
    finally:
        conn.close()
    target = settings.file_url(icon.asset.file) if icon else "/admin/static/no-icon.svg"
    return RedirectResponse(target, status_code=302, headers={"Cache-Control": "private, max-age=60"})


@router.get("/pins")
def pins_page(request: Request) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        chooser = Chooser(conn, prefs_mod.load(conn))
        labels = alias_labels(conn)
        order = list(FIELDS)
        groups = []
        for key in sorted(chooser.prefs.pins):
            rows = []
            for p in sorted(chooser.prefs.pins[key], key=lambda p: (order.index(p.field), p.gen)):
                asset = chooser.file(p.source, p.path)
                rows.append({"pin": p, "url": settings.file_url(asset.file) if asset else None,
                             "pixel": FIELDS[p.field][0] in PIXEL_SLOTS})
            groups.append({"key": key, "label": labels.get(key, key), "pins": rows})
        from app.ui.domain_pages import domain_pin_groups  # it imports this module
        domains = domain_pin_groups(conn, settings, chooser.prefs)
    finally:
        conn.close()
    name = "_pins.html" if request.headers.get("HX-Request") else "pins.html"
    return render(request, name, groups=groups, total=sum(len(g["pins"]) for g in groups), domains=domains)


@dataclass
class Thumb:
    asset: Asset
    url: str
    label: str
    chosen: bool
    pinned: bool
    from_species: str | None = None
    credit: str = ""  # a custom file's artist (#392)


@dataclass
class Group:
    source: str
    thumbs: list[Thumb] = field(default_factory=list)
    kind: str = ""  # set for a group of another kind's files (cross-kind pins, #391)

    @property
    def has_chosen(self) -> bool:
        return any(t.chosen for t in self.thumbs)


@dataclass
class Row:
    field: str
    variant: str
    choice: Choice | None
    url: str | None
    pin: prefs_mod.Pin | None
    groups: list[Group]
    # Files of other kinds, same shiny/female variant: pinnable to this field
    # too (#391), e.g. a HOME render as official artwork when none exists.
    other: list[Group] = field(default_factory=list)

    @property
    def count(self) -> int:
        return sum(len(g.thumbs) for g in self.groups)

    @property
    def other_count(self) -> int:
        return sum(len(g.thumbs) for g in self.other)


def _thumb_label(a: Asset) -> str:
    parts = [p for p in (a.game, a.style) if p]
    if a.gen and not a.game:
        parts.insert(0, f"gen {a.gen}")
    if a.kind == "dream_world":
        parts.insert(0, "dream world")
    if a.bonus:
        parts.append("bonus")
    return " · ".join(parts) or "default"


def _variant(name: str) -> str:
    _, shiny, female = FIELDS[name]
    return " ".join(w for w, on in (("female", female), ("shiny", shiny)) if on) or "regular"


def browser_rows(chooser: Chooser, settings: Settings, key: str, gen: int | None,
                 with_species: bool) -> dict[str, list[Row]]:
    """Per slot, one row per field: the chosen file, its pin, and every file
    that could fill it, grouped by source."""
    choices = chooser.choose(key, gen)
    credits = custom_import.credits_for(settings)
    pool = [(a, None) for a in chooser.assets(key)]
    if with_species:
        own = {a.id for a, _ in pool}
        pool += [(a, base) for base in chooser._species_default(key)
                 for a in chooser.assets(base) if a.id not in own]
    out: dict[str, list[Row]] = {}
    for name, (slot, shiny, female) in FIELDS.items():
        choice = choices[name]
        pin = chooser.prefs.pin(key, name, gen)
        groups: dict[str, Group] = {}
        other: dict[tuple[str, str], Group] = {}
        for a, base in pool:
            if a.shiny != shiny or a.female != female:
                continue
            own_kind = a.kind in SLOT_KINDS[slot]
            if a.kind == "battle_front" and gen and a.gen not in (gen, None):
                continue  # a gen's view shows that gen's battle sprites
            chosen = choice is not None and choice.asset.id == a.id
            thumb = Thumb(asset=a, url=settings.file_url(a.file), label=_thumb_label(a), chosen=chosen,
                          pinned=chosen and choice.why == "pin", from_species=base,
                          credit=credits.get(a.path, {}).get("artist", "") if a.source == "custom" else "")
            if own_kind:
                groups.setdefault(a.source, Group(a.source)).thumbs.append(thumb)
            else:
                other.setdefault((a.kind, a.source), Group(a.source, kind=a.kind)).thumbs.append(thumb)
        for g in (*groups.values(), *other.values()):
            g.thumbs.sort(key=lambda t: (not t.chosen, t.from_species is not None, t.asset.gen or 0,
                                         t.asset.game or "", t.asset.style, t.asset.path))
        out.setdefault(slot, []).append(Row(
            field=name, variant=_variant(name), choice=choice,
            url=settings.file_url(choice.asset.file) if choice else None, pin=pin,
            groups=sorted(groups.values(), key=lambda g: (not g.has_chosen, g.source)),
            other=sorted(other.values(), key=lambda g: (not g.has_chosen, g.kind, g.source))))
    return out


@router.get("/pokemon/{key}")
def pokemon_page(request: Request, key: str,
                 gen: int | None = Query(default=None, ge=1, le=9),
                 species: bool = False) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        chooser = Chooser(conn, prefs_mod.load(conn))
        if not chooser.is_key(key):
            return render(request, "message.html", status=404, title="Not found",
                          message=f"{key!r} is not a PokéAPI Pokémon or form name.")
        base = chooser.canonical(key)
        if base != key:  # a default form is its Pokémon's page (#390)
            query = f"?{request.url.query}" if request.url.query else ""
            return RedirectResponse(f"/admin/pokemon/{quote(base)}{query}", status_code=303)
        try:
            rows = browser_rows(chooser, settings, key, gen, species)
        except IndexOutdated as exc:
            return render(request, "message.html", status=503, title="Index outdated", message=str(exc))
        bases = chooser._species_default(key)
        forms = forms_of(conn, key)
        pins = sorted(chooser.prefs.pins.get(key, []), key=lambda p: (list(FIELDS).index(p.field), p.gen))
        own = chooser.prefs.pokemon_rules.get(key, {})
        own_rules = [{"target": t, "scope": s, "cands": [describe(c) for c in own[t][s]]}
                     for t in TARGETS if t in own for s in SCOPES if s in own[t]]
        label = next((f["label"] for f in forms if f["key"] == key), key)
    finally:
        conn.close()
    name = "_panel.html" if request.headers.get("HX-Request") else "pokemon.html"
    return render(request, name, key=key, label=label, gen=gen, gens=GENS, species=species, bases=bases, rows=rows,
                  pins=pins, forms=forms, slot_labels=SLOT_LABELS, slots=SLOTS, pixel_slots=PIXEL_SLOTS,
                  pixel_kinds=PIXEL_KINDS, own_rules=own_rules, targets=TARGETS, scopes=SCOPES,
                  scope_labels=SCOPE_LABELS)
