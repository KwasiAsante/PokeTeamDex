"""Admin UI preference pages (#359): global defaults and the advanced rule
editor. Like every UI page they only read; saving is the page's script
calling PUT/DELETE /v1/admin/preferences/rules/{target}/{scope}.

    GET /admin/defaults?tab=&sample=           per field: what it uses on a tab, with a preview
    GET /admin/defaults/options?field=&tab=    every source/style that could fill it (htmx)
    GET /admin/rules                           every global rule list
    GET /admin/rules/{target}/{scope}          edit one list: reorder, add, remove, every option
    GET /admin/pokemon/{key}/rules/{target}/{scope}
                                               the same editor for one Pokémon's own list (#391)
    GET /admin/preferences                     the Preferences hub (#391): its Defaults tab
    GET /admin/preferences/overrides           every Pokémon's (then item's and misc entry's, #419) own
                                               pins and rules, as images
    GET /admin/preferences/yaml                every preference as YAML: edit, save, download,
                                               restore the repo's preferences.yaml
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from app.admin.api import custom_files
from app.importers import custom_import
from app.index.db import alias_labels, canonical_key
from app.lookup import prefs as prefs_mod
from app.lookup.chooser import Chooser, IndexOutdated
from app.lookup.prefs import FIELDS, SCOPES, SLOTS, TARGETS
from app.ui import defaults as d
from app.ui.domain_pages import domain_override_cards, domain_rule_tables, page_url
from app.ui.routes import (PIXEL_SLOTS, SCOPE_LABELS, SLOT_LABELS, _login_redirect, _no_index, _NoIndex, _open,
                           _settings, render)
from app.ui.session import current_admin

router = APIRouter(prefix="/admin", include_in_schema=False)



def _tab(value: str) -> str:
    return value if value in d.TAB_SCOPES else "none"


@router.get("/defaults")
def defaults_page(request: Request, tab: str = "none", sample: str = d.SAMPLE_KEY) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    tab = _tab(tab)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        prefs = prefs_mod.load(conn)
        chooser = Chooser(conn, prefs)
        sample = sample.strip().lower() or d.SAMPLE_KEY
        known = chooser.is_key(sample)
        gen = int(tab) if tab.isdigit() else None
        try:
            # Global rules only: the sample's own pins and rules are left out.
            preview = Chooser(conn, prefs_mod.Preferences(rules=prefs.rules)).choose(sample, gen) if known else {}
        except IndexOutdated:
            preview = {}
        rows: dict[str, list[dict]] = {}
        for field, (slot, _shiny, _female) in FIELDS.items():
            label, cands = d.effective(prefs, field, tab)
            choice = preview.get(field)
            rows.setdefault(slot, []).append({
                "field": field, "variant": _variant(field), "label": label,
                "first": d.describe(cands[0]) if cands else None, "count": len(cands),
                "picked": d.has_pick(prefs, field, tab), "reset": d.reset_body(field, tab),
                "url": settings.file_url(choice.asset.file) if choice else None,
                "why": choice.why if choice else None,
            })
    finally:
        conn.close()
    name = "_defaults.html" if request.headers.get("HX-Request") else "defaults.html"
    return render(request, name, tab=tab, tabs=d.TABS, sample=sample, sample_known=known, rows=rows,
                  slots=SLOTS, slot_labels=SLOT_LABELS, pixel_slots=PIXEL_SLOTS, scope_label=SCOPE_LABELS[tab])


@router.get("/defaults/options")
def defaults_options(request: Request, field: str, tab: str = "none") -> Response:
    if not current_admin(request):
        return Response(status_code=401)
    if field not in FIELDS:
        return Response(status_code=404)
    tab = _tab(tab)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return Response(status_code=503)
    try:
        prefs = prefs_mod.load(conn)
        opts = d.options(conn, field, tab)
        total = conn.execute("SELECT COUNT(*) FROM pokemon_key").fetchone()[0]
        current = d.effective(prefs, field, tab)[1]
        first = current[0] if current else None
        slot = FIELDS[field][0]
        groups: dict[str, list[dict]] = {}
        samples = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT a.id, a.path, s.revision FROM asset a JOIN source s ON s.id = a.source_id"
            f" WHERE a.id IN ({','.join('?' * len(opts))})", [o.sample_id for o in opts])} if opts else {}
        for o in opts:
            sample = samples[o.sample_id]
            groups.setdefault(o.source, []).append({
                "option": o, "url": settings.file_url(f"{o.source}/{sample[1]}/{sample[0]}"),
                "body": d.pick_body(o, field, prefs, tab), "current": o.accepted_by(first, slot),
            })
    finally:
        conn.close()
    return render(request, "_options.html", field=field, tab=tab, groups=groups, total=total,
                  pixel=slot in PIXEL_SLOTS)


def _variant(field: str) -> str:
    _, shiny, female = FIELDS[field]
    return " ".join(w for w, on in (("female", female), ("shiny", shiny)) if on) or "regular"


# ── advanced editor ──────────────────────────────────────────────────────────


@router.get("/rules")
def rules_page(request: Request) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    try:
        conn = _open(_settings(request))
    except _NoIndex:
        return _no_index(request)
    try:
        prefs = prefs_mod.load(conn)
    finally:
        conn.close()
    order = {s: i for i, s in enumerate(SCOPES)}
    tables = []
    for target in TARGETS:
        for scope, cands in sorted(prefs.rules.get(target, {}).items(), key=lambda kv: order[kv[0]]):
            tables.append({"target": target, "scope": scope, "cands": [d.describe(c) for c in cands],
                           "changed": cands != d.seed().rules.get(target, {}).get(scope)})
    per_pokemon = sorted(prefs.pokemon_rules)
    return render(request, "rules.html", tables=tables, targets=TARGETS, scopes=SCOPES,
                  scope_labels=SCOPE_LABELS, per_pokemon=per_pokemon, domains=domain_rule_tables(prefs))


@router.get("/rules/_new")
def new_rule(target: str = "", scope: str = "") -> Response:
    """The Rules page's "Open" form: go to that target and scope's editor."""
    if target in TARGETS and scope in SCOPES:
        return RedirectResponse(f"/admin/rules/{target}/{scope}", status_code=303)
    return RedirectResponse("/admin/rules", status_code=303)


@router.get("/rules/{target}/{scope}")
def rule_editor(request: Request, target: str, scope: str) -> Response:
    return _rule_editor(request, target, scope)


@router.get("/pokemon/{key}/rules/_new")
def new_pokemon_rule(key: str, target: str = "", scope: str = "") -> Response:
    """The Pokémon page's "Add a rule" form: go to that target and scope's editor."""
    if target in TARGETS and scope in SCOPES:
        return RedirectResponse(f"/admin/pokemon/{quote(key)}/rules/{target}/{scope}", status_code=303)
    return RedirectResponse(f"/admin/pokemon/{quote(key)}#rules", status_code=303)


@router.get("/pokemon/{key}/rules/{target}/{scope}")
def pokemon_rule_editor(request: Request, key: str, target: str, scope: str) -> Response:
    """One Pokémon's own list for a target and scope (#391); it replaces the
    global list for that Pokémon."""
    return _rule_editor(request, target, scope, key)


def _rule_editor(request: Request, target: str, scope: str, key: str | None = None) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    if target not in TARGETS or scope not in SCOPES:
        return render(request, "message.html", status=404, title="Not found",
                      message=f"{target}.{scope} is not a rule target and scope.")
    try:
        conn = _open(_settings(request))
    except _NoIndex:
        return _no_index(request)
    try:
        if key is not None:
            if conn.execute("SELECT 1 FROM pokemon_key WHERE key = ?", (key,)).fetchone() is None:
                return render(request, "message.html", status=404, title="Not found",
                              message=f"{key!r} is not a PokéAPI Pokémon or form name.")
            base = canonical_key(conn, key)
            if base != key:  # an alias edits its Pokémon's rules (#390)
                return RedirectResponse(f"/admin/pokemon/{quote(base)}/rules/{target}/{scope}", status_code=303)
        prefs = prefs_mod.load(conn)
        sources = [r[0] for r in conn.execute("SELECT id FROM source ORDER BY id")]
        games = d.cached(conn, "games", compute=lambda: [r[0] for r in conn.execute(
            "SELECT DISTINCT game FROM asset WHERE game IS NOT NULL AND game != '' ORDER BY game")])
        styles = d.cached(conn, "styles", compute=lambda: [r[0] for r in conn.execute(
            "SELECT DISTINCT style FROM asset WHERE style != '' ORDER BY style")])
    finally:
        conn.close()
    own = prefs.rules if key is None else prefs.pokemon_rules.get(key, {})
    seed = d.seed()
    seed_own = seed.rules if key is None else seed.pokemon_rules.get(key, {})
    cands = own.get(target, {}).get(scope)
    seeded = seed_own.get(target, {}).get(scope)
    return render(
        request, "rule_editor.html", key=key, target=target, scope=scope, scope_label=SCOPE_LABELS[scope],
        exists=cands is not None, cands=[c.to_yaml() for c in cands or []],
        seeded=None if seeded is None else [c.to_yaml() for c in seeded],
        sources=sources, games=games, styles=styles, fields=list(FIELDS),
        kinds=("artwork", "dream_world", "home", "battle_front", "icon"))


# ── every preference as YAML (#391) ──────────────────────────────────────────


@router.get("/preferences")
def preferences_hub() -> Response:
    return RedirectResponse("/admin/defaults", status_code=303)


@router.get("/preferences/overrides")
def overrides_page(request: Request) -> Response:
    """Every Pokémon with its own pins or rules, each shown as the images it
    gives the app (#391)."""
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        prefs = prefs_mod.load(conn)
        chooser = Chooser(conn, prefs)
        labels = alias_labels(conn)
        species = dict(conn.execute("SELECT key, species_id FROM pokemon_key").fetchall())
        order = list(FIELDS)
        cards = []
        for key in sorted(set(prefs.pins) | set(prefs.pokemon_rules), key=lambda k: (species.get(k, 1 << 30), k)):
            known = key in species
            pins = []
            for p in sorted(prefs.pins.get(key, []), key=lambda p: (order.index(p.field), p.gen)):
                asset = chooser.file(p.source, p.path)
                pins.append({"pin": p, "url": settings.file_url(asset.file) if asset else None,
                             "pixel": FIELDS[p.field][0] in PIXEL_SLOTS})
            rules = []
            own = prefs.pokemon_rules.get(key, {})
            for target in TARGETS:
                for scope in SCOPES:
                    if scope not in own.get(target, {}):
                        continue
                    gen = int(scope) if scope.isdigit() else None
                    fields = [f for f, (slot, _s, _f) in FIELDS.items() if target in (f, slot)]
                    choices = chooser.choose(key, gen, fields=fields) if known else {}
                    results = []
                    for f in fields:
                        c = choices.get(f)
                        results.append({"field": f, "url": settings.file_url(c.asset.file) if c else None,
                                        "pixel": FIELDS[f][0] in PIXEL_SLOTS})
                    rules.append({"target": target, "scope": scope, "scope_label": SCOPE_LABELS[scope],
                                  "cands": [d.describe(c) for c in own[target][scope]], "results": results})
            cards.append({"key": key, "label": labels.get(key, key), "known": known, "pins": pins, "rules": rules})
        domains = domain_override_cards(conn, settings, prefs)
    finally:
        conn.close()
    name = "_overrides.html" if request.headers.get("HX-Request") else "overrides.html"
    return render(request, name, cards=cards, domains=domains)


@router.get("/preferences/custom")
def custom_page(request: Request) -> Response:
    """Custom art (#392): every hand-picked file with its credit and where
    it's used; upload, edit a credit, delete. Changes go through
    /v1/admin/custom. Pokémon, then item and misc art (#419)."""
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        files = custom_files(conn, settings, ("pokemon", "item", "misc"))
        labels = alias_labels(conn)
        misc_names = dict(conn.execute("SELECT key, name FROM misc_key").fetchall())
    finally:
        conn.close()
    for f in files:
        domain = f["domain"]
        if domain == "pokemon":
            f["label"] = labels.get(f["key"], f["key"])
            f["page"] = f"/admin/pokemon/{quote(f['key'])}"
            f["pixel"] = f["kind"] in ("battle_front", "icon")
        else:
            f["label"] = misc_names.get(f["key"], f["key"]) if domain == "misc" else f["key"]
            f["page"] = page_url(domain, f["key"])
            f["pixel"] = domain == "item"
        for u in f["used_by"]:
            u["page"] = page_url(domain, u["key"]) if domain != "pokemon" else f"/admin/pokemon/{quote(u['key'])}"
    name = "_custom.html" if request.headers.get("HX-Request") else "custom.html"
    return render(request, name, files=files, folder=str(custom_import.folder(settings)),
                  kinds=custom_import.KINDS)


@router.get("/preferences/yaml")
def preferences_page(request: Request) -> Response:
    """Saving is the page's script calling PUT /v1/admin/preferences/export;
    "Restore" calls POST /v1/admin/preferences/reset."""
    if not current_admin(request):
        return _login_redirect(request)
    try:
        conn = _open(_settings(request))
    except _NoIndex:
        return _no_index(request)
    try:
        prefs = prefs_mod.load(conn)
    finally:
        conn.close()
    return render(request, "preferences.html", text=prefs_mod.to_yaml(prefs), is_seed=prefs == d.seed())
