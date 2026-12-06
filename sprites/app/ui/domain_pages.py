"""Admin UI for item and misc sprites (#411, #419): the same pages as for
Pokémon, with one field (``sprite``). Like every UI page they only read;
pins, rules and uploads are the page's script calling the admin API
(/v1/admin/items/…, /v1/admin/misc/…, /v1/admin/preferences/item-rules/…,
/v1/admin/preferences/misc-rules/…, /v1/admin/custom).

    GET /admin/items?q=&category=&pocket=&missing=
                                         every item with its chosen icon
    GET /admin/items/{key}               every file for an item; click one to pin it. A TM/HM/TR's
                                         page lists each game's machine (#523), whose own page
                                         (/admin/items/tm02@scarlet-violet) works like any item's
    GET /admin/items/{key}/rules/sprite/any
                                         the item's own rule
    GET /admin/misc?category=&missing=   one tab per misc category, a grid of images
    GET /admin/misc/{category}/{name}    every file for a misc entry, and its misc.json data
    GET /admin/misc/{category}/{name}/rules/sprite/any
                                         the entry's own rule
    GET /admin/rules/items/sprite/any    the global item rule
    GET /admin/rules/misc/{category}/any a misc category's rule
    GET /admin/defaults/items?sample=    Preferences → Defaults → Items
    GET /admin/defaults/misc             Preferences → Defaults → Misc: one row per category
    GET /admin/defaults/domain-options?domain=&target=
                                         every source/style that could fill it (htmx)
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from app.config import Settings
from app.importers import custom_import
from app.index.items import MACHINE_SEP, load_machines, machine_key, split_machine_key
from app.lookup import prefs as prefs_mod
from app.lookup.chooser import Asset, Choice
from app.lookup.item_chooser import DomainChooser, ItemChooser, MiscChooser
from app.lookup.prefs import DOMAIN_TARGETS, ITEM, MISC, SPRITE, Candidate, DomainPrefs, Preferences
from app.ui import defaults as d
from app.ui.routes import Group, Thumb, _login_redirect, _no_index, _NoIndex, _open, _settings, render
from app.ui.session import current_admin

router = APIRouter(prefix="/admin", include_in_schema=False)

SAMPLE_ITEM = "leftovers"
NO_POCKET = "none"  # the pocket filter's value for Showdown-only items (no PokéAPI pocket)
CATEGORY_LABELS = {"ribbon": "Ribbons", "mark": "Marks", "origin-mark": "Origin marks",
                   "special-attribute": "Special attributes", "type": "Type icons", "type-logo": "Type logos",
                   "body-style": "Body styles", "seal": "Move categories"}


def item_label(key: str) -> str:
    """``choice-scarf`` → ``Choice Scarf``: the index has no item display
    names (the backend's catalog does). A machine is its label (``TM02``),
    one game's is ``TM02 · Scarlet Violet``."""
    split = split_machine_key(key)
    if split:
        return f"{item_label(split[0])} · {_words(split[1])}"
    if key[:2] in ("tm", "hm", "tr") and key[2:].isdigit():
        return key.upper()
    return _words(key)


def _words(slug: str) -> str:
    return " ".join(w.capitalize() for w in slug.split("-"))


@dataclass
class GameMachine:
    """One game's machine on its item's page (#523)."""

    key: str
    game: str
    move: str
    type: str
    url: str | None
    why: str | None


@lru_cache(maxsize=2)
def _machines_file(path: str, mtime: float) -> dict:
    return load_machines(Path(path))


def _machines_of(settings: Settings, item: str) -> dict | None:
    """The item's entry in shared/machines.json (read once per change), or None."""
    path = settings.shared_dir / "machines.json"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    return _machines_file(str(settings.shared_dir), mtime).get("items", {}).get(item)


def _game_machines(chooser: DomainChooser, settings: Settings, item: str) -> list[GameMachine]:
    """Each game's machine of ``item``, newest first, with its chosen disc."""
    entry = _machines_of(settings, item)
    if entry is None:
        return []
    out = []
    for m in reversed(entry["machines"]):
        key = machine_key(item, m["version_group"])
        if not chooser.is_key(key):
            continue
        choice = chooser.choose(key)
        out.append(GameMachine(key, _words(m["version_group"]), _words(m["move"]), m["type"],
                               settings.file_url(choice.asset.file) if choice else None,
                               choice.why if choice else None))
    return out


def category_label(category: str) -> str:
    return CATEGORY_LABELS.get(category, category.replace("-", " ").capitalize())


def page_url(domain: str, key: str) -> str:
    """The admin page for an item (``/admin/items/<key>``) or misc entry
    (``/admin/misc/<category>/<name>``)."""
    if domain == ITEM:
        return f"/admin/items/{quote(key)}"
    category, _, name = key.partition("/")
    return f"/admin/misc/{quote(category)}/{quote(name)}"


def api_base(domain: str, key: str) -> str:
    """The admin API path of a key's pins and rules."""
    if domain == ITEM:
        return f"/v1/admin/items/{quote(key)}"
    category, _, name = key.partition("/")
    return f"/v1/admin/misc/{quote(category)}/{quote(name)}"


def global_rule_api(domain: str, target: str) -> str:
    kind = "item-rules" if domain == ITEM else "misc-rules"
    return f"/v1/admin/preferences/{kind}/{quote(target)}/any"


def global_rule_page(domain: str, target: str) -> str:
    return "/admin/rules/items/sprite/any" if domain == ITEM else f"/admin/rules/misc/{quote(target)}/any"


def _chooser(conn: sqlite3.Connection, domain: str, prefs: Preferences | None = None) -> DomainChooser:
    cls = ItemChooser if domain == ITEM else MiscChooser
    return cls(conn, prefs if prefs is not None else prefs_mod.load(conn))


def _thumb_label(a: Asset) -> str:
    return " · ".join(p for p in (a.style or "plain", "bonus" if a.bonus else "") if p)


def _labels(conn: sqlite3.Connection, domain: str) -> dict[str, str]:
    if domain == ITEM:
        return {}
    return dict(conn.execute("SELECT key, name FROM misc_key").fetchall())


def label_of(conn: sqlite3.Connection, domain: str, key: str) -> str:
    if domain == ITEM:
        return item_label(key)
    row = conn.execute("SELECT name FROM misc_key WHERE key = ?", (key,)).fetchone()
    return row[0] if row else key


# ── lists ────────────────────────────────────────────────────────────────────


@dataclass
class Entry:
    key: str
    label: str
    url: str | None  # the chosen file
    why: str | None
    tag: str = ""


@router.get("/items")
def items_page(request: Request, q: str = "", category: str = "", pocket: str = "",
               missing: bool = False) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        chooser = _chooser(conn, ITEM)
        # Each game's machine (tm02@scarlet-violet) is listed on its item's page.
        rows = conn.execute("SELECT key, category, pocket FROM item_key WHERE alias_of IS NULL"
                            f" AND instr(key, '{MACHINE_SEP}') = 0"
                            " ORDER BY key").fetchall()
        categories = sorted({r["category"] for r in rows if r["category"]})
        pockets = sorted({r["pocket"] for r in rows if r["pocket"]})
        aliases: dict[str, list[str]] = {}
        for alias, target in conn.execute("SELECT key, alias_of FROM item_key WHERE alias_of IS NOT NULL"):
            aliases.setdefault(target, []).append(alias)
        needle = q.strip().lower().replace(" ", "-")
        assets = chooser.all_assets()
        entries = []
        total_missing = 0
        for r in rows:
            choice = chooser.choose(r["key"], assets.get(r["key"], []))
            total_missing += choice is None
            if category and r["category"] != category:
                continue
            if pocket and (r["pocket"] or NO_POCKET) != pocket:
                continue
            if needle and needle not in r["key"] and not any(needle in a for a in aliases.get(r["key"], [])):
                continue
            if missing and choice is not None:
                continue
            entries.append(Entry(r["key"], item_label(r["key"]), settings.file_url(choice.asset.file)
                                 if choice else None, choice.why if choice else None,
                                 tag=r["category"] or "Showdown only"))
    finally:
        conn.close()
    f = {"q": q.strip(), "category": category, "pocket": pocket, "missing": missing}
    name = "_item_results.html" if request.headers.get("HX-Request") else "items.html"
    return render(request, name, f=f, entries=entries, categories=categories, pockets=pockets,
                  no_pocket=NO_POCKET, total=len(rows), total_missing=total_missing,
                  is_default=not any(f.values()))


@router.get("/misc")
def misc_page(request: Request, category: str = "", missing: bool = False) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        chooser = _chooser(conn, MISC)
        counts = chooser.categories()
        category = category if category in counts else next(iter(counts), "")
        entries = []
        if category:
            assets = chooser.all_assets(prefix=f"{category}/")
            for row in chooser.entries(category):
                choice = chooser.choose(row["key"], assets.get(row["key"], []))
                if missing and choice is not None:
                    continue
                entries.append(Entry(row["key"], row["name"], settings.file_url(choice.asset.file)
                                     if choice else None, choice.why if choice else None))
    finally:
        conn.close()
    tabs = [(c, category_label(c), n) for c, n in counts.items()]
    return render(request, "misc_index.html", category=category, tabs=tabs, entries=entries, missing=missing,
                  label=category_label(category) if category else "")


# ── one item or misc entry ───────────────────────────────────────────────────


def _groups(chooser: DomainChooser, settings: Settings, key: str, choice: Choice | None) -> list[Group]:
    credits = custom_import.credits_for(settings)
    groups: dict[str, Group] = {}
    for a in chooser.assets(key):
        chosen = choice is not None and choice.asset.id == a.id
        groups.setdefault(a.source, Group(a.source)).thumbs.append(Thumb(
            asset=a, url=settings.file_url(a.file), label=_thumb_label(a), chosen=chosen,
            pinned=chosen and choice.why == "pin",
            credit=credits.get(a.path, {}).get("artist", "") if a.source == "custom" else ""))
    for g in groups.values():
        g.thumbs.sort(key=lambda t: (not t.chosen, t.asset.style, t.asset.path))
    return sorted(groups.values(), key=lambda g: (not g.has_chosen, g.source))


def _entry_page(request: Request, domain: str, key: str) -> Response:
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        chooser = _chooser(conn, domain)
        if not chooser.is_key(key):
            what = "an item name" if domain == ITEM else "a misc entry"
            return render(request, "message.html", status=404, title="Not found", message=f"{key!r} is not {what}.")
        base = chooser.canonical(key)
        if base != key:  # an old name is its item's page
            return RedirectResponse(page_url(domain, base), status_code=303)
        choice = chooser.choose(key)
        groups = _groups(chooser, settings, key, choice)
        pin = chooser.prefs.pin(key)
        own = chooser.prefs.own_rules.get(key, {}).get(SPRITE, {}).get("any")
        target = chooser.target(key)
        info: list[tuple[str, str]] = []
        data: dict = {}
        games: list[GameMachine] = []
        parent: str | None = None
        if domain == ITEM:
            row = conn.execute("SELECT item_id, category, pocket FROM item_key WHERE key = ?", (key,)).fetchone()
            aliases = [r[0] for r in conn.execute("SELECT key FROM item_key WHERE alias_of = ? ORDER BY key", (key,))]
            info = [("Name", key), ("PokéAPI item", str(row["item_id"]) if row["item_id"] else "none (Showdown only)"),
                    ("Category", row["category"] or "—"), ("Pocket", row["pocket"] or "—")]
            if aliases:
                info.append(("Old names", ", ".join(aliases)))
            label = item_label(key)
            split = split_machine_key(key)
            if split:  # one game's machine (#523)
                parent, vg = split
                m = next((m for m in (_machines_of(settings, parent) or {}).get("machines", [])
                          if m["version_group"] == vg), None)
                info[0:0] = [("Machine", item_label(parent)), ("Game", _words(vg))]
                if m:
                    info[2:2] = [("Move", _words(m["move"])), ("Type", m["type"])]
            else:
                games = _game_machines(chooser, settings, key)
                if games:
                    entry = _machines_of(settings, key)
                    info.append(("Default game", f"{_words(entry['default'])} (the newest: its disc is this "
                                                 "item's own unless pinned)"))
        else:
            row = conn.execute("SELECT name, category, data FROM misc_key WHERE key = ?", (key,)).fetchone()
            data = json.loads(row["data"])
            label = row["name"]
            names = data.get("name") if isinstance(data.get("name"), dict) else {}
            desc = data.get("description")
            info = [("Key", key), ("Category", category_label(row["category"]))]
            info += [(f"Name ({lang})", v) for lang, v in names.items() if v and lang != "eng"]
            if isinstance(desc, dict) and desc.get("eng"):
                info.append(("Description", desc["eng"]))
            if data.get("origin_gen"):
                info.append(("Since", f"gen {data['origin_gen']}"))
            data = {k: v for k, v in data.items() if k not in ("name", "description", "origin_gen", "files")}
    finally:
        conn.close()
    name = "_entry_panel.html" if request.headers.get("HX-Request") else "entry.html"
    return render(
        request, name, domain=domain, key=key, label=label, choice=choice,
        url=settings.file_url(choice.asset.file) if choice else None, pin=pin, groups=groups,
        own=[d.describe(c) for c in own] if own is not None else None, info=info,
        extra=json.dumps(data, ensure_ascii=False, indent=1) if data else "",
        page=page_url(domain, key), api=api_base(domain, key), pixel=domain == ITEM,
        target=target, global_rule=global_rule_page(domain, target), games=games,
        list_url=(page_url(ITEM, parent) if parent else "/admin/items") if domain == ITEM
        else f"/admin/misc?category={quote(target)}",
        list_label=(item_label(parent) if parent else "Items") if domain == ITEM else category_label(target))


@router.get("/items/{key}")
def item_page(request: Request, key: str) -> Response:
    return _entry_page(request, ITEM, key.strip().lower())


@router.get("/misc/{category}/{name}")
def misc_entry_page(request: Request, category: str, name: str) -> Response:
    return _entry_page(request, MISC, f"{category}/{name}".strip().lower())


# ── rule editors ─────────────────────────────────────────────────────────────


def _rule_editor(request: Request, domain: str, target: str, key: str | None = None) -> Response:
    """The advanced rule editor for an item or misc list: the global one
    (``target`` = ``sprite`` or a category) or a key's own (target
    ``sprite``)."""
    if not current_admin(request):
        return _login_redirect(request)
    if key is None and target not in DOMAIN_TARGETS[domain]:
        return render(request, "message.html", status=404, title="Not found",
                      message=f"{target!r} is not a {'item' if domain == ITEM else 'misc'} rule target.")
    try:
        conn = _open(_settings(request))
    except _NoIndex:
        return _no_index(request)
    try:
        chooser = _chooser(conn, domain)
        if key is not None:
            if not chooser.is_key(key):
                return render(request, "message.html", status=404, title="Not found",
                              message=f"{key!r} is not {'an item name' if domain == ITEM else 'a misc entry'}.")
            base = chooser.canonical(key)
            if base != key:
                return RedirectResponse(page_url(domain, base) + "/rules/sprite/any", status_code=303)
            label = label_of(conn, domain, key)
            global_target = chooser.target(key)
        sources = [r[0] for r in conn.execute("SELECT id FROM source ORDER BY id")]
        kind = "item" if domain == ITEM else "misc"
        styles = d.cached(conn, f"styles-{kind}", compute=lambda: [r[0] for r in conn.execute(
            "SELECT DISTINCT style FROM asset WHERE kind = ? AND style != '' ORDER BY style", (kind,))])
    finally:
        conn.close()
    section = chooser.prefs
    seed = d.seed().domain(domain) or DomainPrefs()
    if key is None:
        cands = section.rules.get(target, {}).get("any")
        seeded = seed.rules.get(target, {}).get("any")
        what = "Item icons" if domain == ITEM else category_label(target)
        crumbs = [("/admin/rules", "Advanced rules"), (None, f"{'items' if domain == ITEM else 'misc'}: {target}")]
        heading = f"{what}: the default rule"
        intro = ("Every item uses this list unless it has a pin or its own rule."
                 if domain == ITEM else f"Every {category_label(target).lower()} entry uses this list unless it "
                                        "has a pin or its own rule.")
        api, back = global_rule_api(domain, target), "/admin/rules"
    else:
        cands = section.own_rules.get(key, {}).get(SPRITE, {}).get("any")
        seeded = seed.own_rules.get(key, {}).get(SPRITE, {}).get("any")
        page = page_url(domain, key)
        listing = ("/admin/items", "Items") if domain == ITEM else (
            f"/admin/misc?category={quote(global_target)}", category_label(global_target))
        crumbs = [listing, (page, label), (page + "#rules", "Own rule"), (None, "sprite")]
        heading = f"{label}: its own rule"
        intro = f"{label}’s own list replaces the default rule for it only. A pin still beats it."
        api, back = api_base(domain, key) + "/rules/sprite/any", page + "#rules"
    return render(
        request, "rule_editor.html", domain=domain, key=key, target=SPRITE if key else target, scope="any",
        scope_label="every gen", exists=cands is not None, cands=[c.to_yaml() for c in cands or []],
        seeded=None if seeded is None else [c.to_yaml() for c in seeded], sources=sources, games=[],
        styles=styles, fields=[], kinds=(), crumbs=crumbs, heading=heading, intro=intro, api=api, back=back,
        global_rule=global_rule_page(domain, global_target) if key else None)


@router.get("/rules/items/sprite/any")
def item_rule_editor(request: Request) -> Response:
    return _rule_editor(request, ITEM, SPRITE)


@router.get("/rules/misc/{category}/any")
def misc_rule_editor(request: Request, category: str) -> Response:
    return _rule_editor(request, MISC, category)


@router.get("/items/{key}/rules/sprite/any")
def item_own_rule_editor(request: Request, key: str) -> Response:
    return _rule_editor(request, ITEM, SPRITE, key.strip().lower())


@router.get("/misc/{category}/{name}/rules/sprite/any")
def misc_own_rule_editor(request: Request, category: str, name: str) -> Response:
    return _rule_editor(request, MISC, SPRITE, f"{category}/{name}".strip().lower())


# ── Preferences → Defaults → Items, Misc ─────────────────────────────────────


@dataclass(frozen=True)
class DomainOption:
    """One way to fill an item or misc sprite: a source's files of one style."""
    source: str
    kind: str
    gen: int | None
    game: str | None
    style: str
    covers: int
    sample_id: int

    @property
    def label(self) -> str:
        return self.style or "plain"

    def candidate(self, kind: str) -> Candidate:
        return Candidate(source=self.source, kind=None if self.kind == kind else self.kind,
                         gen=self.gen, game=self.game, style=self.style)

    def accepted_by(self, c: Candidate | None, kind: str) -> bool:
        if c is None or c.source != self.source or (c.kind or kind) != self.kind:
            return False
        if c.gen is not None and c.gen != self.gen:
            return False
        return all(want is None or (have or "") == want
                   for want, have in ((c.game, self.game), (c.style, self.style)))


def _domain_kind(domain: str) -> str:
    return "item" if domain == ITEM else "misc"


def domain_options(conn: sqlite3.Connection, domain: str, target: str, sample: str) -> list[DomainOption]:
    """Every (source, kind, gen, game, style) with files for the domain (a
    misc category's entries), most keys covered first within each source."""
    def compute():
        sql = ("SELECT a.source_id, a.kind, a.gen, a.game, a.style, COUNT(DISTINCT ak.pokemon_key),"
               " COALESCE(MIN(CASE WHEN ak.pokemon_key = ? THEN a.id END), MIN(a.id))"
               " FROM asset a JOIN asset_key ak ON ak.asset_id = a.id WHERE ak.domain = ? AND a.bonus = 0")
        args: list = [sample, domain]
        if domain == MISC:
            sql += " AND substr(ak.pokemon_key, 1, ?) = ?"
            args += [len(target) + 1, f"{target}/"]
        rows = conn.execute(sql + " GROUP BY 1, 2, 3, 4, 5", args).fetchall()
        out = [DomainOption(*r) for r in rows]
        out.sort(key=lambda o: (o.source, -o.covers, o.style))
        return out
    return d.cached(conn, "domain-options", domain, target, sample, compute=compute)


def _seeded_rule(domain: str, target: str) -> list[Candidate] | None:
    seed = d.seed().domain(domain) or DomainPrefs()
    return seed.rules.get(target, {}).get("any")


def _sample(conn: sqlite3.Connection, domain: str, target: str, asked: str = "") -> str:
    """The entry the Defaults row previews: the asked item, else the
    category's first entry with a file."""
    if domain == ITEM:
        return asked or SAMPLE_ITEM
    row = conn.execute(
        "SELECT m.key FROM misc_key m WHERE m.category = ? AND EXISTS"
        " (SELECT 1 FROM asset_key ak WHERE ak.pokemon_key = m.key AND ak.domain = 'misc')"
        " ORDER BY m.key LIMIT 1", (target,)).fetchone()
    return row[0] if row else ""


def _total(conn: sqlite3.Connection, domain: str, target: str) -> int:
    if domain == ITEM:
        return conn.execute("SELECT COUNT(*) FROM item_key WHERE alias_of IS NULL").fetchone()[0]
    return conn.execute("SELECT COUNT(*) FROM misc_key WHERE category = ?", (target,)).fetchone()[0]


@router.get("/defaults/items")
def item_defaults(request: Request, sample: str = "") -> Response:
    return _domain_defaults(request, ITEM, sample)


@router.get("/defaults/misc")
def misc_defaults(request: Request) -> Response:
    return _domain_defaults(request, MISC, "")


def _domain_defaults(request: Request, dom: str, sample: str) -> Response:
    """One row per rule target: items have one (``sprite``), misc one per
    category. A pick goes first; the rest of the list stays as fallbacks."""
    if not current_admin(request):
        return _login_redirect(request)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return _no_index(request)
    try:
        prefs = prefs_mod.load(conn)
        section = prefs.domain(dom) or DomainPrefs()
        # Global rules only: the sample's own pins and rules are left out.
        globals_only = _chooser(conn, dom, Preferences(**{"items" if dom == ITEM else "misc":
                                                          DomainPrefs(rules=section.rules)}))
        sample = sample.strip().lower()
        known = dom == MISC or globals_only.is_key(sample or SAMPLE_ITEM)
        targets = [SPRITE] if dom == ITEM else list(_chooser(conn, MISC, prefs).categories())
        rows = []
        for target in targets:
            key = _sample(conn, dom, target, sample)
            choice = globals_only.choose(globals_only.canonical(key)) if key and globals_only.is_key(key) else None
            cands = section.rules.get(target, {}).get("any", [])
            seeded = _seeded_rule(dom, target)
            rows.append({
                "target": target, "label": "Item icon" if dom == ITEM else category_label(target),
                "first": d.describe(cands[0]) if cands else None, "count": len(cands),
                "picked": cands != (seeded or []), "reset": None if seeded is None else [c.to_yaml() for c in seeded],
                "sample": key, "sample_label": label_of(conn, dom, key) if key else "",
                "url": settings.file_url(choice.asset.file) if choice else None, "why": choice.why if choice else None,
                "api": global_rule_api(dom, target), "editor": global_rule_page(dom, target),
                "rule": {"domain": dom, "key": None, "target": target, "scope": "any"},
            })
    finally:
        conn.close()
    name = "_domain_defaults.html" if request.headers.get("HX-Request") else "domain_defaults.html"
    return render(request, name, domain=dom, tab="items" if dom == ITEM else "misc", rows=rows, sample=sample or SAMPLE_ITEM,
                  sample_known=known, tabs=d.TABS, pixel=dom == ITEM)


@router.get("/defaults/domain-options")
def domain_defaults_options(request: Request, domain: str, target: str) -> Response:
    if not current_admin(request):
        return Response(status_code=401)
    if domain not in (ITEM, MISC) or target not in DOMAIN_TARGETS[domain]:
        return Response(status_code=404)
    settings = _settings(request)
    try:
        conn = _open(settings)
    except _NoIndex:
        return Response(status_code=503)
    try:
        prefs = prefs_mod.load(conn)
        section = prefs.domain(domain) or DomainPrefs()
        current = section.rules.get(target, {}).get("any", [])
        first = current[0] if current else None
        kind = _domain_kind(domain)
        sample = _sample(conn, domain, target)
        opts = domain_options(conn, domain, target, sample)
        total = _total(conn, domain, target)
        samples = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT a.id, a.path, s.revision FROM asset a JOIN source s ON s.id = a.source_id"
            f" WHERE a.id IN ({','.join('?' * len(opts))})", [o.sample_id for o in opts])} if opts else {}
        groups: dict[str, list[dict]] = {}
        for o in opts:
            path, revision = samples[o.sample_id]
            pick = o.candidate(kind)
            body = [pick.to_yaml()] + [c.to_yaml() for c in current if c != pick]
            groups.setdefault(o.source, []).append({
                "option": o, "url": settings.file_url(f"{o.source}/{revision}/{path}"), "body": body,
                "current": o.accepted_by(first, kind)})
    finally:
        conn.close()
    return render(request, "_domain_options.html", domain=domain, target=target, groups=groups, total=total,
                  pixel=domain == ITEM, api=global_rule_api(domain, target),
                  rule={"domain": domain, "key": None, "target": target, "scope": "any"},
                  what="items" if domain == ITEM else f"{category_label(target).lower()} entries")


# ── for the shared pages (Pins, Overrides, Advanced rules) ───────────────────


def domain_pin_groups(conn: sqlite3.Connection, settings: Settings, prefs: Preferences) -> list[dict]:
    """Item and misc pins, one section per domain, for the Pins page."""
    out = []
    for domain in (ITEM, MISC):
        section = prefs.domain(domain)
        if section is None or not section.pins:
            continue
        chooser = _chooser(conn, domain, prefs)
        labels = _labels(conn, domain)
        rows = []
        for key in sorted(section.pins):
            for p in section.pins[key]:
                asset = chooser.file(p.source, p.path)
                rows.append({"key": key, "label": labels.get(key) or item_label(key), "pin": p,
                             "url": settings.file_url(asset.file) if asset else None, "page": page_url(domain, key),
                             "api": api_base(domain, key) + "/pins/sprite"})
        out.append({"domain": domain, "title": "Items" if domain == ITEM else "Misc", "rows": rows,
                    "pixel": domain == ITEM})
    return out


def domain_override_cards(conn: sqlite3.Connection, settings: Settings, prefs: Preferences) -> list[dict]:
    """Items and misc entries with their own pins or rules, for the
    Overrides page: what each one shows."""
    out = []
    for domain in (ITEM, MISC):
        section = prefs.domain(domain)
        if section is None:
            continue
        chooser = _chooser(conn, domain, prefs)
        labels = _labels(conn, domain)
        cards = []
        for key in sorted(set(section.pins) | set(section.own_rules)):
            known = chooser.is_key(key)
            pin = section.pin(key)
            asset = chooser.file(pin.source, pin.path) if pin else None
            own = section.own_rules.get(key, {}).get(SPRITE, {}).get("any")
            choice = chooser.choose(key) if known else None
            cards.append({
                "key": key, "label": labels.get(key) or item_label(key), "known": known, "page": page_url(domain, key),
                "pin": pin, "pin_url": settings.file_url(asset.file) if asset else None,
                "pin_api": api_base(domain, key) + "/pins/sprite",
                "own": [d.describe(c) for c in own] if own is not None else None,
                "editor": page_url(domain, key) + "/rules/sprite/any",
                "url": settings.file_url(choice.asset.file) if choice else None})
        if cards:
            out.append({"domain": domain, "title": "Items" if domain == ITEM else "Misc", "cards": cards,
                        "pixel": domain == ITEM})
    return out


def domain_rule_tables(prefs: Preferences) -> list[dict]:
    """The items and misc sections' global rules, for Advanced rules."""
    out = []
    for domain in (ITEM, MISC):
        section = prefs.domain(domain) or DomainPrefs()
        tables = []
        for target in DOMAIN_TARGETS[domain]:
            cands = section.rules.get(target, {}).get("any")
            seeded = _seeded_rule(domain, target)
            if cands is None and seeded is None:
                continue
            tables.append({"target": target, "label": "Item icons" if domain == ITEM else category_label(target),
                           "cands": [d.describe(c) for c in cands or []], "exists": cands is not None,
                           "changed": cands != seeded, "editor": global_rule_page(domain, target)})
        own = [(k, page_url(domain, k)) for k in sorted(section.own_rules)]
        out.append({"domain": domain, "title": "Items" if domain == ITEM else "Misc", "tables": tables, "own": own})
    return out
