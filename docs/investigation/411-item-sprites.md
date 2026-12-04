# Investigation: Item and Misc Sprites in the Sprite Service

**Issue:** [#411](https://github.com/KwasiAsante/PokeTeamDex/issues/411)  
**Branch:** `investigation/item-sprites`  
**Status:** Investigation complete, ready for implementation

---

## 0. Summary

Item images are the last sprites the app still loads from upstream GitHub. The backend catalog copies PokéAPI's `sprites.default` (`raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/<file>.png`) into each item at preload. The item detail screen skips the backend and reads the same URL straight from PokéAPI. 15 battle items that only Showdown has get no image at all. Ribbons are worse: the app hardcodes `raw.githubusercontent.com/msikma/pokesprite/master/misc/ribbon/` and builds the URLs itself.

**Decision:** extend the sprite service (#244) to two new domains beside Pokémon:

- **Items**: the backend catalog's `/items` gets its `sprite` from the service.
- **Misc**: the PokéAPI-independent images in PokeSprite's `misc/`: ribbons, marks, origin marks, special attributes (Mega sigil, Gigantamax and Alpha icons, Shiny Leaf…), type icons, type logos, body styles and seals. It gets its own lookup routes on the service and its own backend controller (`/misc`) that the app calls.

| Decision | Choice |
|---|---|
| Sources | PokeSprite `items/` + `items-outline/` + `misc/` (+ `data/item-map.json`, `data/misc.json`), and PokéAPI `sprites/items/` (all folders). Showdown's `itemicons/` is not imported: it copies PokéAPI's `gen5/`. Custom art covers what neither has. |
| Default item art | **PokeSprite first, PokéAPI as the fallback.** PokeSprite covers about 940 of the catalog's 2,150 items in one 32×32 Gen 8 style. The rest keep PokéAPI's image. |
| Per-generation item art | **No.** One field per item (`sprite`), scope `any` only. Gen-specific files are indexed (tagged `gen`), so they can be pinned, but no rule picks by gen. |
| Misc | A separate domain: keys `<category>/<name>`, one `sprite` field, a rule list per category. Names, descriptions and origin gen come from PokeSprite's `misc.json`. |
| Admin UI | **Full parity** with Pokémon, for items and for misc. |
| Backend | Items: `POST /v1/items/resolve` on the service. The catalog overlays `sprite` per response and keeps PokéAPI's URL when the service is down. Misc: a new `/misc` router (`GET /misc`, `GET /misc/{category}`, `GET /misc/{category}/{name}`), backed by the service's `/v1/misc` and a last-known-good copy. |
| App | The item detail header uses the catalog `sprite`. Ribbon chips use `/misc/ribbon` instead of building PokeSprite URLs. |

---

## 1. Background

The sprite service from #244 covers Pokémon only and left items for later (§"Out of scope: item, type and ribbon images (the same service can take them later as new sources)"). #360 made the backend the only place sprite URLs come from ("never build or override a sprite URL on the client"). Two places still break that rule:

- the item detail screen reads PokéAPI's URL itself;
- `lib/features/teams/data/ribbon_catalog.dart` builds PokeSprite `master` URLs for 83 ribbons.

---

## 2. Research Findings

### 2.1 Where item and misc images come from today

| Consumer | File | URL source |
|---|---|---|
| Items list (list and grid) | `lib/features/items/presentation/items_screen.dart:249,295` | `BackendItemEntry.sprite` (backend catalog) |
| Item detail header | `lib/features/items/presentation/item_detail_screen.dart:144` | `ItemEntry.spriteUrl`, **PokéAPI directly** (`lib/services/pokeapi/models/item_entry.dart:52`) |
| Team detail slot card | `lib/features/teams/presentation/team_detail_screen.dart:1135` | catalog `sprite` |
| Slot config held item | `lib/features/teams/presentation/slot_config_screen.dart:3649` | catalog `sprite` |
| Offline catalog | `lib/services/catalog/catalog_offline_merge.dart:406` | PokéAPI's `sprites.default` (fallback when the backend is unreachable) |
| Ribbon chips (slot config) | `slot_config_screen.dart:2946,3001` via `ribbon_catalog.dart` | **Built on the client:** `pokesprite/master/misc/ribbon/<spriteName>.png`. 83 ribbons, 13 with no `spriteName` (Count, Once in a Day…), which show a fallback icon |

Showdown supplies item **data** (name, gen, flags), never images. No marks, type icons or other misc art is shown in the app yet. Type badges are text and colour (`lib/shared/widgets/type_badge.dart`).

Backend: `CatalogService._merge_item` (`backend/app/services/catalog_service.py:422`) sets `sprite = pokeapi_data["sprites"]["default"]`. The value is cached in `catalog_cache` and returned unchanged by `GET /items` and `GET /items/{id_or_name}`.

### 2.2 What the catalog serves (measured on the local backend, 2,150 items)

- **2,135 have a sprite. All of them are PokéAPI root-folder files.**
- **1,856** use `<name>.png`.
- **279** use another file name:

  | Group | Count | Today's file |
  |---|---|---|
  | TMs, HMs | 238 | **every** TM → `tm-normal.png`, every HM → `hm-normal.png` (PokéAPI's API does this, not the move's type: checked against `machines.csv`, only 44 of 338 would match a type-coloured disc). Each TM also has its own `tm01.png` (a 160 px teal disc) that the API doesn't use. TRs use their own `tr00.png`–`tr99.png`. |
  | Z-Crystals | 35 | `<name>--held.png` (PokéAPI has separate `--held` and `--bag` items; the catalog strips the suffix) |
  | Variants | 6 | `bike--green`, `contest-costume--jacket`, `leaf-letter--pikachu`, `n-lunarizer--merge`, `n-solarizer--merge`, `reins-of-unity--merge` |

- **15 have no sprite.** All are Showdown-only battle items with no PokéAPI entry:

  | Item | Same item under another name (verify on Bulbapedia when implementing) |
  |---|---|
  | `leek` | `stick` (renamed in Gen 8; both are in the catalog) |
  | `pretty-feather` | `pretty-wing` |
  | `berry`, `bitter-berry`, `burnt-berry`, `gold-berry`, `ice-berry`, `mint-berry`, `miracle-berry`, `mystery-berry`, `prz-cure-berry`, `psn-cure-berry` | Gen 2 names of Oran, Persim, Aspear, Sitrus, Rawst, Chesto, Lum, Leppa, Cheri, Pecha (by effect: Burnt Berry cured freeze, Ice Berry cured a burn; checked against Showdown's `data/text/items.ts` in #416) |
  | `pink-bow`, `polkadot-bow` | Gen 2 only (Silk Scarf took over the effect in Gen 3) |
  | `mail` | Gen 2 generic mail |

### 2.3 Item sources

| Source | Folder | Files | Size | Naming | Notes |
|---|---|---|---|---|---|
| msikma/pokesprite (pinned `c5aaa61`, already a source) | `items/<category>/<name>.png` | 1,074 | 1.2 MB incl. outline | `ball/master`, `hold-item/leftovers`, `z-crystals/normalium-z--held`, `-gen3`/`-gen4`/`-gen7` variants | One consistent 32×32 Gen 8 style. `data/item-map.json` maps 904 files by **Gen 8 game index** (`item_0001` → `ball/master`). PokéAPI's `item_game_indices.csv` (generation 8) turns that into the item identifier: 904/904 resolve, 828 agree with the file name. The rest are TM/HM/TR discs (`tm/dark`), which are coloured by type, not per item, so they must not be mapped. 190 files aren't in the map (game variants like `nanab-gen7`, `acro-bike-gen3`). Their names resolve with the category rules in §4.2. **About 940 catalog items** get a PokeSprite file (861 through the map, the rest through name rules; estimated from the upstream tree). |
| | `items-outline/` | 1,074 | | same | The same icons with a white outline (style `outline`) |
| | `icons/` | 3,442 | | | PokeSprite's legacy Gen 7 set (items and Pokémon). **Not imported:** `items/` replaces it |
| PokeAPI/sprites | `sprites/items/` root | 2,258 | 16 MB for the whole folder | PokéAPI item identifier, plus 36 extras (`tm-<type>`, `hm-<type>`, colour variants like `bicycle-yellow`, `xtransceiver-red`, `unknown`, `data-card`) | Mixed styles: 30×30 Gen 3–7 pixel icons and 160×160 Scarlet/Violet renders. Every PokéAPI item (2,223) has a file. Some groups share one image on purpose: SV materials (222 files, one bag), picnic items (79, one basket), Dynamax Crystals (300), Conquest data cards (34). These are the games' own icons, not placeholders. |
| | `gen3/`, `gen5/`, `gen8/`, `gen9/` | 5, 583, 8, 56 | | identifier | `gen9/` has the Legends Z-A Mega Stones and SV items |
| | `dream-world/`, `berries/`, `underground/` | 336, 64, 85 | | identifier (`underground/` has rotations: `claw-fossil-90`) | Dream World art; Sinnoh Underground |
| Showdown | `itemicons/` | 581 | | old spellings (`blackglasses`, `parlyz-heal`) | The same art as PokéAPI's `gen5/`. **Not imported.** Showdown's newer items exist only in `itemicons-sheet.png`, a sprite sheet. Cutting it up would mean keeping Showdown's item numbers in sync, which isn't worth it while PokéAPI has a file for every item. |
| bamq, koenig | | 0 | | | No item art |

**What the PokeSprite-first default changes:** about 940 items switch from PokéAPI's image to PokeSprite's 32 px icon. For most older items that's a restyle of the same pixel icon. Items PokeSprite doesn't have (mostly Scarlet/Violet and Legends Z-A items, TMs) keep PokéAPI's 160 px render or generic disc, so the list stays mixed for newer items. The Task 7 report lists every change.

### 2.4 Misc sources

PokeSprite's `misc/` (361 files) is described by `data/misc.json`: per entry, English and Japanese names, often a description and origin generation, and its files per **variant** (the game style it comes from).

| Category (`misc.json` key) | Entries | Files | Variants (entries per variant) | Extra data |
|---|---|---|---|---|
| `ribbon` | 112 | 162 | gen-3 32, gen-4 48, gen-5 9, gen-6 16, gen-7 4, gen-8 53 | description; some have extra versions (`battle-memory-ribbon-gold`) |
| `mark` | 45 | 45 | gen-8 | `id`, title ("the Peckish"), description |
| `origin-marks` | 8 | 16 | home, legends-arceus | Game Boy, GO, Let's Go, Galar, Hisui, pentagon, clover, Sinnoh Gen 8 |
| `special-attribute` | 8 | 11 | gen-4, gen-6, gen-7, gen-8, legends-arceus | Shiny Leaf, Leaf Crown, Mega Evolution sigil, Gigantamax icon, Alpha icon, Move Mastery…; some with a `--shadow` version |
| `types` | 18 | 54 | go, masters, gen-8 | type icons |
| `type-logos` | 18 | 36 | gen-8, legends-arceus | colours per variant |
| `body-style` | 14 | 28 | gen-6, gen-8 | |
| `seals` | 3 | 9 | home, gen-8, gen-4 | the physical, special and status move icons |

None of these have a PokéAPI resource, so `misc.json` is the key list. Neither PokéAPI nor Showdown has a second copy of most of them. Showdown has `types/`, which may come later as a fallback for type icons. A gap (the 13 ribbons with no image in the app) is filled with custom art.

### 2.5 Item keys

- PokéAPI's `items.csv` has 2,223 identifiers. With `--held`/`--bag` (and the other `--variant` items) stripped the way the catalog strips them, that's **2,162 item keys**, the same names the backend sends.
- The 15 Showdown-only items need keys too (§2.2). They come from `shared/ps_data/items.json` through the catalog's `_ps_slug`. The service then knows every name the catalog can send.
- **No item key equals a Pokémon or form name today.** Items still get their own namespace, so a future clash can't mix up files or pins.

### 2.6 How tied the service is to Pokémon

Everything is keyed to `pokemon_key`: the `asset_key`, `manual_key`, `pref_rule` and `pref_pin` tables (`sprites/app/index/db.py`), `Chooser` (16 fixed `FIELDS`, species, aliases, Totems), the lookup API (`/v1/pokemon/...`, `/v1/resolve`), the admin API and every admin page. The importers, revisions, `asset` table, custom art pipeline, jobs, notifications and logging are already type-neutral.

---

## 3. Investigation Questions Answered

| Question | Answer |
|---|---|
| Which upstream sources have item art? | PokeSprite (1,074 × 2 styles) and PokéAPI (2,258 + 1,137 in subfolders). Showdown's folder is a copy of PokéAPI `gen5/`; bamq and koenig have none. |
| Which is the default? | PokeSprite, then PokéAPI (decided). About 940 items change to PokeSprite's icon; the rest keep today's image. A report (Task 7) lists every change before the backend switches. |
| What about items with no image today? | Two are renames of items that have art (`leek` → `stick`, `pretty-feather` → `pretty-wing`). The 10 Gen 2 berries are earlier names of modern berries. These 12 get **aliases**, like Pokémon default-form aliases (#390). `pink-bow`, `polkadot-bow` and `mail` stay empty until someone uploads custom art. |
| Per-gen item icons? | No (decided). Gen folders are indexed with their `gen` tag for pinning and browsing only. |
| What counts as misc? | Every category in PokeSprite's `misc.json` (§2.4). They are separate from items: their own keys, rules, lookup routes and backend controller. |
| Who serves misc names and descriptions? | The sprite service, from `misc.json`. The backend passes them through, so the app gets name, description, origin gen and image in one call. |
| Does the backend need a cache flush on a change? | Items: no. The overlay happens per response, like `/resolved`'s sprite overlay, and the catalog cache keeps PokéAPI's URL as the fallback. Misc: the backend keeps the last good answer per category for at most 5 minutes, so a change shows up within 5 minutes. A flush hook (`DELETE /admin/cache/misc`) makes it immediate and is called by the service like the Pokémon flush. |
| What does the app change? | The item detail header reads the catalog `sprite`. Ribbon chips read `/misc/ribbon`. `ribbon_catalog.dart` keeps the ribbon IDs (stored and synced in `team_slots.ribbons`), names and categories, and swaps `spriteName` for the misc key. |

---

## 4. Design

### 4.1 Namespacing

Add a `domain` column (`'pokemon'` | `'item'` | `'misc'`, default `'pokemon'`) to `asset_key`, `manual_key`, `pref_rule` and `pref_pin`, plus two key tables. Index schema goes 5 → 6. Opening an older index sets `domain = 'pokemon'` on every existing row, so existing pins and rules are untouched.

```sql
CREATE TABLE item_key (
    key         TEXT PRIMARY KEY,   -- catalog name: 'leftovers', 'normalium-z'
    item_id     INTEGER,            -- PokéAPI id; NULL for Showdown-only items
    category    TEXT,               -- PokéAPI item category (admin list filter)
    pocket      TEXT,
    alias_of    TEXT                -- 'stick' for 'leek' (§3)
);
CREATE TABLE misc_key (
    key         TEXT PRIMARY KEY,   -- '<category>/<name>': 'ribbon/champion-ribbon', 'mark/lunchtime-mark'
    category    TEXT NOT NULL,      -- 'ribbon', 'mark', 'origin-mark', 'special-attribute', 'type', 'type-logo', 'body-style', 'seal'
    name        TEXT NOT NULL,      -- English name
    data        TEXT NOT NULL       -- the misc.json entry as JSON (description, origin_gen, title, id, colours…)
);
```

Category names are singular in keys and URLs (`origin-mark`, `type`, `type-logo`, `seal`), mapped from `misc.json`'s keys. `<name>` is the entry's file name with its variant suffix removed (`body-style/head-gen6.png` → `body-style/head`). Where one entry has differently named files, the first variant's file name is used.

`pokeapi-data` adds `items.csv`, `item_categories.csv`, `item_pockets.csv` and `item_game_indices.csv` (about 150 KB). The service image also copies `shared/ps_data/items.json` (for the Showdown-only keys).

### 4.2 Import and index

- **Importers:** `pokesprite` adds `items/`, `items-outline/`, `misc/`, `data/item-map.json` and `data/misc.json`. `pokeapi` adds `sprites/items/`. No new source and no Showdown change.
- **Asset kinds:** `item` and `misc`.
- **Styles:** `''` for PokeSprite `items/` and the PokéAPI root folder. `outline` for `items-outline/`. `dream-world` and `underground` for those PokéAPI folders. For misc, the `misc.json` variant (`gen-8`, `home`, `legends-arceus`, `go`, `masters`…), plus `shadow` for `--shadow` files. `gen` is set for PokéAPI's `gen3/5/8/9` folders, PokeSprite's `-genN` files and misc `gen-N` variants.
- **Matchers:** item and misc matching runs alongside the Pokémon matcher of the same source, decided by folder:
  - *PokeSprite items*: `item-map.json` game index → `item_game_indices.csv` (gen 8) → key. Without a map entry, name rules from the category: `ball/<x>` → `<x>-ball`, `berry/<x>` → `<x>-berry`, `apricorn/<x>` → `<x>-apricorn`, `-genN` → gen tag. `--held` is the plain item (style `''`); `--bag` gets style `bag`. `tm/`, `tr/` and `hm/` are known extras.
  - *PokéAPI items*: name = item key. `<key>--held` → key, style `''`. Other `<key>--<variant>` → key, style `variant`. `tm-normal`/`hm-normal` → every TM/HM key, style `generic` (one asset, many keys, like shared box icons). The other `tm-<type>` discs, `unknown`, `data-card` and `underground/<name>-90` are known extras.
  - *PokeSprite misc*: every file `misc.json` lists → its `misc_key` and variant. A file it doesn't list goes to the Unmatched queue.
  - *Custom*: `custom/items/<key>/sprite[--<label>].png` and `custom/misc/<category>/<name>/sprite[--<label>].png`. Uploads go through the same pipeline.
- **Unmatched queue:** item and misc files land in the same queue with their `domain` shown. Assign takes a key of that domain.

### 4.3 Item lookup

- One field: `sprite`. Rules use target `sprite` with scope `any` only.
- `ItemChooser`: pins, then own rules, then global rules, with the same candidate filters (`source`, `kind`, `gen`, `style`). When several files match, the one indexed under the fewest keys wins, then the first by path.
- Aliases answer like their target (`leek` → `stick`).
- **Seed** (`preferences.yaml`, `items:` section):
  ```yaml
  items:
    rules:
      sprite:
        any:
          - {source: pokesprite, style: ''}
          - {source: pokeapi, style: generic}   # TMs/HMs: the generic disc (PokeSprite's discs are per type, not per item)
          - {source: pokeapi, style: ''}
          - {source: pokeapi}                   # variant-only items: bike, contest-costume, leaf-letter, …
    pins:   # the variant PokéAPI's API shows today, where PokeSprite has none
      bike: pokeapi sprites/items/bike--green.png
      contest-costume: …--jacket.png
      leaf-letter: …--pikachu.png
      n-lunarizer: …--merge.png
      n-solarizer: …--merge.png
      reins-of-unity: …--merge.png
  ```
  Task 2 checks each pin against PokeSprite. A pin is dropped where PokeSprite has the item, so PokeSprite wins as the default says.
- **Routes:** `GET /v1/items/{key}/resolved?explain=`, `POST /v1/items/resolve` (`{"keys": [...]}` → `{"results": {key: {"sprite": url} | null}}`, up to 500), `GET /v1/items/{key}/assets`.

### 4.4 Misc lookup

- One field: `sprite`. **Targets are categories** (`ribbon`, `mark`, …), so each category has its own rule list: origin marks and type icons need different variant orders. Scope `any`.
- `MiscChooser`: same as items (pins, own rules, category rules).
- **Seed** (`misc:` section): per category, the newest full set first, then everything else from PokeSprite:

  | Category | Order |
  |---|---|
  | `ribbon` | `gen-8`, `gen-7`, `gen-6`, `gen-5`, `gen-4`, `gen-3` (each ribbon's newest art) |
  | `mark` | `gen-8` |
  | `origin-mark` | `home`, `legends-arceus` |
  | `special-attribute` | `gen-8`, `legends-arceus`, `gen-7`, `gen-6`, `gen-4`; style `shadow` never by default |
  | `type` | `gen-8`, `masters`, `go` |
  | `type-logo` | `gen-8`, `legends-arceus` |
  | `body-style` | `gen-8`, `gen-6` |
  | `seal` | `home`, `gen-8`, `gen-4` |

- **Routes** (public, read-only, like the Pokémon lookup):
  - `GET /v1/misc`: the categories, each with its entry count;
  - `GET /v1/misc/{category}`: every entry: `key`, `name`, `names` (eng/jpn), `description`, `origin_gen`, the category's extra data (mark `title` and `id`, type-logo colours), `sprite` (chosen URL) and `variants` (every variant's URL, so the app can show, say, a Legends Arceus origin mark without a rule change);
  - `GET /v1/misc/{category}/{name}`: one entry; `?explain=true` adds the rule;
  - `GET /v1/misc/{category}/{name}/assets`.

### 4.5 Admin API and UI (full parity)

| Pokémon feature | Item counterpart | Misc counterpart |
|---|---|---|
| `/admin/pokemon` list | `/admin/items`: icon, name, category and pocket filters, search, "no image" filter | `/admin/misc`: one tab per category, a grid of images with names, "no image" filter |
| `/admin/pokemon/{key}` | `/admin/items/{key}`: the `sprite` field, every file by source and style, pin/unpin, own rules, "Upload your own…" | `/admin/misc/{category}/{name}`: the same, with its `misc.json` data shown |
| Pins page | Item pins in their own section | Misc pins in their own section |
| Preferences → Defaults | An **Items** tab: options with coverage counts and a sample | A **Misc** tab: one row per category |
| Pokémon overrides | Includes items with own pins or rules | Includes misc entries |
| Custom art | Upload takes "Pokémon, item or misc" | |
| Advanced rules, YAML | The `items:` section | The `misc:` section |
| Preview changes | Before → after per item | Before → after per entry |
| Unmatched, Imports | Domain column; Assign accepts item keys | Assign accepts misc keys |
| Admin API | `/v1/admin/items/{key}/pins/sprite`, `/v1/admin/items/{key}/rules/sprite/any`, `/v1/admin/preferences/item-rules/sprite/any` | `/v1/admin/misc/{category}/{name}/pins/sprite`, `…/rules/sprite/any`, `/v1/admin/preferences/misc-rules/{category}/any` |

Cache flush: item-only changes report `skipped: items are not cached` (§3). Misc changes call the backend's `DELETE /admin/cache/misc`.

### 4.6 Backend

**Items** (catalog, existing router):

- `SpriteServiceClient.resolve_items(keys)` reuses the same batching, timeout and 30 s cooldown, and shares the down state with Pokémon. If one route is down, both are.
- `GET /items` and `GET /items/{id_or_name}` overlay `sprite` on the page they return (≤ `page_size` keys per call). A `null` result (the service has no file) keeps PokéAPI's URL. Item keys the service has never seen are logged once.
- `catalog_cache` is not changed: it keeps PokéAPI's URL as the offline and outage fallback.
- `ItemEntry.sprite`'s description changes from "PokéAPI-only" to "the sprite service's choice; PokéAPI's URL when the service is unavailable".

**Misc** (new controller, `backend/app/routers/misc.py` + `services/misc_service.py` + `schemas/misc.py`):

| Route | Returns |
|---|---|
| `GET /misc` | Categories with counts |
| `GET /misc/{category}?q=` | Every entry of the category (§4.4 shape); `q` filters by name |
| `GET /misc/{category}/{name}` | One entry; 404 for an unknown name |

- `MiscService` calls `SpriteServiceClient.misc(category)` and keeps each category's answer in memory for 5 minutes. The last good answer is also stored in `catalog_cache` (kind `misc`), so a restart while the service is down still answers.
- No answer at all (service never reached, nothing stored) → 503 with `Retry-After`, like the catalog before preload.
- `DELETE /admin/cache/misc` (`NOTIFY_UPDATE_SECRET`) drops the memory copy; the service calls it after a misc change.
- `/docs` tags and examples (#405 style); `backend/README.md`.

### 4.7 App

- `item_detail_screen.dart` header: use `catalogItemProvider(itemName)`'s `sprite`, and fall back to `ItemEntry.spriteUrl` only while the catalog entry is loading or offline.
- **Ribbons:** a `miscCategoryProvider(category)` (backend `/misc/{category}`, Hive-cached like the catalog), a `BackendMiscEntry` model, and the misc key in `RibbonInfo` instead of `spriteName`. Ribbon chips read the image from the provider by key. `_kSpriteBase` is deleted. Ribbon IDs stored in `team_slots.ribbons` don't change, so there's no migration or sync change.
- Marks, origin marks and type icons have no consumer yet. The endpoint is ready for them, and each new consumer is its own issue.

---

## 5. Risks

| Risk | Mitigation |
|---|---|
| The PokeSprite default changes images users are used to | Intended. The Task 7 report lists every item whose image changes (before → after), and the Items Defaults tab can switch back in one previewed pick. |
| Mixed sizes (32 px PokeSprite vs 160 px PokéAPI) in the item list | Only items PokeSprite lacks (mostly SV and Legends Z-A) keep 160 px art. The item tiles already fit the image in a fixed box. Custom art can fill the most visible ones. |
| `item_game_indices.csv` changes upstream and remaps PokeSprite files | PokeSprite is pinned. A remap shows up as unmatched or changed files in the next build, and a test pins a sample (`item_0001` → `master-ball`). |
| `misc.json` and the files drift | Pinned ref. Files not in `misc.json` go to the Unmatched queue, not silently away. |
| Misc names in keys change when PokeSprite renames a file | Keys are stored in `RibbonInfo`, not in user data. A rename shows as a missing key in a test that checks every `RibbonInfo` key against the fixture. |
| A schema 6 upgrade on the production index | `domain` defaults to `pokemon`. Tested by opening a schema 5 fixture, then a full rebuild. |
| More load on the sprite service | Items: one batched call per `/items` page (≤ 200 keys). Misc: at most one call per category per 5 minutes. |

---

## 6. Implementation Plan

Tasks 1–4 and 8 are sprite service only and can ship without touching the backend. Task 5 needs Tasks 2 and 7. Task 9 needs Task 8 deployed. Each task is one PR.

### Task 1: Item and misc keys and sources (index schema 6)
`pokeapi-data` CSVs, `shared/ps_data/items.json` in the image, `item_key` (with aliases) and `misc_key` tables, a `domain` column on `asset_key`/`manual_key`/`pref_rule`/`pref_pin` with the schema 5 → 6 upgrade, `pokesprite` and `pokeapi` includes, PokeSprite item and misc matchers and PokéAPI item matcher, the custom `items/` and `misc/` folders, `index coverage --items --misc`, unmatched queue by domain. Tests: matcher samples for each rule in §4.2, upgrade from schema 5, 0 unexpected unmatched on the real data.

### Task 2: Item lookup and preferences
`ItemChooser`, the `items:` section of `preferences.yaml` (rules + checked pins), YAML load and export for every domain, `GET /v1/items/{key}/resolved`, `POST /v1/items/resolve`, `GET /v1/items/{key}/assets`, `python -m app.lookup resolve --item`. OpenAPI docs and schemas (#405 style).

### Task 3: Item and misc admin API
Item and misc pins and rules, global rules for both, preview and export/import across domains, custom upload for both, assign item and misc keys in the unmatched queue, the misc cache flush call.

### Task 4: Item and misc admin UI
`/admin/items` and `/admin/misc` lists, item and misc pages, the Pins section, Defaults Items and Misc tabs, overrides, custom art upload, unmatched domain column. Covers the whole table in §4.5.

### Task 5: Backend overlays item sprites
`SpriteServiceClient.resolve_items`, overlay in `GET /items` and `GET /items/{id_or_name}`, fallback and logging, tests with a fake service (up, down, `null`, unknown key), schema description, `backend/README.md`.

### Task 6: App reads the item sprite from the backend
Item detail header uses the catalog `sprite` (§4.7). Widget test: the header shows the catalog URL, not PokéAPI's.

### Task 7: Item change report and cut-over
`scripts/capture_item_sprite_snapshot.py` (every `/items` sprite before Task 5 deploys), `python -m app.lookup snapshot --items`, which reports each item as same, changed to PokeSprite, filled (newly has an image) or lost (must be 0), with the result table in `sprites/README.md`; the production deploy (import, rebuild, verify). Can start once Task 2 is merged; must pass before Task 5 deploys.

### Task 8: Misc lookup
`MiscChooser`, the `misc:` section of `preferences.yaml` (§4.4), `GET /v1/misc`, `/v1/misc/{category}`, `/v1/misc/{category}/{name}`, `…/assets`, `python -m app.lookup resolve --misc`. OpenAPI docs and schemas.

### Task 9: Backend misc controller
`routers/misc.py`, `MiscService` (5-minute cache, `catalog_cache` last-good copy, 503 when nothing is known), `SpriteServiceClient.misc`, `DELETE /admin/cache/misc`, tests with a fake service, `/docs`, `backend/README.md`.

### Task 10: App ribbons use `/misc/ribbon`
`BackendMiscEntry`, `miscCategoryProvider` (Hive-cached), `RibbonInfo` holds the misc key, ribbon chips read the image from the provider, `_kSpriteBase` deleted. Test: every `RibbonInfo` key exists in a `/misc/ribbon` fixture, and the 13 without art still show the fallback icon.
