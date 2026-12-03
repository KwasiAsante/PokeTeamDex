# Investigation: Item Sprites in the Sprite Service

**Issue:** [#411](https://github.com/KwasiAsante/PokeTeamDex/issues/411)  
**Branch:** `investigation/item-sprites`  
**Status:** Investigation complete, ready for implementation

---

## 0. Summary

Item images are the last sprites the app still loads from upstream GitHub. The backend catalog copies PokéAPI's `sprites.default` (`raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/<file>.png`) into each item at preload. The item detail screen skips the backend and reads the same URL straight from PokéAPI. 15 battle items that only Showdown has get no image at all.

**Decision:** extend the sprite service (#244) to items. Items get their own **item key** namespace beside the Pokémon keys. Everything else is shared: import, index, preferences, admin UI. The backend overlays the service's answer on every `/items` response, the same way it does for Pokémon.

| Decision | Choice |
|---|---|
| Sources | PokéAPI `sprites/items/` (all folders) and PokeSprite `items/` + `items-outline/`. Showdown's `itemicons/` is not imported: it copies PokéAPI's `gen5/`. Custom art covers what neither has. |
| Default art | **Same images as today.** The seed reproduces PokéAPI's `sprites.default` exactly, with PokeSprite as a fallback. A style change later is an admin Defaults pick, not code. |
| Per-generation item art | **No.** One field per item (`sprite`), scopes `any` only. The gen-specific folders are indexed (tagged `gen`), so they can be pinned, but no rule picks by gen. |
| Admin UI | **Full parity** with Pokémon: list, item page with pins and own rules, Defaults tab, Custom art upload, Unmatched queue, YAML, preview. |
| Backend | `POST /v1/items/resolve` on the service. The catalog overlays `sprite` per response and keeps PokéAPI's URL when the service is down. |
| App | No new logic. The item detail header switches to the catalog item's `sprite`. Offline still falls back to PokéAPI. |

---

## 1. Background

The sprite service from #244 covers Pokémon only and and left items for later (§"Out of scope: item, type and ribbon images (the same service can take them later as new sources)"). #360 made the backend the only place sprite URLs come from ("never build or override a sprite URL on the client"). Items still break that rule: the item detail screen reads PokéAPI's URL itself, and every item image depends on PokeAPI/sprites `master`.

---

## 2. Research Findings

### 2.1 Where item images come from today

| Consumer | File | URL source |
|---|---|---|
| Items list (list and grid) | `lib/features/items/presentation/items_screen.dart:249,295` | `BackendItemEntry.sprite` (backend catalog) |
| Item detail header | `lib/features/items/presentation/item_detail_screen.dart:144` | `ItemEntry.spriteUrl`, **PokéAPI directly** (`lib/services/pokeapi/models/item_entry.dart:52`) |
| Team detail slot card | `lib/features/teams/presentation/team_detail_screen.dart:1135` | catalog `sprite` |
| Slot config held item | `lib/features/teams/presentation/slot_config_screen.dart:3649` | catalog `sprite` |
| Offline catalog | `lib/services/catalog/catalog_offline_merge.dart:406` | PokéAPI's `sprites.default` (fallback when the backend is unreachable) |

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
  | `berry`, `bitter-berry`, `burnt-berry`, `gold-berry`, `ice-berry`, `mint-berry`, `miracle-berry`, `mystery-berry`, `prz-cure-berry`, `psn-cure-berry` | Gen 2 names of Oran, Persim, Rawst, Sitrus, Aspear, Chesto, Lum, Leppa, Cheri, Pecha |
  | `pink-bow`, `polkadot-bow` | Gen 2 only (Silk Scarf took over the effect in Gen 3) |
  | `mail` | Gen 2 generic mail |

### 2.3 Sources

| Source | Folder | Files | Size | Naming | Notes |
|---|---|---|---|---|---|
| PokeAPI/sprites | `sprites/items/` root | 2,258 | 16 MB for the whole folder | PokéAPI item identifier, plus 36 extras (`tm-<type>`, `hm-<type>`, colour variants like `bicycle-yellow`, `xtransceiver-red`, `unknown`, `data-card`) | Mixed styles: 30×30 Gen 3–7 pixel icons and 160×160 Scarlet/Violet renders. Every PokéAPI item (2,223) has a file. Some groups share one image on purpose: SV materials (222 files, one bag), picnic items (79, one basket), Dynamax Crystals (300), Conquest data cards (34). These are the games' own icons, not placeholders. |
| | `gen3/`, `gen5/`, `gen8/`, `gen9/` | 5, 583, 8, 56 | | identifier | `gen9/` has the Legends Z-A Mega Stones and SV items |
| | `dream-world/`, `berries/`, `underground/` | 336, 64, 85 | | identifier (`underground/` has rotations: `claw-fossil-90`) | Dream World art; Sinnoh Underground |
| msikma/pokesprite (pinned `c5aaa61`, already a source) | `items/<category>/<name>.png` | 1,074 | 1.2 MB incl. outline | `ball/master`, `hold-item/leftovers`, `z-crystals/normalium-z--held`, `-gen3`/`-gen4`/`-gen7` variants | One consistent 32×32 Gen 8 style. `data/item-map.json` maps 904 files by **Gen 8 game index** (`item_0001` → `ball/master`). PokéAPI's `item_game_indices.csv` (generation 8) turns that into the item identifier: 904/904 resolve, 828 agree with the file name. The rest are TM/HM/TR discs (`tm/dark`), which are coloured by type, not per item, so they must not be mapped. 190 files aren't in the map (game variants like `nanab-gen7`, `acro-bike-gen3`). Their names resolve with the category rules in §4.2. |
| | `items-outline/` | 1,074 | | same | The same icons with a white outline (style `outline`) |
| Showdown | `itemicons/` | 581 | | old spellings (`blackglasses`, `parlyz-heal`) | The same art as PokéAPI's `gen5/`. **Not imported.** Showdown's newer items exist only in `itemicons-sheet.png`, a sprite sheet. Cutting it up would mean keeping Showdown's item numbers in sync, which isn't worth it while PokéAPI has a file for every item. |
| bamq, koenig | | 0 | | | No item art |

### 2.4 Keys

- PokéAPI's `items.csv` has 2,223 identifiers. With `--held`/`--bag` (and the other `--variant` items) stripped the way the catalog strips them, that's **2,162 item keys**, the same names the backend sends.
- The 15 Showdown-only items need keys too (§2.2). They come from `shared/ps_data/items.json` through the catalog's `_ps_slug`. The service then knows every name the catalog can send.
- **No item key equals a Pokémon or form name today.** Items still get their own namespace, so a future clash can't mix up files or pins.

### 2.5 How tied the service is to Pokémon

Everything is keyed to `pokemon_key`: the `asset_key`, `manual_key`, `pref_rule` and `pref_pin` tables (`sprites/app/index/db.py`), `Chooser` (16 fixed `FIELDS`, species, aliases, Totems), the lookup API (`/v1/pokemon/...`, `/v1/resolve`), the admin API and every admin page. The importers, revisions, `asset` table, custom art pipeline, jobs, notifications and logging are already type-neutral.

---

## 3. Investigation Questions Answered

| Question | Answer |
|---|---|
| Which upstream sources have item art? | PokéAPI (2,258 + 1,137 in subfolders) and PokeSprite (1,074 × 2 styles). Showdown's folder is a copy of PokéAPI `gen5/`; bamq and koenig have none. |
| Can the switch be invisible to users? | Yes. The seed reproduces all 2,135 current images: plain names, Z-Crystal `--held`, six variant pins and the generic TM/HM disc. A snapshot check like #357's proves it (Task 7). |
| What about items with no image today? | Two are renames of items that have art (`leek` → `stick`, `pretty-feather` → `pretty-wing`). The 10 Gen 2 berries are earlier names of modern berries. These 12 get **aliases**, like Pokémon default-form aliases (#390). `pink-bow`, `polkadot-bow` and `mail` stay empty until someone uploads custom art. |
| Per-gen item icons? | No (decided). Gen folders are indexed with their `gen` tag for pinning and browsing only. |
| Does the backend need a cache flush on a change? | No. The overlay happens per response, like `/resolved`'s sprite overlay. The catalog cache keeps PokéAPI's URL as the fallback. |
| What does the app change? | Only the item detail header, which reads the catalog `sprite` instead of PokéAPI's. |

---

## 4. Design

### 4.1 Namespacing

Add a `domain` column (`'pokemon'` | `'item'`, default `'pokemon'`) to `asset_key`, `manual_key`, `pref_rule` and `pref_pin`, and an `item_key` table. Index schema goes 5 → 6. Opening an older index sets `domain = 'pokemon'` on every existing row, so existing pins and rules are untouched.

```sql
CREATE TABLE item_key (
    key         TEXT PRIMARY KEY,   -- catalog name: 'leftovers', 'normalium-z'
    item_id     INTEGER,            -- PokéAPI id; NULL for Showdown-only items
    category    TEXT,               -- PokéAPI item category (admin list filter)
    pocket      TEXT,
    alias_of    TEXT                -- 'stick' for 'leek' (§3)
);
```

`pokeapi-data` adds `items.csv`, `item_categories.csv`, `item_pockets.csv` and `item_game_indices.csv` (about 150 KB). The service image also copies `shared/ps_data/items.json` (for the Showdown-only keys).

### 4.2 Import and index

- **Importers:** `pokeapi` adds `sprites/items/` to its includes. `pokesprite` adds `items/`, `items-outline/` and `data/item-map.json`. No new source and no Showdown change.
- **Asset kind:** `item`. Style: `''` for PokéAPI root and PokeSprite `items/`, `outline` for `items-outline/`, `dream-world`, `underground`, and the `--variant` or `-genN` suffix where there is one (`held`, `bag`, `green`). `gen` is set for PokéAPI's `gen3/5/8/9` folders and PokeSprite's `-genN` files.
- **Matchers:** item matching runs alongside the Pokémon matcher of the same source, decided by folder:
  - *PokéAPI*: name = item key. `<key>--<variant>` → key, style `variant`. `tm-normal`/`hm-normal` → every TM/HM key, style `generic` (one asset, many keys, like shared box icons). The other `tm-<type>` discs, `unknown` and `data-card` are known extras. `underground/<name>-90` is a known extra.
  - *PokeSprite*: `item-map.json` game index → `item_game_indices.csv` (gen 8) → key. Without a map entry, name rules from the category: `ball/<x>` → `<x>-ball`, `berry/<x>` → `<x>-berry`, `apricorn/<x>` → `<x>-apricorn`, `-genN` → gen tag. `tm/`, `tr/` and `hm/` are known extras.
  - *Custom*: `custom/items/<key>/sprite[--<label>].png`. Upload goes through the same pipeline.
- **Unmatched queue:** item files land in the same queue with `domain` shown. Assign takes an item key.

### 4.3 Lookup

- One field: `sprite`. Rules use target `sprite` with scope `any` only.
- `ItemChooser`: pins, then own rules, then global rules, the same candidate filters (`source`, `kind`, `gen`, `style`, `distinct` not needed). When several files match, the one indexed under the fewest keys wins, so the generic disc loses to a TM's own file once a rule asks for it.
- Aliases answer like their target (`leek` → `stick`).
- **Seed** (`preferences.yaml`, `items:` section), matching today:
  ```yaml
  items:
    rules:
      sprite:
        any:
          - {source: pokeapi, style: generic}   # TMs/HMs: the generic disc, as PokéAPI's API gives today
          - {source: pokeapi, style: ''}
          - {source: pokeapi, style: held}      # Z-Crystals
          - {source: pokesprite, style: ''}
    pins:   # PokéAPI's API picks one variant for these
      bike: pokeapi sprites/items/bike--green.png
      contest-costume: …--jacket.png
      leaf-letter: …--pikachu.png
      n-lunarizer: …--merge.png
      n-solarizer: …--merge.png
      reins-of-unity: …--merge.png
  ```
  The generic disc rule is first because only TM/HM keys have a `generic` file, so it changes nothing else.
- **Routes:** `GET /v1/items/{key}/resolved?explain=`, `POST /v1/items/resolve` (`{"keys": [...]}` → `{"results": {key: {"sprite": url} | null}}`, up to 500), `GET /v1/items/{key}/assets`.

### 4.4 Admin API and UI (full parity)

| Pokémon feature | Item counterpart |
|---|---|
| `/admin/pokemon` list (gen, game, type, sort) | `/admin/items`: icon, name, category and pocket filters, search, "no image" filter |
| `/admin/pokemon/{key}` (fields, candidates by source, pin, own rules) | `/admin/items/{key}`: the one `sprite` field, every file grouped by source and style, pin/unpin, own rules, "Upload your own…" |
| Pins page | Lists item pins too, in their own section |
| Preferences → Defaults | An **Items** tab: the `sprite` field, its options with coverage counts and a sample |
| Pokémon overrides | Includes items with own pins or rules |
| Custom art | Upload takes "Pokémon or item". Items have the `sprite` kind only |
| Advanced rules, YAML | The `items:` section |
| Preview changes | Covers item rules and pins (before → after per item) |
| Unmatched, Imports | A domain column. Assign accepts item keys |
| Admin API | `/v1/admin/items/{key}/pins/sprite`, `/v1/admin/items/{key}/rules/sprite/any`, `/v1/admin/preferences/item-rules/sprite/any`. Preview, export and import cover both domains |

An item change needs no backend cache flush (§3), so `cache_flush` reports `skipped: items are not cached` for item-only changes.

### 4.5 Backend

- `SpriteServiceClient.resolve_items(keys)` reuses the same batching, timeout and 30 s cooldown, and shares the down state with Pokémon. If one route is down, both are.
- `GET /items` and `GET /items/{id_or_name}` overlay `sprite` on the page they return (≤ `page_size` keys per call). A `null` result (the service has no file) keeps PokéAPI's URL. Item keys the service has never seen are logged once.
- `catalog_cache` is not changed: it keeps PokéAPI's URL as the offline and outage fallback.
- `ItemEntry.sprite`'s description changes from "PokéAPI-only" to "the sprite service's choice; PokéAPI's URL when the service is unavailable".

### 4.6 App

- `item_detail_screen.dart` header: use `catalogItemProvider(itemName)`'s `sprite`, and fall back to `ItemEntry.spriteUrl` only while the catalog entry is loading or offline.
- No other change. The list, team detail and slot config already read the catalog `sprite`.

---

## 5. Risks

| Risk | Mitigation |
|---|---|
| A seed mistake changes item images in the app | Snapshot check (Task 7): capture every `/items` sprite URL before the switch and compare it with the chooser. Acceptance = 0 differences except the 12 newly filled aliases. |
| Mixed sizes (30 px vs 160 px) look uneven in the item list | That's today's behaviour and stays so for now. With full parity, an Items-tab pick of PokeSprite (consistent 32 px) is a one-click change, previewed first. |
| `item_game_indices.csv` changes upstream and remaps PokeSprite files | PokeSprite is pinned. A remap shows up as unmatched or changed files in the next build, and a test pins a sample (`item_0001` → `master-ball`). |
| A schema 6 upgrade on the production index | `domain` defaults to `pokemon`. Tested by opening a schema 5 fixture, then a full rebuild. |
| More load on the sprite service from item lists | One batched call per `/items` page (≤ 200 keys), cheaper than the Pokémon `/forms` overlay. |

---

## 6. Implementation Plan

Tasks 1–4 are sprite service only and can ship without touching the backend. Task 5 needs Task 3 deployed. Each task is one PR.

### Task 1: Item keys and item sources (index schema 6)
`pokeapi-data` CSVs, `shared/ps_data/items.json` in the image, `item_key` table with aliases, `domain` column on `asset_key`/`manual_key`/`pref_rule`/`pref_pin` with the schema 5 → 6 upgrade, `pokeapi` and `pokesprite` includes, PokéAPI and PokeSprite item matchers, the custom `items/` folder, `index coverage --items`, unmatched queue by domain. Tests: matcher samples for each rule in §4.2, upgrade from schema 5, 0 unexpected unmatched on the real data.

### Task 2: Item lookup and preferences
`ItemChooser`, the `items:` section in `preferences.yaml` (rules + six pins), YAML load and export for both domains, `GET /v1/items/{key}/resolved`, `POST /v1/items/resolve`, `GET /v1/items/{key}/assets`, `python -m app.lookup resolve --item`. OpenAPI docs and schemas (#405 style).

### Task 3: Item admin API
Item pins and rules, global item rules, preview and export/import across domains, custom upload for items, assign item keys in the unmatched queue.

### Task 4: Item admin UI
`/admin/items` list, item page, Pins section, Defaults Items tab, overrides, custom art upload, unmatched domain column. Covers the whole table in §4.4.

### Task 5: Backend overlays item sprites
`SpriteServiceClient.resolve_items`, overlay in `GET /items` and `GET /items/{id_or_name}`, fallback and logging, tests with a fake service (up, down, `null`, unknown key), schema description, `backend/README.md`.

### Task 6: App reads the item sprite from the backend
Item detail header uses the catalog `sprite` (§4.6). Widget test: the header shows the catalog URL, not PokéAPI's.

### Task 7: Snapshot check and cut-over
`scripts/capture_item_sprite_snapshot.py` (every `/items` sprite before Task 5 deploys), `python -m app.lookup snapshot --items`, the result table in `sprites/README.md`, the production deploy (import, rebuild, verify). Can start once Task 2 is merged; must pass before Task 5 deploys.
