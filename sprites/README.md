# Sprite Service

Self-hosted Pokémon sprites and artwork for PokeTeamDex (#244). Design and task list: [`docs/investigation/244-backend-sprite-url-consolidation.md`](../docs/investigation/244-backend-sprite-url-consolidation.md).

Status: serves files (#353), imports the git sources (#354) and Pokémon Showdown (#355), indexes every image by PokéAPI name (#356), and chooses a file per `SpriteUrlsFull` field from configurable preferences, served by the lookup API (#357). The admin API (#357) edits preferences and starts imports; the admin UI (#359) at `/admin` browses every Pokémon's files and pins them, sets global defaults and rules, works through unmatched files and runs imports; it does the same for items and misc art (#419).

---

## Structure

| Path | Purpose |
|------|---------|
| `app/main.py` | `create_app()`: `GET /health`, `/files/*` static files (CORS + immutable cache headers) |
| `app/schemas.py` | Response models for every route, and request-body models published only as schemas (the routes still check their own bodies) (#405). Responses keep unknown fields and skip unset ones, so the JSON is unchanged |
| `app/openapi.py` | What `/docs` shows (#405): the overview, tag descriptions, the `AdminSecret` scheme, and dropdowns for gens, targets, scopes, fields, kinds and queue statuses |
| `app/config.py` | `Settings`: `DATA_DIR`, `PUBLIC_BASE_URL`, `SHARED_DIR` (the repo's `shared/`, for `pokemon_registry.json`; `/app/shared` in the image, `../shared` from a checkout), `file_url()` |
| `app/importers/sources.py` | Every source: git repos, refs and folder rules; Showdown folders; `sources.toml` overrides |
| `app/importers/git_import.py` | Sparse, shallow, blob-less clone per source → publish a revision |
| `app/importers/showdown_import.py` | Showdown folder listings → incremental HTTP mirror → publish a revision |
| `app/importers/custom_import.py` | The `custom` source (#392): `<DATA_DIR>/custom/` → publish a revision; file names, credits, uploads |
| `app/importers/revisions.py` | Revision folders, manifests, diffs, hard-linking, prune (shared by all importers) |
| `app/importers/webp.py` | Lossless animated WebP copies of APNGs in `animated/` folders, so Flutter web animates them (it draws APNGs as stills off Chromium) |
| `app/importers/common.py` | Import errors and results, the per-source lock, revision pruning |
| `app/importers/__main__.py` | CLI: `import`, `status`, `prune`, `convert-webp` |
| `app/index/names.py` | PokéAPI's Pokémon, form and species names, loaded from the `pokeapi-data` CSVs |
| `app/index/dex.py` | Generations, types and regional dex numbers for the admin UI's list filters, plus the game → regional dex table (same games as the app's Pokédex filter) |
| `app/index/resolve.py` | `Resolver`: a source's own name (`mrmime`, `garchomp-megaz`, `indeedee-f`) → PokéAPI keys |
| `app/index/matchers.py` | One matcher per source: folder layout → kind/gen/game/style/shiny/female, file name → keys; alias and known-extra tables |
| `app/index/items.py` | Item keys (the backend catalog's item names, from PokéAPI's item CSVs plus `shared/ps_data/items.json`; 12 aliases; each game's machine from `shared/machines.json`, #523) and misc keys (PokeSprite's `data/misc.json`, plus `misc_extra.json`) (#416) |
| `app/index/misc_extra.json` | Misc entries `misc.json` lacks (#490): the 5 newer ribbons (Hisui, Twinkling Star, Paldea Champion, Once-in-a-Lifetime, Partner). Keys with no PokeSprite file, so they take custom art; `misc.json` wins if it gains one |
| `app/index/item_matchers.py` | Item and misc matchers for PokéAPI `sprites/items/`, PokeSprite `items/`, `items-outline/`, `misc/` and custom `items/`, `misc/` (#416) |
| `app/index/imagesize.py` | Width/height from PNG, GIF, WebP and SVG headers |
| `app/index/db.py` | SQLite schema of `index.sqlite` |
| `app/index/build.py` | Index build, coverage and the unmatched queue (to do, expected, ignored, assigned) |
| `app/index/__main__.py` | CLI: `build`, `unmatched`, `coverage`, `show` |
| `app/lookup/prefs.py` | Preferences: rules per slot/field and gen, per-Pokémon rules and pins, and the items and misc sections (#417); YAML and database load/save |
| `app/lookup/chooser.py` | `Chooser`: pins, then rules, applied to one key's indexed files → one file per `SpriteUrlsFull` field |
| `app/lookup/item_chooser.py` | `ItemChooser` (#417): an item's pin, own rule, then the global `sprite` rule → its one file; `MiscChooser` (#418): the same with the category's rule; both on `DomainChooser` |
| `app/lookup/api.py` | Lookup API: `/v1/pokemon/{key}/assets`, `/v1/pokemon/{key}/resolved`, `POST /v1/resolve`, the same three for items under `/v1/items` (#417), and misc categories and entries under `/v1/misc` (#423) |
| `app/lookup/snapshot.py` | Compares the chooser with the backend's sprite URLs before #358 |
| `app/lookup/item_snapshot.py` | The item change report (#422): the catalog's item sprites before #420 against the item chooser |
| `app/lookup/__main__.py` | CLI: `resolve`, `prefs export/load`, `snapshot [--items]` |
| `preferences.yaml` | The preferences, seeded from the backend's behaviour; loaded into an empty database |
| `app/admin/api.py` | Admin API (`/v1/admin`, needs `ADMIN_SECRET`): preference edits and preview for Pokémon, items and misc (#418), YAML export/import, imports, the unmatched queue (assign, ignore), custom art |
| `app/admin/jobs.py` | One background import at a time, with its log and result |
| `app/admin/backend.py` | Flushes the backend's `/resolved` cache after a change |
| `app/importers/run.py` | Runs imports + one index rebuild; shared by the CLI and the admin API. Sends the Discord notifications. |
| `app/importers/history.py` | Records each run in `imports/last-run.json` for the Imports page |
| `app/notify.py` | Posts import notifications to `DISCORD_WEBHOOK_URL` (optional) |
| `app/logs.py` | Logging (#406): JSON stdout, rotating file, Loki push (optional), and the request log |
| `app/cli.py` | Logging for the CLIs (#406): `run_cli` (start, exit code, crash) and `echo` (print + log) |
| `app/ui/domain_pages.py` | Admin UI for items and misc (#419): the lists, each item's and misc entry's page, their rule editors, the Defaults Items and Misc tabs, and their sections of the Pins, Overrides and Advanced rules pages |
| `app/ui/client_logs.py` | `POST /admin/logs`: the admin UI's browser errors, logged as `admin_ui` |
| `app/ui/routes.py` | Admin web UI (`/admin`, #359): sign-in, the Pokémon list, the Pokémon page and the Pins page. Pages only read; changes go through the admin API |
| `app/lookup/preview.py` | `preview()`: what a preference change would do to every Pokémon's images (the admin UI's Preview changes dialog, #391) |
| `app/ui/listing.py` | The Pokémon list's filters and sorts (generation, game, type; dex number or name), and a species' forms |
| `app/ui/defaults.py` | Global defaults: the rule a pick writes (the pick, then the field's previous rules as fallbacks), Reset, and the source/style options per field with how many Pokémon each covers |
| `app/ui/rule_pages.py` | The Defaults page, its option picker, and the Advanced rule list and editor |
| `app/ui/maintenance.py` | The Unmatched queue and Imports pages |
| `app/ui/session.py` | UI sign-in through the backend's `/auth/login` + `ADMIN_EMAILS`, and the signed session cookie |
| `app/ui/templates/` | Jinja2 pages and the htmx fragments they reload |
| `app/ui/static/` | `admin.js` (calls the admin API), `admin.css`, and a vendored `htmx.min.js` (2.0.11; no CDN) |
| `tests/` | pytest suite (`python -m pytest`); `tests/fixtures/` holds a trimmed real Showdown listing, a trimmed copy of PokéAPI's CSVs `resolved_snapshot.json` (the backend's sprite URLs, from `scripts/capture_sprite_snapshot.py`) and `item_snapshot.json` (the catalog's item sprites before #420, from `scripts/capture_item_sprite_snapshot.py`) |
| `Dockerfile` | Image `ghcr.io/kwasiasante/poketeamdex-sprites`; build context is the repo root |

## Endpoints

| Route | Description |
|-------|-------------|
| `GET /health` | `{"status": "ok", "files_dir": true}` |
| `GET/HEAD /files/<path>` | File at `<DATA_DIR>/files/<path>`. Hits get `Cache-Control: public, max-age=31536000, immutable`; every response (including 404) gets `Access-Control-Allow-Origin: *` for the web build. |
| `GET /v1/pokemon/{key}/resolved?gen=&explain=` | The chosen file per `SpriteUrlsFull` field (same 16 field names as the backend). `gen` omitted = no gen (the Pokédex). `explain=true` adds the rule behind each choice. 404 for an unknown key. |
| `POST /v1/resolve` | `{"keys": [...], "gen": 5}` → `{"results": {key: sprite_urls or null}}`, up to 500 keys; the backend's call for `/varieties` and `/forms` (#358) |
| `GET /v1/pokemon/{key}/assets` | Every indexed file for the key, grouped by source and kind, bonus art included |
| `GET /v1/items/{key}/resolved?explain=` | `{"key", "sprite", "why"}`: the item's chosen file (#417). `why` only with `explain=true`. 404 for a name that isn't an item |
| `POST /v1/items/resolve` | `{"keys": [...]}` → `{"results": {key: {"sprite": url or null} or null}}`, up to 500 keys; the backend's call for `/items` (#420) |
| `GET /v1/items/{key}/assets` | Every indexed file for the item, grouped by source and kind (`item`) |
| `GET /v1/misc` | `{"categories": [{"category", "count"}]}`: the misc categories the index has (#423) |
| `GET /v1/misc/{category}` | `{"category", "count", "entries"}`: every entry with `key`, `name` (English), `names` (`eng`, `jpn`, `jpn_ro`), `description`, `origin_gen`, `extra` (the category's other `misc.json` fields: a mark's `id` and `title`, a type logo's `colors`, `attributes`), `sprite` (the chosen URL) and `variants` (variant → URL for every file: `gen-8`, `home`, `gen-4/shadow`…; custom art as `custom[/<label>]`). The backend's source for `/misc` (#424). 404 for an unknown category |
| `GET /v1/misc/{category}/{name}?explain=` | One entry, the same shape, plus `why` with `explain=true`. 404 for an unknown category or entry |
| `GET /v1/misc/{category}/{name}/assets` | Every indexed file for the entry, grouped by source and kind (`misc`) |

An item `key` is the backend catalog's item name (`leftovers`, `normalium-z`, `tm01`); an old name answers like its item (`leek` → `stick`). A Pokémon `key` is a PokéAPI Pokémon or form name, not case-sensitive (`Pikachu` = `pikachu`; `POST /v1/resolve` answers under the name as sent). The lookup endpoints are public and read-only: they only return URLs of files `/files` already serves. They answer 503 until an index has been built.

**Interactive docs**: `/docs` (Swagger UI) and `/redoc` describe every lookup and admin endpoint, with examples. Click **Authorize** and enter `ADMIN_SECRET` as *AdminSecret* to try the admin API from the browser. Gens, targets, scopes, fields, kinds and queue statuses are dropdowns.

### Admin API

Every `/v1/admin` route needs `X-Admin-Secret` equal to `ADMIN_SECRET` (with `ADMIN_SECRET` unset, scripts get 403), or a signed-in admin UI session plus the UI's `X-Admin-UI: 1` header. Another site can't add that header without a CORS preflight, which the service never allows, so the session cookie alone changes nothing.

### Admin UI

`/admin` (#359): server-rendered pages (Jinja2 + htmx), no build step. Sign in with a PokeTeamDex account whose email is in `ADMIN_EMAILS`; the service checks it with the backend's `POST /auth/login` and `GET /auth/me` and keeps neither the password nor the token. The session is an HMAC-signed, `HttpOnly`, `SameSite=Strict` cookie (7 days) holding only the email, re-checked against `ADMIN_EMAILS` on every request. Pages send a strict Content-Security-Policy (scripts and styles from the service only).

| Page | What it does |
|------|--------------|
| `/admin/pokemon?q=&gen=&game=&type=&sort=&forms=` | Every Pokémon in dex order with its icon, number and types, and the app Pokédex's filters: generation, game (its regional dex, in that dex's order; needs a generation, like the app), type, sort by dex number or name. `forms=true` adds form entries; a search (name or number) always includes them. A Pokémon whose default form has another name is listed once, by that name (`unown-a` links to `unown`, #390) |
| `/admin/pokemon/{key}?gen=&species=` | Per `SpriteUrlsFull` field: the chosen file, the rule or pin behind it, and every file that could fill it, grouped by source (a gen's view lists only that gen's battle sprites). A bar links every Pokémon and form of the species, and a contents panel jumps to each field. `species=true` adds the species' default Pokémon's files. Click a file to pin it (every gen, or the gen shown); Unpin removes a pin. Each field also lists the same variant's files of **other kinds**, collapsed, so one can be pinned across kinds (a HOME render as `official_artwork`, #391). **Own rules** lists the Pokémon's own rule lists, with an editor per target and scope |
| `/admin/pokemon/{key}/rules/{target}/{scope}` | The rule editor for one Pokémon's own list (#391): it replaces the global list of that target and scope for this Pokémon; Restore loads `preferences.yaml`'s own list for it, if any. An alias edits its Pokémon's (#390) |
| `/admin/pokemon/{key}/icon` | Redirects to the key's Pokédex icon, so list rows load their icons as they scroll into view |
| `/admin/items?q=&category=&pocket=&missing=` | Every item (#419) with the icon the app gets, its category; filters by PokéAPI category and pocket (`none`: Showdown-only items), search (an old name finds its item), **No image** (items no rule finds a file for) |
| `/admin/items/{key}` | The item's chosen file and the rule or pin behind it, every file grouped by source and style (click one to pin it), Unpin, **Upload your own…**, its own rule, and its PokéAPI id, category, pocket and old names. An old name redirects to its item |
| `/admin/misc?category=&missing=` | One tab per misc category, a grid of every entry's image with its name; **No image only** |
| `/admin/misc/{category}/{name}` | The same page for a misc entry, plus its `misc.json` data: names, description, origin gen and the rest (mark titles, type-logo colours…) |
| `/admin/items/{key}/rules/sprite/any`, `/admin/misc/{category}/{name}/rules/sprite/any` | The rule editor for an item's or misc entry's own list. Item and misc candidates take a source, gen and style |
| `/admin/rules/items/sprite/any`, `/admin/rules/misc/{category}/any` | The rule editor for the global item list and a misc category's list |
| `/admin/pins` | Every pin, by Pokémon, with its file, gens and note; then item pins and misc pins in their own sections (#419). Unpin from here too |
| `/admin/preferences` | The **Preferences** hub (#391), one top-bar link with five tabs: Defaults, Pokémon overrides, Custom art, Advanced rules, YAML. Opens Defaults. **Every save previews first:** a dialog lists each Pokémon/form, item or misc entry whose image the change would affect (each links to its page), before → after, grouped by field (`POST /v1/admin/preferences/preview`); Save applies it, Cancel leaves everything as it was |
| `/admin/defaults?tab=&sample=` | *Defaults tab.* Global defaults. Tabs: Every tab (scope `any`), Pokédex (`none`), Gen 1–9. Per field: what it uses, a preview for a sample Pokémon (global rules only), **Change** and, once picked, **Reset** |
| `/admin/defaults/options?field=&tab=` | Every source/style with files for the field (a gen tab: that gen's battle sprites), with a sample image and how many Pokémon/forms it covers. Click one to pick it |
| `/admin/defaults/items?sample=`, `/admin/defaults/misc` | The Defaults tab's **Items** and **Misc** tabs (#419): the item rule (with a sample item, `leftovers` by default) and one row per misc category (with its first entry that has a file); **Change** lists every source and style with files and how many items or entries each covers (`/admin/defaults/domain-options?domain=&target=`). A pick goes first and the rest of the list stays as fallbacks; **Reset** restores `preferences.yaml`'s list |
| `/admin/preferences/custom` | *Custom art tab* (#392): every custom file with its image, credit (artist, link, note), what it fills and the pins that use it, or why it isn't indexed. **Upload** (Pokémon, kind, gen, shiny/female, file, credit; "Pin it now"; or an item or misc entry with an optional label, #419), **Edit credit**, **Delete** (removes its pins too, after a confirm). Item and misc art is listed with its domain |
| `/admin/preferences/overrides` | *Pokémon overrides tab* (#391): every Pokémon with its own pins or rules, as images. Each pin shows the file it pins, with its note, **Change** (that field on the Pokémon page) and **Unpin**; each own rule shows the files it gives the Pokémon, with **Edit**. **Find a Pokémon** to add one. Then items and misc entries with a pin or own rule (#419): the image each gets, the pin, the rule, **Unpin**, **Edit rule** |
| `/admin/rules`, `/admin/rules/{target}/{scope}` | *Advanced rules tab.* Every global rule list (changed from `preferences.yaml` marked), and an editor for one list: drag or ↑↓ to reorder, add, remove, every candidate option; Save, Restore `preferences.yaml`'s, Delete. Then the item rule and each misc category's (#419), and the items and entries with their own rule |
| `/admin/preferences/yaml` | *YAML tab.* Every rule and pin as YAML (#391): edit and Save (`PUT /v1/admin/preferences/export`; a parse error is shown and nothing changes; names that aren't Pokémon and pins to files that aren't indexed are saved but listed), Download, Revert unsaved changes, Restore `preferences.yaml` (after a confirm). Comments aren't kept |
| `/admin/unmatched?status=&source=&domain=` | Files with no name, by state: To do, Expected extras (grouped by reason), Ignored, Assigned by hand. Assign one to Pokémon/forms, item names or misc keys as its domain says (the guess is filled in, names are suggested; comma-separate several), Ignore it, or undo either. Item and misc files are tagged; `domain` (`pokemon`, `item`, `misc`) shows only those (#419) |
| `/admin/imports` | Per source: where it comes from, current and previous revision (files, size), files indexed and unmatched to do, and what the current revision added, removed and changed (loaded per source). Import or Force one source or all; the last run (or the running one, with its log, refreshed every 2 s) |

Pins go through `PUT`/`DELETE /v1/admin/pokemon/{key}/pins/{field}`, so they flush the backend's cache like any API change.

**Global defaults are ordinary rules.** Picking an option for a field on a tab saves `rules.<field>.<scope>` as the pick followed by what the field used before (the seed's rule at that scope if it has one, else what it inherits), through `PUT /v1/admin/preferences/rules/{field}/{scope}`. Pokémon the pick has no file for keep their image. Picking again replaces the pick rather than stacking; Reset restores the seed's rule or deletes it. A field's rule beats its slot's and the tab's beats `any`, so an "Every tab" pick applies wherever a tab has no pick of its own. The option lists are cached per index build.

| Route | Description |
|-------|-------------|
| `GET /v1/admin/preferences` | The stored preferences, in the YAML document's structure |
| `GET /v1/admin/custom?domain=` | Every custom file (#392): path, `domain`, Pokémon/item/misc key, kind and variant, the field it fills, indexed or why not, URL, credit, the pins that use it. `domain` (`pokemon`, `item`, `misc`) narrows it (#418) |
| `POST /v1/admin/custom` | Upload (multipart: `file`, `key`, `kind`, `shiny`, `female`, `gen`, `style`, `artist` (required), `link`, `note`, optional `pin_field`/`pin_gen`): saves it under its name (replacing the same kind and variant), imports `custom`, rebuilds the index, and pins it when asked. 422 for a missing artist, an unknown kind, a gen on a non-battle sprite, or a file that isn't a PNG/GIF/WebP; 404 for an unknown Pokémon; 413 over 20 MB. With `domain: item` or `misc` (#418), `key` is an item name or `<category>/<name>`, the file is saved as `sprite[--style]` in its folder, `kind` and `gen` aren't used, and `pin_field` can only be `sprite` |
| `PUT /v1/admin/custom/credit?path=` | Replace a file's credit (`{"artist", "link", "note"}`, artist required) |
| `DELETE /v1/admin/custom?path=` | Delete a custom file and the pins that use it; re-imports |
| `POST /v1/admin/preferences/preview` | What a change would do, saving nothing (#391). Body `{"rule": {"domain", "key": <Pokémon, item, misc key or null>, "target", "scope", "cands": [...] or null to delete}}` (`domain`: `pokemon` by default, `item` or `misc`, #418), `{"yaml": "..."}` or `{"reset": true}`. Returns, per field (with its `domain`), every Pokémon/form, item or misc entry whose file changes (before/after URL, why, and the gens: `everywhere` or a list). Only runs the chooser where a key's pins or candidate lists differ, so an unchanged document takes under a second and a broad rule change a few seconds |
| `GET` / `PUT /v1/admin/preferences/export` | The preferences as YAML / replace them all with a YAML body (422 and no change if it doesn't parse). The reply's `warnings` lists names that aren't Pokémon or forms and pins to files not in the index: saved, but they do nothing (#391) |
| `POST /v1/admin/preferences/reset` | Replace them with the image's `preferences.yaml` |
| `PUT` / `DELETE /v1/admin/preferences/rules/{target}/{scope}` | A global candidate list (JSON list body), e.g. `.../rules/icon_shiny/any` |
| `PUT` / `DELETE /v1/admin/pokemon/{key}/rules/{target}/{scope}` | One Pokémon's own list |
| `PUT` / `DELETE /v1/admin/pokemon/{key}/pins/{field}?gen=` | Pin a file (`{"source", "path", "note"}`; it must be in the index), for every gen or one |
| `PUT` / `DELETE /v1/admin/preferences/item-rules/sprite/any` | The global item list (#418). Item candidates take `source`, `kind`, `gen`, `game`, `style` |
| `PUT` / `DELETE /v1/admin/preferences/misc-rules/{category}/any` | A misc category's list, e.g. `.../misc-rules/ribbon/any` |
| `PUT` / `DELETE /v1/admin/items/{key}/rules/sprite/any` | One item's own list; an old name (`leek`) is stored on its item |
| `PUT` / `DELETE /v1/admin/items/{key}/pins/sprite` | Pin a file for an item (`{"source", "path", "note"}`, no gen; it must be in the index) |
| `PUT` / `DELETE /v1/admin/misc/{category}/{name}/rules/sprite/any` | One misc entry's own list |
| `PUT` / `DELETE /v1/admin/misc/{category}/{name}/pins/sprite` | Pin a file for a misc entry |
| `GET /v1/admin/unmatched?source=&known=&status=&domain=` | Files with no name: `status` = `todo` (default), `expected` (also `known=true`), `ignored` (with `note`) or `assigned` (with `keys`). Each has its `domain`; `domain` = `pokemon`, `item` or `misc` narrows it (#418) |
| `PUT /v1/admin/files/keys?source=&path=` | Give a file keys by hand (`{"keys": [...]}`; `[]` removes them): Pokémon/forms, item names or misc keys, as the file's kind says (#418; 404 for a key of another domain). Applies to the live index at once and survives rebuilds; flushes those Pokémon (or the misc copy). Keys the matcher found stay |
| `PUT` / `DELETE /v1/admin/files/ignored?source=&path=` | Leave an unmatched file out of the queue (`{"note"}`), or put it back. 409 for a file that has keys |
| `POST /v1/admin/import/{source}?force=` | Start an import of one source or `all` in the background (202; 409 while one runs) |
| `GET /v1/admin/import` | The running or last import: status, result, log (last 500 lines) |

Each change flushes the backend's `/resolved` cache (`DELETE /admin/cache/pokemon` with `BACKEND_ADMIN_SECRET`): the key's Pokémon and its species' default Pokémon for a per-Pokémon change, everything for a global change, a YAML import, a reset or an import that changed files. The response's `cache_flush` reports it (`ok (…)`, `skipped: …`, `failed: …`); a failed flush doesn't undo the change.

Items and misc (#418): the backend reads item sprites live, so an item-only change reports `cache_flush: skipped: items are not cached`. A misc change calls the backend's `DELETE /admin/cache/misc` (#424) and reports that; a YAML import with a `misc:` section and an import that changed files add `misc_cache_flush`.

File paths include the source revision (`files/<source>/<revision>/…`, from #354), so a URL never changes meaning and can be cached forever.

## Data layout

| Path under `DATA_DIR` | Contents |
|---|---|
| `files/<source>/<revision>/<original path>` | Published images, served at `/files/...`. `<revision>` is the first 12 characters of the upstream commit SHA, or for Showdown the import date (`2026-11-30`, then `2026-11-30.2` for a second import that day). |
| `imports/<source>.json` | Current and previous revision: commit, import time, file count, size |
| `imports/<source>/<revision>.json` | Manifest: path → sha256, size (used for diffs and hard-linking) |
| `imports/<source>/derived/<revision>.json` | Animated PNGs converted to WebP in that revision: PNG path → WebP path, sha256, size. The WebP sits next to its PNG in `files/`; pruned with the revision |
| `imports/last-run.json` | The last import run (command line or admin API): sources, trigger, times, outcome; for the Imports page |
| `git/<source>/` | The source's sparse clone (`.git` only: the checkout is emptied after each import), kept so later imports download only changes |
| `mirror/showdown/` | Showdown files as last downloaded, plus `.mirror-state.json` (listed size and date, ETag, Last-Modified per file). Makes imports incremental and resumable. |
| `index.sqlite` | The index (below), rebuilt after imports, and the preferences (never touched by a rebuild); WAL mode |
| `sources.toml` | Optional overrides (below) |
| `custom/` | Hand-picked art (#392), the `custom` source's own folder: `<pokémon>/<kind>[-flags].<ext>` and `credits.yaml`. Uploads write here; files can also be dropped in by hand. Back it up: nothing else has these files |

## Importers

```bash
python -m app.importers import --all            # or: import pokeapi showdown
python -m app.importers import pokeapi --force  # rebuild even if up to date
                                                # (showdown: also accepts a folder that shrank >10%)
python -m app.importers status
python -m app.importers import --all --no-prune # keep old revisions this time
python -m app.importers import showdown --no-index  # don't rebuild the index afterwards
python -m app.importers prune [--dry-run]       # keep current + previous revision only
python -m app.importers convert-webp            # WebP copies for already-imported revisions, then reindex
```

With `DISCORD_WEBHOOK_URL` set, every import run (CLI or admin API) posts to Discord when it starts, for each source that fails, when it finishes (green; orange with failures or an index warning) and if it crashes. A notification that can't be sent is logged as a warning and never fails the import.

| Source | Repo | Ref | Imported folders |
|---|---|---|---|
| `pokeapi` | PokeAPI/sprites | `master` | `sprites/items/` (item icons, #416) and `sprites/pokemon/` minus unused 3D renders (Let's Go; Gen 8 BDSP/Legends Arceus/Sword-Shield; Gen 9 Champions/Legends Z-A; their `icons/` are kept) and `other/showdown/` (#355 mirrors Showdown itself). No `back/` folders anywhere (unused). About 5.4 GB, 52k files. |
| `pokesprite` | msikma/pokesprite | `c5aaa61` (pinned) | `pokemon-gen7x/`, `pokemon-gen8/`; item icons `items/`, `items-outline/` and `data/item-map.json`; ribbons, marks, types and the rest under `misc/` and `data/misc.json` (#416) |
| `bamq` | bamq/pokemon-sprites | `c1958e7` (pinned) | `pokemon/` |
| `koenig` | koenigderluegner/pokemon-sprites | `main` | `apps/pokemon-sprite/sprites/` (26,576 icons) and `apps/pokemon-sprite/data.json` (species number and category per icon, read by the index) |
| `pokeapi-data` | PokeAPI/pokeapi | `master` | `data/v2/csv/pokemon_species.csv`, `pokemon.csv`, `pokemon_forms.csv` (the names the index matches files to), plus `types.csv`, `pokemon_types.csv`, `pokemon_form_types.csv`, `pokedexes.csv`, `pokemon_dex_numbers.csv` (the admin UI's type and game filters, #359), and `items.csv`, `item_categories.csv`, `item_pockets.csv`, `item_game_indices.csv` (item keys, #416). ~400 KB, no images |

The two pins match `scripts/build_icon_map.py`, so self-hosted icons match `shared/pokesprite_icons.json`.

| Source | Upstream | Imported folders |
|---|---|---|
| `showdown` | `https://play.pokemonshowdown.com/sprites` | `gen1`; `gen2`–`gen5` and their `-shiny` folders; `gen6`; `gen5ani`, `ani`, `dex`, `home` and their `-shiny` folders. 18 folders, 19,069 files, about 540 MB (measured 2026-11-30; `ani` and `ani-shiny` are 320 MB of it). Upstream has no `gen1-shiny` or `gen6-shiny`. |

How a git import works:
- **Resolve:** a branch ref is resolved with `git ls-remote`. If that commit is already the current revision and the folder rules are unchanged, the import does nothing.
- **Fetch:** `git fetch --depth 1 --filter=blob:none` plus non-cone sparse checkout, so no history and no files outside the selected folders are downloaded.
- **Publish:** files are copied into `files/<source>/.staging-<revision>/`, then renamed to the final name when complete. Files unchanged since the current revision are hard-linked to it instead of copied.
- **Animated PNG → WebP:** after publishing, every `.png` under an `animated/` folder that is an APNG (has `acTL`; PokéAPI's Emerald and HeartGold/SoulSilver sprites) gets a lossless animated `.webp` beside it with the same loop and frame timings. Flutter web only animates GIF and WebP off Chromium (its type sniffer calls every PNG static), so these never moved on Firefox. Each WebP is checked against its PNG frame by frame (libwebp merges identical consecutive frames, so the timeline is compared, not the frame count). The PNG is untouched. A WebP whose PNG is unchanged is hard-linked from the previous revision; a PNG that fails to convert is served as before, with a warning. The index serves the WebP in the PNG's place, with the PNG's match, so rules need no change; pins, manual matches and ignored files on the PNG path move to the WebP. Revisions imported before this run `convert-webp` once.
- **Report:** the old current revision becomes previous, and the import prints added/removed/changed counts with sample paths.
- **Empty the checkout:** the clone's working tree is emptied (a sparse pattern that matches nothing, then `git sparse-checkout reapply`) and `.git` is kept. Nothing reads the checked-out files after publish, and they were a third copy beside the pack and `files/` (≈5.3 GB for `pokeapi`). The next import checks them out again from the clone's own objects, so only changed blobs are downloaded. An up-to-date import and `prune` also empty it, which shrinks clones from before #485.
- **Prune:** after an import that changed something, revisions other than current and previous are deleted, and `git gc` drops the old commits' objects from the clone (HEAD's blobs stay). `prune` runs the same cleanup by hand; it refuses while an import of the source is running.
- **Failure:** a failed import leaves the current revision untouched. Its clone may keep a full checkout until the next import, which works either way. Only one import per source runs at a time (`flock`).
- **Windows data folder:** antivirus or a file watcher can lock new files for a while, which blocks the final folder rename. The importer retries for up to 5 minutes and says so; Linux never waits.

How the Showdown import works:
- **List:** each folder's directory listing (`<folder>/?view=dir`) gives every file's name, size and modification time. The sprites root lists dozens of folders we don't use, so the folder list is config, not discovered.
- **Check:** the listing is parsed strictly. A missing file list, a row without a size or date, or a link that doesn't match its file name means the page changed format: the import fails before publishing anything, and the current revision keeps serving. So does an empty folder, a 404 folder, or a folder that lost more than 10% of its files since the current revision (`--force` accepts a real removal).
- **Up to date:** if every listed name, size and date matches the current revision, nothing is downloaded.
- **Download:** only files whose listed size or date changed since they were mirrored, sent with `If-None-Match`/`If-Modified-Since`. Requests are 0.2 s apart on one keep-alive connection; 429 and 5xx responses are retried with backoff, honouring `Retry-After`. Each file must be an image of the listed size (no WebP is requested, since Cloudflare can convert images for clients that accept it). Showdown has Cloudflare Polish on, which serves some images re-optimised and slightly smaller than listed (e.g. `ani-shiny/absol-mega.gif`: 107,443 bytes, listed 104.97 KiB, `cf-polished: ok, orig_size=107492`; palette renumbered, no visible pixel changed). Such a copy is accepted when Cloudflare's reported `orig_size` matches the listing, and `orig_size` is recorded in the mirror state. Fetching the original would mean bypassing Cloudflare's cache, which isn't polite.
- **Resume:** download progress is saved to `mirror/showdown/.mirror-state.json` as it goes, also when an import fails, so the next run fetches only what's left.
- **Publish:** the mirror becomes `files/showdown/<date>/`, with files hard-linked from the mirror (a changed file is written to a new file and renamed, so older revisions keep their bytes). Same report and pruning as the git sources; the mirror itself is never pruned.
- **Skipped names:** a name that differs from another in the same folder only by case (`ani-shiny/unown-L.gif` next to `unown-l.gif`) or that Windows can't store (`types/???.png`) is skipped and reported, so a revision is the same on every filesystem. The import still checks that mirrored + skipped equals the listed count.

### Custom art (#392)

The `custom` source is art no other source has (a fan-made Unown A in the official-artwork style, …), from `<DATA_DIR>/custom/`. Its files are named for what they are, under the PokéAPI key they're for (an alias goes to its Pokémon, #390):

| Name | Fills |
|---|---|
| `unown/artwork.png` | `official_artwork` (`artwork-shiny`, `-female`, `-female-shiny` for the others) |
| `unown/home.png` | `home` and its variants the same way |
| `pikachu/battle_front-gen5.gif` | the gen 5 battle sprite; without `-genN`, the Pokédex's (no gen) |
| `meowstic/icon-female-shiny.webp` | `icon_female_shiny` |
| `unown/artwork--fanart.png` | `--<label>` sets the file's style, to keep two versions apart (`style: fanart` in a rule) |

Item and misc art (#416) goes in `items/<item key>/sprite.png` and `misc/<category>/<name>/sprite.png` (e.g. `items/leftovers/sprite--fanart.png`, `misc/ribbon/champion-ribbon/sprite.png`): one name, `sprite`, with the same `--<label>` for a style. The admin API lists, uploads and pins them (`domain` on `/v1/admin/custom`, #418); the admin UI doesn't yet (#419).

PNG, GIF or WebP; lower case. `credits.yaml` maps a file to `artist` (required for an upload), `link` and `note` (e.g. the licence or permission); the admin UI shows them next to the file. A name it can't read, or a folder that isn't a Pokémon, lands in the Unmatched queue with the reason.

- **Import:** `python -m app.importers import custom` (or Imports → custom, or any upload) publishes the folder's images as `files/custom/<time>/…` when they changed, then rebuilds the index. Credits stay in the folder, so editing one publishes nothing.
- **Never a default:** no rule in `preferences.yaml` names `custom`, so a custom file is only used where a pin or a rule asks for it.
- **Admin UI:** "Upload your own…" on any field of a Pokémon page (prefilled; "Pin it now" pins it to that field), or Preferences → Custom art (every file with its credit and pins; upload, edit credit, delete). An upload takes a few seconds: it imports and rebuilds the index.

Folder rules (git sources): each rule is a repo-relative folder (ending in `/`) or file, and the longest matching rule decides. That lets an excluded folder keep a re-included subfolder.

### `sources.toml`

Optional overrides, read from `<DATA_DIR>/sources.toml`, so the server can change sources without an image rebuild:

```toml
[pokeapi]
ref = "c0542f7c51215d9672439012838c99f520596cbd"   # pin instead of tracking master
exclude_extra = ["sprites/pokemon/other/dream-world/"]

[koenig]
enabled = false   # skipped by `import --all`

[showdown]
folders_extra = ["itemicons", "types"]   # mirror more Showdown folders
request_interval = 0.5                   # seconds between requests
user_agent = "PokeTeamDex-sprite-mirror/1.0 (contact: you@example.com)"
```

Git source keys: `ref`, `repo`, `enabled`, `include` / `exclude` (replace the defaults), `include_extra` / `exclude_extra` (add to them), `exclude_names`. Showdown keys: `base_url`, `enabled`, `folders` (replaces the default list), `folders_extra` (adds to it), `request_interval`, `user_agent`. Unknown sources or keys are an error.

## Index

`python -m app.index build` (run automatically after any import that changed something) maps every image in every source's current revision to **PokéAPI keys**: Pokémon names (`giratina-origin`, `indeedee-female`, `garchomp-mega-z`) and form names (`shellos-east`, `unown-b`, `xerneas-active`), from the `pokeapi-data` CSVs. Nothing is guessed: a file that can't be mapped is recorded as unmatched, with the reason and a best guess for review.

**Default forms are aliases (#390).** A Pokémon's default form is the Pokémon itself, so when its name differs (`unown-a`, `burmy-plant`, `shellos-west`, `xerneas-active`: 26 species) it is an alias of the Pokémon's key (`unown`), the key the backend asks for. No file, pin or rule is stored under an alias: the build files its files under the Pokémon, the admin API saves a pin or rule sent for it on the Pokémon (the Pokémon's own wins on a clash), and the lookup API answers an alias like its Pokémon. The admin UI lists the Pokémon once, by the alias's name, and `/admin/pokemon/unown-a` redirects to `/admin/pokemon/unown`. The default form is the one whose form id is the Pokémon's id; PokéAPI's `is_default` flag decides only for varieties, because for Xerneas it names Neutral while form 716 (and the app's base form) is Active. A Pokémon PokéAPI gives forms it doesn't have (Mothim, Scatterbug, Spewpa: `noCosmeticFormsPokemon` in `shared/pokemon_registry.json`, the same list the app uses) owns all of them: every form name is an alias, and the admin lists it once by its own name. The build reads that list, so a change to it needs a rebuild (the image copies the file, so it also needs a new image).

```bash
python -m app.index build                  # rebuild (also: after imports)
python -m app.index unmatched              # files with no key; exits 1 if any
python -m app.index unmatched --known      # ...plus expected extras, counted by reason
python -m app.index coverage               # species missing an icon / front / HOME / artwork
python -m app.index show garchomp-mega-z   # every file for one key, with kind, style, size and path
python -m app.index unmatched --domain item  # only item (or pokemon, misc) files
python -m app.index coverage --items --misc  # ...plus item and misc keys with no file (report only)
python -m app.index show type/fire         # works for item and misc keys too
```

**Items and misc (#416).** The same build also files item and misc art, in two more **domains** next to `pokemon`:
- **Item keys** are the backend catalog's item names (its `/items` `name`): PokéAPI's `items.csv` identifiers with a one-word `--suffix` cut off as the catalog cuts it (`normalium-z--held` → `normalium-z`, `bike--green` → `bike`; `storage-key--galactic-warehouse` keeps its suffix), plus every Showdown item PokéAPI doesn't have (`shared/ps_data/items.json`, slugged like the catalog: `PRZ Cure Berry` → `prz-cure-berry`). 12 of those are older names of items with art and are aliases, like a default form: `leek` → `stick`, `pretty-feather` → `pretty-wing`, and the Gen 2 Berries by effect (`berry` → `oran-berry`, `burnt-berry` → `aspear-berry`, `ice-berry` → `rawst-berry`, `miracle-berry` → `lum-berry`, …; the full list is `ALIASES` in `items.py`).
- **Misc keys** are `<category>/<name>` from PokeSprite's `data/misc.json` (PokéAPI has none of these): `ribbon/champion-ribbon`, `mark/…`, `origin-mark/galar`, `type/fire`, `type-logo/…`, `body-style/head`, `seal/…`, `special-attribute/shiny-leaf`. A category is singular in a key; the name is its first file's name without `-genN` or `--shadow`. `app/index/misc_extra.json` adds keys `misc.json` lacks (#490: `ribbon/twinkling-star-ribbon` and 4 more newer ribbons), with no file until custom art is uploaded for them.
- **Styles keep the plain icon unique.** `''` is an item's plain icon (a Z-Crystal's `--held` icon counts as plain). Everything else adds a part, joined with `/`: a `--variant` (`bag`, `green`), `outline` (PokeSprite's `items-outline/`), `genN` (a gen folder or `-genN` suffix), `dream-world`, `berries`, `underground`, `wonder-launcher`, `alt` (a second PokeSprite copy of an item its `item-map.json` already places, e.g. King's Rock under `hold-item/` and `evo-item/`), `generic` (PokéAPI's `tm-normal`/`hm-normal`, filed under every TM/HM) and `disc` (PokéAPI's type discs `tm-<type>`/`hm-<type>`; `disc/gen5` in its `gen5/` folder). A misc file's style is its `misc.json` variant (`gen-8`, `home`, `go`, `legends-arceus`, …), plus `/shadow`.
- **PokeSprite items** are placed by `data/item-map.json` (file → Gen 8 game index → PokéAPI's `item_game_indices.csv` → item); mints share one icon per stat, so one file has four keys. Files the map doesn't number are matched by name (`berry/oran` → `oran-berry`). Underground rocks and rotated copies on PokéAPI are known extras.
- **Machines (#523).** A TM, HM or TR teaches a different move in each game, so each game's machine is an item key of its own: `<item>@<version-group>` (`tm02@scarlet-violet`), 2,508 of them from `shared/machines.json` (`scripts/sync_machines.py`, #521), with their item's id, category and pocket. Each has its own choice, pins and rule, and `/v1/items/resolve` takes them like any key. Disc art is one file per type: PokeSprite's `items/{tm,tr,hm}/<type>.png` (and `items-outline/`) and PokéAPI's `tm-<type>`/`hm-<type>` are filed under every machine key of that kind and the type of its move in that game (`tm02@scarlet-violet`: Charm, Fairy), and under the item itself when its default game (the newest that has it: `tm02` → Legends Z-A, Dragon Claw, Dragon) matches. Curse's `???` TM03 in Gold/Silver and Crystal has no disc of its colour and gets the generic disc. A disc in a type no machine of its kind has is a known extra, and `tm-case` is an ordinary item. Without `machines.json` there are no machine keys and the discs are known extras. The admin items list shows only the items; an item's page lists each game's machine (move, type, chosen disc), newest first, linking to its page.

Without `items.csv` (an old `pokeapi-data` revision) or `data/misc.json`, the build logs it and leaves those files unmatched until the next import.

Measured on 2026-12-04 against PokeAPI/sprites `master` and PokeSprite `c5aaa61`: 2,177 item keys (12 aliases), 226 misc keys; 0 unmatched item or misc files. Since #523 the index also has 2,508 machine keys (2026-12-06: all with a disc, 2,506 a PokeSprite one). All 2,150 backend catalog items are keys; PokeSprite has a plain icon for 910 of them (a file of some kind for 939), and only `mail`, `pink-bow` and `polkadot-bow` have no file from any source. PokéAPI ships a few variant icons twice (`dropped-item--red.png` and `dropped-item-red.png`, also Holo Caster and Xtransceiver); both get the same style, never the plain one.

| Table | Contents |
|---|---|
| `source` | Indexed revision per source |
| `pokemon_key` | Every PokéAPI Pokémon/form name, its species, whether it's the species' default, whether it's a Pokémon (`is_pokemon`) or only a form entry, and `alias_of`: the Pokémon's key for its default form's name (schema 5, #390). Opening an older index fills `alias_of` and moves the aliases' files to their Pokémon; Xerneas's files need a rebuild (`python -m app.index build`) to move off Neutral |
| `asset` | One row per image: `kind` (`icon`, `battle_front`, `home`, `artwork`, `dream_world`), `gen`, `game`, `style`, `shiny`, `female`, `bonus`, width, height, sha256. URL: `files/<source>/<revision>/<path>` |
| `asset_key` | Asset → key, `match` = `auto` or `manual`, `domain` = `pokemon`, `item` or `misc` (schema 6, #416). The key column is still called `pokemon_key` |
| `item_key` | Every item key: PokéAPI `item_id`, `category` and `pocket` (all empty for a Showdown-only item) and `alias_of` (schema 6, #416) |
| `misc_key` | Every misc key: `category`, English `name` and the `misc.json` entry as JSON `data` (schema 6, #416) |
| `unmatched` | Assets with no key: reason, guess, `known` (expected, e.g. an egg) |
| `species`, `pokemon_type`, `form_type`, `dex_number` | Generation per species, types per Pokémon (and per form where they differ, e.g. Arceus), regional dex numbers: the admin UI's list filters (schema 3, #359). Empty until `pokeapi-data` includes the type and dex CSVs |
| `manual_key` | Hand-made assignments by source + path, kept across rebuilds (admin UI, #359). A file with a key leaves the queue; its `unmatched` row stays, so removing the key puts it back |
| `ignored_file` | Unmatched files marked as not needed, by source + path, with a note (schema 4, #359) |
| `pref_rule`, `pref_pin` | Preferences (below), kept across rebuilds. Like `manual_key`, both have a `domain` in their primary key (schema 6, #416): `pokemon`, `item` (#417) or `misc` (#423). An item or misc rule's `slot` column holds its target, its `pokemon_key` the item or misc key |

Schema version 6 (#416) adds `domain` to `asset_key`, `manual_key`, `pref_rule` and `pref_pin` (every existing row becomes `pokemon`) and the `item_key` and `misc_key` tables. Opening an older index upgrades it in one transaction and keeps every preference and hand-made match; item and misc files appear after the next import of `pokeapi-data`, `pokeapi` and `pokesprite` (they bring the new CSVs and folders), which rebuilds the index.

Schema version 2 (#357) adds `is_pokemon` and the preference tables. An older index is upgraded on open, but `is_pokemon` stays empty until the next build: run `python -m app.index build` once after deploying, or the lookup answers 503 asking for it.

How files are matched:
- **PokeAPI/sprites:** a number is a **Pokémon** ID (`10034` = `charizard-mega-x`), which is also its default form (`422` = `shellos`; `shellos-west` is its alias). `<number>-<form>` is a species' form (`422-east`, `201-b`, `869-ruby-cream-star-sweet`). Scarlet/Violet icons numbered above the last Pokémon ID use form IDs (`10344` = `sinistea-antique`). The folder gives kind, gen, game and style.
- **Showdown:** names are `toID(species)-toID(forme)` (`mrmime-galar`, `charizard-megax`, `indeedee-f`), compared to PokéAPI names with separators and accents removed. A bare name is Showdown's base forme, which for `maushold`, `minior` and `xerneas` isn't PokéAPI's default (aliases). CAP, Pokéstar and MissingNo. sprites are known extras.
- **PokeSprite / bamq:** slugs are PokéAPI-style; a `female/` folder means the female Pokémon when PokéAPI has one (`indeedee-female`), otherwise a female flag.
- **koenig:** style, shiny and female come from the file name (`Garchomp-Megaz-F-3DS-★`); `data.json` gives the species number (a match for another species is rejected) and marks Bonus, GO and Extra icons, which are indexed under their Pokémon as `bonus` and never as defaults. A Mega-named Switch icon (`Absol-Mega-Switch-LGPE`, `Garchomp-Megaz-Switch-SwSh`) shows the regular Pokémon with its Mega Stone, not the Mega (those games have no Mega icons), so it's a `bonus` of the regular Pokémon; the Mega's own icon is the plain name (`Garchomp-Megaz`, `Meowstic-F-Mega`).
- **Shared rules:** a female mark (`-f`) is the separate female Pokémon/form when PokéAPI has one, otherwise a `female` flag on the plain key (`garchomp-f`); a name that starts exactly one of the species' names completes to it (`pikachu-alola` → `pikachu-alola-cap`); Alcremie's 63 cream × sweet spellings are generated. Spelling differences that don't follow a rule, including typos upstream, are alias tables in `matchers.py`.

Measured on 2026-11-30 (104,388 images): 0 unmatched; 877 known extras (CAP 546, Pokéstar 149, eggs, placeholders, koenig's 3 Gen 10 species that PokéAPI doesn't have yet); every species 1–1025 has an icon, front sprite, HOME render and official artwork. A first build reads every image header (about 100 s on a Docker Desktop bind mount); later builds reuse sizes by sha256 (about 25 s there, mostly SQLite writes through the mount).

## Preferences and lookup

The chooser fills each of the 16 `SpriteUrlsFull` fields from one key's indexed files. A field is a **slot** (`artwork`, `home`, `battle_front`, `icon`) plus shiny and female: `home_female_shiny` is slot `home`, shiny, female.

Per field, in order:
1. **Pin:** an exact file (source + path) for this key and field, for one gen or every gen.
2. **Rules:** an ordered list of candidates. The first one that matches a file wins. Lists are looked up from most to least specific: the key's own rules before the global ones, a field (`icon_shiny`) before its slot (`icon`), the gen's scope (`5`, or `none` when no gen is asked) before `any`.

A candidate filters by `source` and optionally `kind` (default: the slot), `gen`, `game` and `style` (`''` matches an empty value), and can apply only `for: pokemon` (varieties) or `for: forms` (form entries). With `of: species` it searches the files of the species' default Pokémon instead of the key's own: a form that looks like its species (Mimikyu-Totem, Scatterbug's patterns, Minior's meteors) has no icon of its own, and the games use the species' icon. `same_as: non-totem` answers whatever the key's regular counterpart answers for the field, with that key's own rules: a Totem looks like its counterpart (`mimikyu-totem-busted` → `mimikyu-busted`; `marowak-totem` → `marowak-alola`, from `TOTEM_COUNTERPARTS` in `chooser.py` because the name doesn't say), and it does nothing for other keys. `distinct: true` skips a file that is a byte-for-byte copy of one of the species' default Pokémon's files: Sword/Shield reused the base icon for Urshifu-Rapid-Strike and Mimikyu-Busted, so PokéAPI's icons for them show the wrong look, and koenig's real ones are used instead. Instead it can `use` another field's answer (`icon_shiny` falls back to `game_front_shiny`). With `authoritative: true`, a source that has the key but not the wanted shiny/female variant ends the search (only the box icons' female icons are used for the Pokémon they cover, #334).

Bonus art is never chosen. When several files match, the one indexed under the fewest keys wins (`home/716-neutral.png` over `home/716.png`, which also stands for Xerneas itself). For a female Pokémon or form (`indeedee-female`), a file flagged female is its regular look, and its species' female files count too.

`preferences.yaml` is the seed and the reviewable copy: the service loads it into a database that has never had preferences (once saved, even with no global rules, they're never re-seeded), and `prefs export` writes the database back out. It's seeded from the backend's sprite URL builders, plus fixes: base Unown's HOME image is `201-a.png`, and base Xerneas's is `716-active.png` (upstream `716.png` is Neutral); both from the investigation. PokéAPI has no form A official artwork for Unown, so its `official_artwork` fields are pinned to the HOME `201-a.png` too (#360, replacing the app's own override). An existing database keeps its preferences: apply new seed pins with the admin API (or the admin UI) rather than `reset`, which would drop your own changes.

### Item preferences (#417)

An item has one field, `sprite`, and one scope, `any`. Its pin wins, then its own rule, then the global `sprite` rule; a candidate filters by `source`, `kind`, `gen`, `game` and `style` (styles: see "Items and misc" under Index). Among several matching files, the one indexed under the fewest keys, then the first by path. An old name (`leek`) answers like its item (`stick`), and a rule or pin sent for it is stored on the item. They live in the `items:` section of `preferences.yaml`:

```yaml
items:
  rules:
    sprite:
      any:
      - {source: pokesprite, style: ''}       # PokeSprite's plain icon first (machines: the type disc)
      - {source: pokeapi, style: disc}        # machines: PokéAPI's type disc
      - {source: pokeapi, style: generic}     # machines: the generic disc (TM03 in Gen 2: ???)
      - {source: pokeapi, style: ''}
      - {source: pokeapi}                     # items with only variant icons
  keys:
    bike:
      pins:
      - {source: pokeapi, path: sprites/items/bike--green.png}
```

The seed pins the icon PokéAPI shows today for the three items that only have variant icons (`bike`, `contest-costume`, `leaf-letter`); N-Lunarizer, N-Solarizer and Reins of Unity need no pin because PokeSprite has a plain icon. PokéAPI also has its own `tm01.png` … per machine number (238); they mix Legends Z-A and outlined Scarlet/Violet art, so they are not per game and no seed rule reaches them before a disc (`trNN.png` included).

Each domain is seeded on its own: an index that already has Pokémon preferences gets the items section the first time it's opened, and once saved it's never re-seeded. A document without an `items:` section (an older export, `prefs load` of one) leaves the stored item preferences alone; one with it replaces them, and `reset` restores the seed's.

Measured on 2026-12-04 against the local index: all 2,150 catalog items resolve but `mail`, `pink-bow` and `polkadot-bow` (no file anywhere): 922 from PokeSprite, 1,225 from PokéAPI.

### Misc preferences (#423)

Misc works like items (one field, `sprite`; scope `any`; pin, then the entry's own rule), but the global rules are **per category**: a misc entry falls back to its category's rule (`ribbon`, `mark`, `origin-mark`, `special-attribute`, `type`, `type-logo`, `body-style`, `seal`). A file's style is its `misc.json` variant. The seed (`misc:` in `preferences.yaml`) puts each category's newest full set first, then the older ones:

| Category | Order |
|---|---|
| `ribbon` | `gen-8`, `gen-7`, `gen-6`, `gen-5`, `gen-4`, `gen-3` (each ribbon's newest art) |
| `mark` | `gen-8` |
| `origin-mark` | `home`, `legends-arceus` |
| `special-attribute` | `gen-8`, `legends-arceus`, `gen-7`, `gen-6`, `gen-4` (never a `/shadow` copy) |
| `type` | `gen-8`, `masters`, `go` |
| `type-logo` | `gen-8`, `legends-arceus` |
| `body-style` | `gen-8`, `gen-6` |
| `seal` | `home`, `gen-8`, `gen-4` |

The misc section is seeded on its own, like items: an existing index gets it the first time it's opened after #423. `/v1/misc/{category}` returns every variant's URL as well, so the app can show another variant (a Legends Arceus origin mark) without a rule change.

Measured on 2026-12-04 against the local index: all 226 misc entries resolve; ribbons 53 `gen-8`, 2 `gen-6`, 32 `gen-4`, 25 `gen-3`; a whole category takes about 30 ms.

```bash
python -m app.lookup resolve xerneas --gen 6 --explain   # chosen files and the rule behind each
python -m app.lookup resolve --item leftovers --explain  # an item's chosen file (#417)
python -m app.lookup resolve --misc ribbon/champion-ribbon --explain  # a misc entry's (#423)
python -m app.lookup prefs export [FILE]                 # database → YAML
python -m app.lookup prefs load [FILE]                   # YAML → database (default: preferences.yaml)
python -m app.lookup snapshot [-v]                       # compare with the backend's URLs; exits 1 on a difference
python -m app.lookup snapshot --items [-v]               # what the item sprites change to (#422); exits 1 if any is lost
```

### Snapshot check (#357 acceptance)

`tests/fixtures/resolved_snapshot.json` holds the backend's sprite URLs for 19 species × every gen and no gen, with their varieties and forms (668 responses, 10,688 fields), captured with `scripts/capture_sprite_snapshot.py`. `snapshot` maps each URL to the indexed file it names and compares it with the chooser. Measured 2026-12-01 against the full index:

| Outcome | Fields | Meaning |
|---|---|---|
| same | 9,326 | Same file; only the host differs |
| pinned | 28 | The Unown and Xerneas fixes |
| broken | 855 | The backend's URL was a 404 when captured. Mostly Gen 6 (it built `omegaruby-alphasapphire/`, upstream renamed it `omega-ruby-alpha-sapphire/`; its fallback builders use the new name since #375), plus versioned sprites guessed for forms that don't have them. The chooser returns the real file or nothing. |
| otherform | 35 | The backend's file is indexed under another form. Mostly box icons the games share (Urshifu-Rapid-Strike uses the base icon; PokéAPI's own icons for it are byte-identical), so the picture doesn't change; the chooser uses the file indexed under the key. Mimikyu-Busted, its Totem and Urshifu-Rapid-Strike change on purpose: koenig's icons for their own look instead of the base form's (`distinct`). Also male forms the box-icon map gives a female icon. |
| filled | 405 | The backend had nothing; the chooser has a file under this exact key (Unown and Vivillon forms' shiny artwork, Pikachu caps' Showdown HOME renders) |
| fallback | 20 | Ogerpon's female fields: the backend copied the regular file there; the chooser leaves them empty and the app falls back to the same regular file |
| deliberate | 19 | Listed in `snapshot.py`: Gen 9 shiny sprites of forms from Scarlet/Violet instead of Showdown, and a koenig icon instead of a battle sprite for Legends Z-A Megas |
| differ | 0 | |

Beyond the snapshot, every one of the index's 1,605 keys gets a real icon and shiny icon at gen 9 (none falls back to a battle sprite or nothing): box icons first, then PokéAPI's icon folders, koenig's menu icons (the only shiny icons for forms like Mimikyu-Busted and Urshifu-Rapid-Strike, and the only icons for the Legends Z-A Megas), then the species' box icon.

`test_real_snapshot` runs the same check in pytest when `SPRITES_SNAPSHOT_DATA_DIR` points at a data folder with a built index.

### Item change report (#422)

`tests/fixtures/item_snapshot.json` holds the sprite of every backend catalog item before #420 (2,150 items, 2,135 with a sprite, all PokéAPI files), captured with `scripts/capture_item_sprite_snapshot.py`. `snapshot --items` maps each URL to the indexed file it names and compares it with the item chooser. Measured 2026-12-04 against the local index with the seed preferences (machine rows remeasured 2026-12-06 for #523):

| Outcome | Items | Meaning |
|---|---|---|
| same | 887 | Same PokéAPI file. Items PokeSprite has no plain icon for: 883 (mostly Scarlet/Violet and Legends Z-A items), 3 Legends Z-A Mega Stones (Absolite Z, Garchompite Z, Lucarionite Z) and Ilima's Normalium Z |
| pokesprite | 1,248 | Now PokeSprite's icon, the intended default: key items 199, hold items 103, Berries 73, medicine 53, Mega Stones 47, evolution items 39, Poké Balls 38, mail 36, Z-Crystals 35 and smaller groups (910), and the 338 TMs, HMs and TRs: their default game's type disc (#523), where they had PokéAPI's `tm-normal`/`hm-normal` and `trNN` |
| changed | 0 | Another file than the two above: a pin or custom art. `-v` lists each |
| filled | 12 | No catalog sprite before; now the icon of the item they're an old name of: the 10 Gen 2 Berries (Berry → Oran…), `leek` → Stick, `pretty-feather` → Pretty Wing |
| lost | 0 | Must be 0: the command exits 1 otherwise |
| none | 3 | `mail`, `pink-bow`, `polkadot-bow`: no file from any source |
| unknown | 0 | Every catalog name is an item key |

With an index's own preferences (`snapshot --items` uses them), pins show up as `changed`. `-v` lists every item with its file before and after. `test_real_item_snapshot` checks the seed preferences (no `lost`, no `unknown`) when `SPRITES_SNAPSHOT_DATA_DIR` is set.

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `DATA_DIR` | `/data` | Data root inside the container. Images live in `<DATA_DIR>/files`. |
| `PUBLIC_BASE_URL` | empty | Public scheme + host, e.g. `https://sprites.poketeamdex.duckdns.org`. Public file URLs are built from this, never from the request, so they're correct behind any TLS-terminating proxy. Empty = relative `/files/…` URLs. |
| `ADMIN_SECRET` | empty | `X-Admin-Secret` for `/v1/admin`. Empty = admin endpoints disabled (403). Compose: `SPRITES_ADMIN_SECRET`. |
| `BACKEND_URL` | empty | The API whose `/resolved` cache is flushed after a change (compose: `http://api:8000`). Empty = no flush. |
| `BACKEND_ADMIN_SECRET` | empty | The API's `NOTIFY_UPDATE_SECRET`, for that flush. Empty = no flush. |
| `DISCORD_WEBHOOK_URL` | empty | Discord webhook for import notifications (started, finished, errors). Empty = none. Compose: `SPRITES_DISCORD_WEBHOOK_URL`. |
| `ADMIN_EMAILS` | empty | PokeTeamDex accounts allowed into the admin UI, comma-separated (case-insensitive). Sign-in also needs `BACKEND_URL`. Empty = UI disabled. Compose: `SPRITES_ADMIN_EMAILS`. |
| `SESSION_SECRET` | empty | Signs the admin UI's session cookie. Empty = a random key per start, so a restart signs everyone out. Compose: `SPRITES_SESSION_SECRET`. |
| `LOKI_URL` | empty | Loki base URL (e.g. `http://loki:3100`) for the logs. Empty = no Loki; stdout and the log file still work. Prod compose: `SPRITES_LOKI_URL`, else the API's `LOKI_URL`. |
| `LOG_DIR` | `<DATA_DIR>/logs` | Folder of the rotating log files (10 MB × 5): `poketeamdex-sprites.log` for the service, `poketeamdex-sprites-cli.log` for the CLIs. |

## Logging

Same sinks as the backend (#406): JSON lines on stdout (`docker compose logs sprites`), a rotating plain-text file, and, with `LOKI_URL`, a background push to Loki (dropped silently if Loki is down; never slows a request).

| What | Logger | Level |
|------|--------|-------|
| Every request: method, path, status, time; admin API calls add who made them (the UI admin's email, or `secret`) | `app.requests` | INFO, WARNING for 4xx, ERROR for 5xx (with traceback for a crash) |
| `/files/*`, `/admin/static/*`, list icons, the import-status poll and `/admin/logs` | `app.requests` | only when they fail (hundreds per page otherwise) |
| Admin UI sign-in, refused sign-in (email and reason, never the password), sign-out | `app.ui.routes` | INFO / WARNING |
| Imports from the admin API: start, each log line, result, crash | `app.admin.jobs` | INFO / WARNING / ERROR |
| Backend cache flushes | `app.admin.backend` | INFO, WARNING when failed |
| Admin UI browser errors: script errors, unhandled rejections, requests that got no answer (from `admin.js`, batched, at most 50 per page) | `admin_ui` | as sent (ERROR) |
| CLI runs (`python -m app.importers`, `app.index`, `app.lookup`): the command line, then exit code and duration, a usage error, or a crash with its traceback | `app.cli` | INFO, WARNING for a non-zero exit, ERROR for a crash |
| CLI output of commands that change something (`import`, `prune`, `index build`, `prefs load`) and every CLI error. Read-only commands' reports (`status`, `unmatched`, `coverage`, `show`, `resolve`, `prefs export`, `snapshot`) are not logged | `app.cli` | INFO, WARNING for stderr lines, ERROR for `error: …` |

Loki labels: `app="poketeamdex_sprites"`, `level`, and `job` (`server`, `admin_ui` for browser lines, `cli` for the CLIs). E.g. `{app="poketeamdex_sprites", level=~"WARNING|ERROR"}`, `{app="poketeamdex_sprites", job="cli"}`.

`POST /admin/logs` (body: a JSON array of strings, `X-Level` header) needs a UI session and `X-Admin-UI: 1`, like the admin API; it's the admin UI's counterpart of the backend's `POST /logs/device`.

The CLIs keep the terminal to themselves (no JSON lines in it): their logs go to `poketeamdex-sprites-cli.log` (its own file: two processes must not rotate one) and Loki only. They read `LOKI_URL` like the service, so `docker compose exec sprites python -m app.importers …` logs to Loki with no extra setup. A CLI run sends what's still queued for Loki before it exits.

## Proxy-agnostic by design

The service serves its own files and builds its own public URLs. A reverse proxy (Caddy, nginx, Traefik, a tunnel, …) only needs to forward the hostname to port `8010`; nothing in the repo depends on which proxy is used. The lookup API is public and read-only; the admin API and UI authenticate in the app (`ADMIN_SECRET`, or a PokeTeamDex account in `ADMIN_EMAILS`), not in the proxy.

## Local development

```bash
# From backend/: runs the API and the sprite service together
docker compose up sprites          # http://localhost:8010/health

# Or without Docker (any Python 3.12 venv)
cd sprites
pip install -r requirements.txt
DATA_DIR=./data uvicorn app.main:app --port 8010 --reload
python -m pytest -q
```

Production setup: [`backend/SETUP.md` → Sprite service](../backend/SETUP.md#sprite-service).
