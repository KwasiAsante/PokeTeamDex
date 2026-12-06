# Investigation: TMs, HMs and TRs (Machine Data, Type Discs and the Item Catalog)

**Issue:** [#467](https://github.com/KwasiAsante/PokeTeamDex/issues/467)  
**Branch:** `investigation/machine-items`  
**Status:** Investigation complete, ready for implementation

---

## 0. Summary

The backend item catalog (`/items`) knows nothing about machines:
- Every TM and HM is `gen: 1` with a `display_name` like `Tm02`.
- They all show the generic `tm-normal.png` / `hm-normal.png` disc.
- No item has move, type or game data.

TRs look right only because Showdown lists them as items. The cause is wider than machines: PokéAPI items have no `generation` field, and the catalog takes gen only from Showdown, so **all 1,595 items Showdown doesn't have get gen 1** (Ability Patch and Tera Orb included).

The app makes one PokéAPI `/machine` call per row on two screens (item detail and move detail). It keeps one field each time and nothing else in the stack uses machine data.

**Decision:**
- A script builds `shared/machines.json` from four PokéAPI CSVs.
- The backend catalog gives each machine item a per-game `machines` list (game, gen, number, move, type, sprite) and fixes `gen` and `display_name` for every item.
- The sprite service picks a PokeSprite type disc per item and game, pinnable like a Pokémon form.
- The app stops calling `/machine`.

| Decision | Choice |
|---|---|
| Scope | Machine data for TMs/HMs/TRs, plus `gen` (and `display_name`) for **all** items |
| Item gen | Showdown `gen` → earliest game with a machine for the item → lowest PokéAPI `game_indices` gen → 1 |
| Display name | Showdown `name` → PokéAPI `names[en]` → title-cased slug |
| Machine data source | `scripts/sync_machines.py` → `shared/machines.json` from PokéAPI CSVs at a pinned revision. No runtime `/machine` calls. |
| Catalog shape | One entry per item (338 machine items), each with `machines: [{version_group, gen, number, move, type, sprite}]` |
| Default disc (list row, header) | The disc from the **newest game** (`version_groups.order`) that has the number: TM02 → Legends Z-A Dragon Claw (Dragon) |
| Disc art | PokeSprite's per-type discs (TM and TR in 18 types, HM in 4) |
| Pins | Per item + version group, plus one for the item's default |
| Type | The move's type **in that game** (`move_changelog.csv`); `???` falls back to the generic disc |
| `is_battle_relevant` | Unchanged. Its meaning ("has a Showdown entry") is documented in §2.2 |

---

## 1. Background

This issue came out of #417 (part of #411). #411 gave items sprites from the sprite service and deliberately left TMs and HMs on the generic disc: per-type discs "are coloured by type, not per item, so they must not be mapped" (`docs/investigation/411-item-sprites.md:82`). #411 and its tasks (#420, #421, #422) are all closed, so they don't constrain the order of the tasks below.

On top of the issue's questions, this investigation also answers:
- How did we get the data for the TMs?
- Why didn't we use PokéAPI's `/machine` endpoint?
- Do PokéAPI's `/machine` and `/item` endpoints give enough to know the gen and type of each TM?
- How does each data source catalog TMs?

Data in this document was measured on 2026-12-06 against PokéAPI `master` (`5787c890a4d0`, 2026-12-03), Showdown `master`, PokeSprite `master` and the local backend (`localhost:8009`).

---

## 2. Research Findings

### 2.1 How the catalog gets item data today

The catalog is built in memory at startup and cached in Postgres (`catalog_cache`, 7-day TTL; `backend/app/services/catalog_service.py:736-786`). No seed script is involved.

1. `_preload_kind` enumerates every item from PokéAPI REST (`GET /item?limit=100000`, `catalog_service.py:316-326`) and fetches each item's detail, 20 at a time (`:328-336`).
2. For each item it strips `--held` / `--bag`, builds a Showdown id (letters and digits only) and looks it up in `shared/ps_data/items.json`. That file holds Showdown's 580 battle items, written by `scripts/sync_ps_data.py` (`transform_items`, `:320-338`).
3. If Showdown has no entry, a placeholder stands in (`catalog_service.py:284-287`, again in `_get_entry` at `:639`):
   ```python
   raw = ps_dict.get(ps_id, {
       "name": canonical_name.replace("-", " ").title(),
       "gen": 1,
   })
   ```
4. `_merge_item` (`:427-463`) takes `display_name` and `gen` from `raw`. `id`, `category`, `fling_power` and the effects come from PokéAPI. The `is_*` flags come from Showdown, and `is_battle_relevant` is `ps_id in self._items_ps` (`:460`).
5. Showdown-only items with no PokéAPI page are added afterwards (`:295-301`). The sprite service then overlays `sprite` on each response (`with_item_sprites`, `:595-610`).

History:
- The catalog started Showdown-first (`a7131e2`).
- `0f79a57` took move and ability gen from PokéAPI and noted "Items are unaffected — no PokéAPI generation field exists for items, but their PS gen field is already correct".
- `96d9fd4` (#298) flipped the catalog to PokéAPI-first enumeration and added the placeholder above. Its message discusses only Potion, consumables and Z-crystal sprites. Nothing considered gen for items Showdown lacks.

The Flutter offline fallback (`lib/services/catalog/catalog_offline_merge.dart`) mirrors the same merge.

### 2.2 The same items in every source

| Item | PokéAPI `/item` | Showdown `items.json` | Backend `/items` today |
|---|---|---|---|
| `leftovers` | "Leftovers", **no `generation` field**, `game_indices` gens 2–9 | `{"name":"Leftovers","gen":2}` | Leftovers, gen 2 ✅, battle-relevant |
| `potion` | "Potion", `game_indices` gens 1–9 | none | Potion, gen 1 (placeholder, right by chance) |
| `ability-patch` | "Ability Patch", `game_indices` gens 8–9 | none | Ability Patch, **gen 1** ❌ |
| `tera-orb` | "Tera Orb", `game_indices` gen 9 | none | Tera Orb, **gen 1** ❌ |
| `tm02` | "TM02", `game_indices` gens 1–9, **26 machines** | none | **Tm02**, **gen 1**, `tm-normal.png` ❌ |
| `tr01` | "TR01", `game_indices` gens 8–9, 1 machine | `{"name":"TR01","gen":8}` | TR01, gen 8 ✅, battle-relevant |
| `hm01` | "HM01", `game_indices` gens 1–9, 18 machines | none | **Hm01**, **gen 1**, `hm-normal.png` ❌ |

- **No PokéAPI item has a `generation` field.** Moves and species do; items don't. The only hint is `game_indices`: one row per generation whose game data contains the item.
  - It is per **generation**, not per game. It can't tell Scarlet/Violet from Legends Z-A.
  - It also over-reports: TR01 is listed for gen 9 and HM01 for gens 8–9.
- **The lowest `game_indices` gen is a good introduction gen.** For the 554 items in both sources it agrees with Showdown on 536. The 18 that differ are a difference in meaning, not errors: Showdown counts the gen an item became usable in battle.
  - Fossils (Helix, Dome, Old Amber): gen 1 key items, gen 3 in Showdown.
  - Red and Blue Orb: gen 3 key items, gen 6 when they became held items.
  - Cheri Berry and the other gen 2 berries: renamed in gen 3, gen 3 in Showdown.
  - Silk Scarf, Park Ball and Sport Ball.
- **Known `game_indices` errors:** glitch items make TM51–55 look gen 1 (really gen 4) and HM08 gen 2 (really gen 3). Scroll of Darkness is listed only for gen 9, but it is from gen 8 (The Isle of Armor). For machines, the machine data gives a better gen than `game_indices` (§2.4).
- **1,595 PokéAPI items** (data cards excluded) have no Showdown entry and get gen 1. Their real first gens per `game_indices`:

  | Gen | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | none |
  |---|---|---|---|---|---|---|---|---|---|---|
  | Items | 117 | 43 | 67 | 95 | 86 | 67 | 174 | 412 | 532 | 2 |

- **`display_name`:** PokéAPI's `names[en]` is correct for all of these, but the catalog uses Showdown's name or the title-cased slug. Title-casing happens to work for "Potion" and "Ability Patch". It visibly breaks the capitalised TM and HM names (`Tm02`, `Hm01`).
- **`is_battle_relevant`** means "has a Showdown entry". That makes all 100 TRs battle-relevant and every TM not. Showdown lists TRs as items, each with a Fling power, but not TMs or HMs. This task keeps the field's meaning.

### 2.3 Why `/machine` was never used

- **The backend never considered it.** The catalog was built from Showdown first, and Showdown has no machine items apart from TRs. The PokéAPI-first switch added items without touching gen or machine data. No code in `backend/`, `scripts/`, `sprites/` or `shared/` reads `/machine`, `machines.csv`, `move_changelog.csv` or the `machines` field. Every "machine" hit there is the learn-method string.
- **#411 used `machines.csv` once**, to show that type-coloured discs can't be per-item (`411-item-sprites.md:64`: "only 44 of 338 would match a type-coloured disc").
- **Only the app calls `/machine`**, straight to PokéAPI, one request per row:

  | Screen | Function | Cache key | Keeps |
  |---|---|---|---|
  | Item detail "Move Taught" | `fetchMachineMove` (`lib/services/pokeapi/poke_api_repository.dart:790-805`) via `_moveMachineProvider` (`item_detail_screen.dart:355-362`) | `machine_move_{id}` | `move.name` |
  | Move detail "TM / HM / TR" | `fetchMachineByUrl` (`poke_api_repository.dart:656-679`) via `machineProvider` (`moves_provider.dart:154-160`) | `machine_{id}` | `item.name`, `item.url` |

  - Both fetch the same resource and keep a 7-day Hive TTL. `tm01` alone is 25 requests.
  - The machine's version group comes from the parent `/item` or `/move` response.
  - Neither path has tests.

### 2.4 Can `/item` and `/machine` give the gen and type of each TM?

Only by chaining four endpoints:

```
/item/tm02            → names, game_indices, machines[] = {machine url, version_group}   (no gen, move or type)
/machine/{id}         → {id, item, move, version_group}                                  (no machine number, no type)
/version-group/{name} → generation                                                       (gen of the game)
/move/{name}          → type (current) + past_values[].type (older types)               (type)
```

Live `/machine/1`: `{"id":1, "item":{"name":"tm00"}, "version_group":{"name":"sword-shield"}, "move":{"name":"mega-punch"}}`.

- **Gen:** the lowest gen among the item's machines' version groups. That's one extra call per version group, but the list is small and stable.
- **Type:** one `/machine` call per row, then one `/move` call per row. For all 338 items, that's about 2,500 machine calls plus the moves.
- **Number:** not exposed by REST. It comes from the item name (`tm02` → TM02).

PokéAPI's CSVs hold the same data in four files:

| CSV | Gives |
|---|---|
| `machines.csv` (2,508 rows) | `machine_number, version_group_id, item_id, move_id` |
| `version_groups.csv` | version group → `generation_id`, release `order` |
| `moves.csv` | move → current `type_id` |
| `move_changelog.csv` | a move's older type, per version group where it changed |

`items.csv` is also needed to turn item ids into names. The machine data dates back to PokéAPI's first commit (veekun, 2014). Newer games keep being added: BDSP and TMs 172–229 in 2024, and Legends Z-A and Mega Dimension since then.

### 2.5 What the machine data says

- **338 machine items:** 230 TMs (`tm00` from Sword/Shield included), 100 TRs and 8 HMs. Every item in category `all-machines` has machine rows.
- **28 version groups have machines:**

  | Version group | Rows | Version group | Rows |
  |---|---|---|---|
  | `red-blue`, `yellow` | 55 each | `black-white`, `black-2-white-2` | 101 each |
  | `red-green-japan`, `blue-japan` | 55 each | `x-y` | 105 |
  | `gold-silver`, `crystal` | 57 each | `omega-ruby-alpha-sapphire` | 107 |
  | `ruby-sapphire`, `emerald` | 58 each | `sun-moon`, `ultra-sun-ultra-moon` | 100 each |
  | `firered-leafgreen` | 58 | `lets-go-pikachu-lets-go-eevee` | 60 |
  | `colosseum`, `xd` | 58 each | `sword-shield` (100 TMs + 100 TRs) | 200 |
  | `diamond-pearl`, `platinum` | 100 each | `brilliant-diamond-shining-pearl` | 100 |
  | `heartgold-soulsilver` | 100 | `scarlet-violet` | 229 |
  | `legends-za` | 160 | `the-teal-mask` | 35 |
  | `mega-dimension` | 53 | `the-indigo-disk` | 133 |

  `champions` has none.
- **`machine_number` is internal, not the TM's label.** HMs are numbered 101+ and Sword/Shield TRs 100–199, so the label has to come from the item name. No version group has two items on one number.
- **First gen per machine item:**

  | Gen | 1 | 2 | 3 | 4 | 5 | 6 | 8 | 9 |
  |---|---|---|---|---|---|---|---|---|
  | Items | 55 | 2 | 1 | 42 | 3 | 5 | 101 | 129 |

- **159 of the 338 items change type between games.** TM01 is Mega Punch (Normal) in Red/Blue, DynamicPunch (Fighting) in Gen 2, Focus Punch (Fighting) in Gens 3–4 and BDSP, Hone Claws (Dark) in Gens 5–6, Work Up (Normal) in Gen 7, Mega Kick (Normal) in Sword/Shield, Take Down (Normal) in Scarlet/Violet and Headbutt (Normal) in Legends Z-A.
- **Using the type at the time instead of the current type changes only two rows:** TM03 Curse in Gold/Silver and Crystal, where Curse was `???` before Black/White. `move_changelog.csv` has older types for 8 moves (Karate Chop, Gust, Sand Attack and Bite were Normal before Gen 2; Sweet Kiss, Charm and Moonlight were Normal before Gen 6; Curse was `???`). Only Curse was a TM while its type was different.
- **Learnsets can show the TM number.** All 389,115 `machine` rows in `pokemon_moves.csv` join on (version group, move) to exactly one machine item, with no misses and no duplicates. So "learns by TM" can become "TM24" per game.
- **The newest game per item** (by `version_groups.order`), which decides the default disc:

  | Item | Newest game | Move (type) |
  |---|---|---|
  | `tm02` | `legends-za` | Dragon Claw (Dragon) |
  | `tm51` | `legends-za` | Safeguard (Normal) |
  | `tr01` | `sword-shield` | Body Slam (Normal) |
  | `tm00` | `sword-shield` | Mega Punch (Normal) |
  | `hm01` | `omega-ruby-alpha-sapphire` | Cut (Normal) |

  DLC version groups (`the-teal-mask`, `the-indigo-disk`, `mega-dimension`) sort after their base game. So an item whose newest row is in a DLC takes that row (e.g. `tm02` in `the-indigo-disk` is Charm, but `legends-za` is newer still).

### 2.6 How each source catalogs machines

| Source | Machine items | Move / type | Game | Art |
|---|---|---|---|---|
| **PokéAPI REST** | One item per number (`tm02`), category `all-machines` | `/machine` → move; type via `/move` | One machine per version group | API `sprites.default` is the generic disc for TMs/HMs and `trNN.png` for TRs |
| **PokéAPI CSVs** | `items.csv` | `machines.csv` + `moves.csv` + `move_changelog.csv` | `machines.version_group_id` | none |
| **Showdown** | Only `tr00`–`tr99` (`name`, `gen: 8`, `fling`, `isNonstandard: "Past"`), with no move | Learnsets mark machine moves as `9M` (gen + "machine"), with no number and no game | gen only | no item images |
| **PokeSprite** | none | none | none | `items/tm/<type>.png` and `items/tr/<type>.png` in all 18 types, `items/hm/<type>.png` in fighting, flying, normal and water. This covers every type an HM move has. |
| **PokéAPI sprites repo** | none | none | none | `tm-<type>` (18, Fairy included), `hm-<type>` (4), a `gen5/` set (17 types), and per-number `tmNN` (230), `trNN` (100), `hmNN` (8) |

PokéAPI's per-number files were added on 2026-10-17 in PokeAPI/sprites#296 ("icons … from the switch games"). They mix two games' art:
- `tm02` and `tm03` are coloured Dragon and Psychic, Legends Z-A's types (Scarlet/Violet has Fairy and Dark).
- `tm150` and `tm200` are the outlined Scarlet/Violet discs (Rock and Dragon).

They show one game per number, and the game isn't consistent, so they can't serve as a disc per version group.

Gens 1 and 2 had no item icons; type-coloured discs start in Gen 3. Those rows still get the type disc so every row has an image.

### 2.7 The sprite service today

- The PokeSprite discs (`items/tm|tr|hm/<type>`) and PokéAPI's `tm-<type>` / `hm-<type>` / `gen5/` discs are all **known extras**: indexed, but under no key (`sprites/app/index/item_matchers.py:112-116, 174-175`).
- Only `tm-normal` / `hm-normal` reach items. They are indexed under every `tmNN` / `hmNN` key with style `generic` and picked by the seed rule `{source: pokeapi, style: generic}` (`preferences.yaml`, `items.sprite.any[1]`). TRs fall through to `{source: pokeapi, style: ''}` → `trNN.png`.
- Item rule candidates take `source`, `kind`, `gen`, `game` and `style` (`sprites/app/lookup/prefs.py:79`). Item matchers never set `game`.
- `POST /v1/items/resolve` takes `keys` only. It has no game context, and each item has one `sprite` field.
- The service already imports PokéAPI CSVs through its `pokeapi-data` git source (`sprites/app/importers/sources.py:211-223`), but not `machines.csv`, `moves.csv` or `version_groups.csv`. It already reads `shared/ps_data/items.json` (`sprites/app/index/items.py:165-169`).

### 2.8 The app today

| Place | Today |
|---|---|
| Item list (`items_screen.dart`) | Catalog `sprite` (generic disc) and `display_name` (`Tm02`). TMs are reachable only through the "Machines" pocket chip. `BackendItemEntry` (`lib/services/catalog/catalog_models.dart:102-182`) has no machine fields. |
| Item detail header (`item_detail_screen.dart:51-53, 155-171`) | Catalog `sprite` |
| Item detail "Move Taught" (`item_detail_screen.dart:111-115, 295-352`) | One row per game: game label + move link. No type, number or disc. Each row costs a `/machine` call. |
| Move detail "TM / HM / TR" (`move_detail_screen.dart:106-110, 571-614`) | One row per game: game label + item name ("TM24"). Each row costs a `/machine` call. |
| Pokémon Moves tab (`pokemon_detail_screen.dart:998-1005`) | Machine moves grouped as "TM / HM" with no number. `MoveLearnDetail` carries the version group but no machine. |
| Team builder move picker (`slot_config_screen.dart`) | Nothing about TMs |

`_vgLabel` (`item_detail_screen.dart:580-597`) lacks labels for newer version groups (`lets-go-…`, `the-isle-of-armor`, `the-teal-mask` and others), which fall back to title-casing.

---

## 3. Investigation Questions Answered

| Question | Answer |
|---|---|
| How did we get the data for the TMs? | PokéAPI's item list and item detail, merged with Showdown's items. Showdown has no TMs or HMs, so they get a placeholder: slug-derived name and gen 1 (§2.1). TRs come out right only because Showdown has them. |
| Why didn't we use `/machine`? | It was never considered for the catalog: the catalog grew out of Showdown's battle items, and the PokéAPI-first switch didn't add machine data. Only the app calls it, once per row (§2.3). |
| Do `/item` and `/machine` give enough to know gen and type? | Not on their own. `/item` has no gen field and `/machine` has no number or type. Chaining `/item` → `/machine` → `/version-group` → `/move` (+ `past_values`) gives everything, at thousands of calls. Four CSVs give the same data offline (§2.4). |
| How do the sources catalog TMs? | §2.6 |
| Does the catalog need restructuring, not patching? | Not a rewrite. Item entries keep their shape and gain a `machines` list, and gen and name get a fallback chain. The machine data lives in its own shared file, not in the item merge. |
| Where should gen come from? | Showdown gen → earliest machine game → lowest `game_indices` gen → 1 (§2.2) |
| What should `display_name` be? | PokéAPI `names[en]` when Showdown has no entry (`TM02`). The move goes in `machines`, not the name, because it changes per game. |
| Should the backend serve machines? | Yes: with items (per game: gen, number, move, type, sprite), with moves (per game: item, number), and with learnsets (the item per machine row). The app then stops calling `/machine`. |
| Other item fields? | `category` is fine (PokéAPI's). `is_battle_relevant` means "has a Showdown entry"; kept and documented. |
| Type discs in the sprite service? | Index PokeSprite's discs under type-disc keys. Add a target per item + game, a rule that picks "this machine's type disc", and pins per item + game (§4.3). |
| Disc per game, plus a default? | Yes. The default is the newest game that has the number. |
| Current type or type at the time? | Type at the time. It only changes TM03 Curse in Gen 2 (`???` → generic disc). |
| Order relative to #411? | No constraint: #411, #420, #421 and #422 are closed. |
| Where else would machine data help? | Learnsets ("TM24" per game). The move picker and filtering items by the move taught are noted as follow-ups (§7). |

---

## 4. Design

### 4.1 `shared/machines.json`

A new script, `scripts/sync_machines.py`, follows the pattern of `scripts/sync_ps_data.py`:
- It downloads `machines`, `items`, `moves`, `version_groups` and `move_changelog` from `PokeAPI/pokeapi` at a pinned revision (with a `--ref` override).
- It writes one JSON file, which is reviewed in git.

```json
{
  "source": {"repo": "PokeAPI/pokeapi", "ref": "5787c890a4d0"},
  "version_groups": {"scarlet-violet": {"gen": 9, "order": 27}, "...": {}},
  "items": {
    "tm02": {
      "label": "TM02",
      "kind": "tm",
      "first_gen": 1,
      "default": "legends-za",
      "machines": [
        {"version_group": "red-blue", "move": "razor-wind", "type": "normal"},
        {"version_group": "scarlet-violet", "move": "charm", "type": "fairy"},
        {"version_group": "legends-za", "move": "dragon-claw", "type": "dragon"}
      ]
    }
  },
  "moves": {
    "charm": [{"version_group": "scarlet-violet", "item": "tm02"}]
  }
}
```

- **`label`:** the upper-cased item name; for HMs and SwSh TRs it is not `machine_number`.
- **`kind`:** `tm`, `hm` or `tr`.
- **`type`:** the move's type in that version group, via `move_changelog.csv`. `???` is written as `unknown`, matching PokéAPI.
- **`first_gen`:** the lowest gen among the item's rows.
- **`default`:** the row with the highest `version_groups.order`.
- **`moves`:** the reverse index, used by move detail and learnsets.

The file is about 2,500 rows. The backend and the sprite service both read it. The sprite service image already ships `shared/ps_data/items.json`.

### 4.2 Backend

- **`ItemEntry`** (`backend/app/schemas/catalog.py:42-65`) gains:
  ```python
  machine_kind: Literal["tm", "hm", "tr"] | None
  machines: list[ItemMachine]      # [] for non-machine items
  # ItemMachine: version_group, gen, label, move, type, sprite
  ```
- **`_merge_item`:**
  - `gen` = Showdown `gen` → `machines.json` `first_gen` → lowest gen in the PokéAPI item's `game_indices` (already in the detail response the preload fetches) → 1.
  - `display_name` = Showdown `name` → PokéAPI `names[en]` → title-cased slug.
  - The same fallback replaces the placeholder in `_get_entry` (`:639`).
- **Cache:** bump the catalog cache version so stored items are rebuilt with the new fields.
- **`MoveEntry`** gains `machines: [{version_group, gen, item, label}]` from the `moves` index.
- **Learnsets:** `MoveLearnDetail` (`schemas/pokemon_resolved.py:29-36`) gains `machine: str | None`, the item for a `machine` row, looked up by (version group, move) in `pokemon_resolver.py:1326-1350`. Showdown-supplement rows know only a gen, so they stay `None`.
- **Offline mirror:** `/items?gen=` now filters by real gen. `lib/services/catalog/catalog_offline_merge.dart` applies the same gen and name chain using PokéAPI's `game_indices` and `names`. It has no machine data offline (see §4.4).

### 4.3 Sprite service

- **Index:** PokeSprite's `items/tm/<type>`, `items/tr/<type>` and `items/hm/<type>` stop being known extras. They are indexed under disc keys `disc/tm/<type>`, `disc/tr/<type>` and `disc/hm/<type>`. PokéAPI's `tm-<type>`, `hm-<type>` and `gen5/` discs get the same keys with their own style, so they can be pinned. `tm-normal` / `hm-normal` keep style `generic` as the fallback disc.
- **Targets:** each machine item gets one sprite target per version group (`tm02` · `scarlet-violet`), read from `shared/machines.json`, plus its default target. Pokémon forms already use this pattern.
- **Rule:** a new item candidate, roughly `{machine_disc: true, source: pokesprite}`, resolves a target to the disc for its row's `kind` + `type`. Source and style filter as in any other rule. The seed rules, in order:
  1. PokeSprite machine disc.
  2. PokéAPI `tm-<type>` disc.
  3. Generic disc. This also covers `unknown`/`???`.
- **Pins:** per item + version group, plus one for the item default. The admin item page lists the per-game rows the way the Pokémon page lists forms.
- **Lookup:** `POST /v1/items/resolve` returns, for machine items, `{"sprite": <default>, "machines": {"<version_group>": <url>}}`. Other items are unchanged.
- **Tests and docs:** existing tests that pin today's behaviour (`sprites/tests/test_items.py:194-237`, `test_item_lookup.py:55-56`) are updated. `sprites/README.md` (items section, around 277-351) is rewritten for the disc keys and rules.

### 4.4 App

- **`BackendItemEntry` and the backend move model** gain `machineKind` and `machines`.
- **Item detail "Move Taught":** one row per game, showing the disc, game label, `TM02`, move link and type badge, all from the catalog entry. No `/machine` calls.
- **Move detail "TM / HM / TR":** rows from the backend move's `machines`, each with its disc.
- **Item list and detail header:** the default disc arrives through the existing `sprite` field, so no change is needed. `display_name` becomes `TM02`.
- **Moves tab:** a `machine` row with `machine` set shows the label ("TM24") next to the move for the selected game.
- **Cleanup:** once nothing calls them, remove `fetchMachineMove`, `fetchMachineByUrl`, `machineProvider`, `_moveMachineProvider` and the `machine_*` cache keys.
- **Offline:** the offline catalog has no `machines`, and the two cards fall back to today's PokéAPI path.
- **`_vgLabel`:** gets the missing version groups.

---

## 5. Risks

| Risk | Mitigation |
|---|---|
| `machines.json` goes stale when PokéAPI adds a game | It's pinned to a revision. Rerunning the script is one PR, the same as `sync_ps_data.py`. Unknown version groups fall back to a title-cased label in the app. |
| Learnset version groups the machine file doesn't have | `machine` stays `None` and the row looks like today. |
| `game_indices` errors (Scroll of Darkness) | Only items with neither a Showdown nor a machine gen use it. Fix individual cases with a small override map if they matter. |
| Gen filter results change for ~1,500 items | Intended. Mention it in the PR and changelog. |
| Many sprite targets (~2,500) | Every target resolves to one of ~40 disc files. Pins are expected to be rare. |
| Sprite service down | The backend keeps today's fallbacks: `machines[].sprite` is `null` and the app shows the move without a disc. |

---

## 6. Implementation Plan

Order: 1 → 2 → 3 → 4 → 5 → 6. Task 2 can ship before the sprite tasks. Task 5 needs Tasks 2 and 4. Each task is one PR.

### Task 1: `shared/machines.json`
`scripts/sync_machines.py` (pinned PokeAPI ref, `--ref` override), producing the file in §4.1, with tests in `scripts/tests/`:
- labels for HMs and SwSh TRs
- `tm00`
- Curse's `???` in GSC
- the `default` choice for DLC version groups
- the `moves` reverse index

Docs: `scripts/README.md`, and a note in the `shared/` docs.

### Task 2: Backend item gen, names and machine data
- Gen and `display_name` chain for every item (`_merge_item`, `_get_entry`).
- `machine_kind` / `machines` on `ItemEntry`, `machines` on `MoveEntry`, `machine` on `MoveLearnDetail`.
- Cache version bump.
- Tests in `backend/tests/`: gen for a Showdown item, a PokéAPI-only item and a machine; `TM02` name; machine rows; learnset machine.
- Offline mirror in `catalog_offline_merge.dart` (gen and name only) with tests.
- Docs: `backend/README.md`.

### Task 3: Sprite service machine discs
- Disc keys for PokeSprite and PokéAPI type discs.
- Read `shared/machines.json`.
- Per-game targets and the machine-disc candidate.
- Seed rules, per-game pins and admin list.
- `POST /v1/items/resolve` returns per-game sprites.
- Tests updated and added; `sprites/README.md` updated.

### Task 4: Backend overlays machine sprites
`with_item_sprites` fills `machines[].sprite` and the default `sprite`, with the existing down-state fallback. Tests.

### Task 5: App uses backend machine data
- Models.
- Item detail and move detail cards with discs and types.
- Remove the `/machine` calls and providers; offline fallback.
- `_vgLabel` additions.
- First tests for these cards: a TM with several games, an HM, a TR, offline fallback.
- Docs: `lib/` and `test/` READMEs.

### Task 6: TM numbers in learnsets
The Moves tab shows the machine label per game from `MoveLearnDetail.machine`. Tests.

---

## 7. Follow-ups (not tasks)

- Team builder move picker: show "TM24" for the format's game.
- Items list: filter machines by type or by the move taught, and expose the now-correct gen filter in the UI.
- Revisit `is_battle_relevant` if a real "usable in battle" flag is wanted.
