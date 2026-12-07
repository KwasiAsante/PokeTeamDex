# lib/features/

Feature modules. Each module owns its screens, Riverpod providers, and local data models. No feature imports from another feature — cross-cutting concerns (DB, sync, format engine) live in `lib/services/` and `lib/database/`.

---

## Module Structure

Every feature follows the same layout:

```text
features/<name>/
├── presentation/
│   ├── <name>_screen.dart      # Root screen widget
│   └── widgets/                # Screen-specific sub-widgets
├── providers/                  # Riverpod providers + notifiers
└── data/                       # Static data, models, or service wrappers
```

---

## Feature Index

### `pokedex/`

Pokémon browser across all 9 generations.

| Screen | Description |
| ------ | ----------- |
| `PokedexScreen` | Infinite-scroll list (50/page); search, gen/type/game filter, sort; form chip on every tile/card |
| `PokemonDetailScreen` | Tabbed detail: Overview, Stats, Abilities, Moves, Evolutions, Forms, Locations. Moves tab: game chips in release order, newest first, with short labels (`kVersionGroupOrder`, `versionGroupLabel`); the TM / HM / TR group shows each move's machine for the selected game (`TM24`, links to the item, from `MoveLearnDetail.machine`, #526) and sorts TMs, HMs, TRs by number, Showdown-only rows (no machine) last; a game with no machine data looks as before |
| `FormPickerSheet` (`presentation/widget/`) | Bottom-sheet form picker opened from list card chips and detail header |

Notable behaviours:

- **Hero animation** — sprite transitions from list card to detail header
- **Adaptive layout** — tab bar becomes a left sidebar on wide screens (> 840dp)
- **Stat bars** — staggered animated fill using `AnimationController`
- **Favorites** — star button writes to the `Favorites` Drift table
- **Form switching** — form chip on list tiles and grid cards; selecting a form updates the sprite, gradient, and display name in place; covers battle-meaningful variety forms, cosmetic variety forms, and form-entry cosmetics

`logic/` files:

- `form_filter.dart` — `filterFormChips()`: determines which form chips to show for a species, gated by generation and prerequisite item/ability
- `evolution_chain_builder.dart` — builds a typed evolution tree from PokéAPI `evolution_chain` JSON

`providers/` + `models/` — backend-hybrid data:

- `providers/resolved_pokemon_provider.dart` — `resolvedPokemonProvider` (`FutureProvider.family`, `keepAlive`): merges detail + species + cosmetic forms into one `ResolvedPokemon`, sourced from Hive cache → backend `/pokemon/{id}/resolved` → PokéAPI fallback (built on top of `lib/services/pokemon_resolved/`, see [`services/README.md`](../services/README.md#pokemon_resolved))
- `models/resolved_pokemon.dart` — `ResolvedPokemon`: the merged object consumed by the detail screen, list tiles/cards, and team/slot screens

---

### `teams/`

The core team builder feature — the most complex module.

| Screen | Description |
| ------ | ----------- |
| `TeamsScreen` | Folder hierarchy; create/rename/delete teams and folders; drag-reorder; drag-to-folder; each folder is a `SliverMainAxisGroup` (header + its teams' `SliverReorderableList`, or `SliverList` in a filtered view) inside the one `CustomScrollView`, so only on-screen team tiles build and fetch sprites (#497); a folder is reordered by dragging its icon onto another folder's header (it takes that folder's place) or with the move buttons/menu; search bar + Sort / Folder / Format / Tags / Kind chips (#460, #464) — drag reordering only in the default view (folder order, no search or filter); tag chips (max 3 + "+N") on team tiles and folder headers, "Tags…" in team and folder menus opens `AssignTagsSheet`, AppBar "Manage tags" button opens `/teams/tags` (#464); folder overflow menu's "Save All Teams" saves every team/box in the folder sequentially with a live progress dialog, re-triggering each team's PS export; `TeamSlotSprite` is the form/Mega/G-Max/shiny-aware slot icon, and `TeamSlotThumbnail` the same icon at list-tile size for dialogs that list slots (box → team, move/copy, #516) |
| `ManageTagsScreen` | `/teams/tags` (#464): create, rename (refuses a name another tag has), recolour from `kTagPalette`, drag-reorder and delete tags; each row shows how many teams and folders use it, and the delete confirmation names that count |
| `TeamDetailScreen` | 6-slot list with filled/empty slot cards (a card requests `pokemonFormsProvider` only for an active form and `pokemonVarietiesProvider` only for an active form, Mega or G-Max, #499/#515; artwork priority G-Max > Mega > form > base, G-Max art from the backend `-gmax` variety via `gmaxVarietyFor()`, never PokéAPI, #515); "Demote to Team" for a box of more than 6 opens "Select Pokémon for Team", each row with the slot's `TeamSlotThumbnail` (#516); Showdown export; format picker; rename; "Save All" re-triggers the PS export instead of leaving the exported `.txt` stale |
| `SlotPickerScreen` | Browse Pokédex to assign a Pokémon to a slot (format auto-filters to eligible Pokémon); each tile shows the backend front sprite (`gameFront`) from `resolvedPokemonProvider` (#517) |
| `SlotConfigScreen` | Full slot configuration — all per-Pokémon fields |

**SlotConfigScreen** sections:

- Form picker (regional variants, Mega, Gigantamax, cosmetic variants — Unown, Vivillon, Alcremie, etc.)
- Level slider (1–100)
- Gender chips + shiny toggle + friendship slider
- Ability cards — gen-gated (hidden abilities hidden for Gen 1–4; abilities not yet introduced hidden by format gen)
- Nature dropdown (25 natures with stat deltas inline)
- Held item — searchable picker with sprite + effect
- 4 Move slots — learnable moves filtered by generation/format; a move learnt by TM/HM/TR shows its machine number ("TM067") as a badge on the slot row and in the move picker, for the format's battle game (`machineVersionGroupFor`, #539)
- EV grid (0–252/stat, 510 total cap with overflow block)
- IV grid (0–31/stat, renamed DVs with max 15 in Gen 1–2)
- Tera Type selector (18-type chips, Gen 9 / SV formats only)
- Ribbon catalog — gen-gated chip-grid picker. The list is `shared/ribbons.json` (#490: 106 ribbons in 7 categories, PokeSprite's `misc.json` names checked against PKHeX), loaded by `RibbonCatalog` in `data/ribbon_catalog.dart`. A ribbon's id is its misc name; chip images are the backend's `/misc/ribbon` images (`RibbonAvatar`, #425), with the fallback icon for the 5 newer ribbons until they get custom art. Stored IDs were rewritten by schema 14 (#491); on load the screen still maps any old ID (`legacyIds`) and drops retired ones (`retiredIds`, e.g. `bt-normal`). An ID the catalog doesn't know is listed under "No longer in the ribbon list", removable
- Mega/Dynamax/Gigantamax/Alpha toggles (gated by generation); the header's G-Max art is the backend `-gmax` variety (`gmaxVarietyFor()`), and the Gigantamax switch shows "Loading form…" until the varieties load (#515)
- Contest stat sliders + radar chart (Gen 3–4 / no-format only)
- Pokémon Identity section (instance chain browser)

`data/` files:

- `dynamax_data.dart` — Max/G-Max move tables (`kMaxMovesByType`, `kGMaxMovesBySpecies`, `gmaxMoveForSpecies()`, `resolveMaxMove()`) and `gmaxVarietyFor()`: the backend `-gmax` variety of a slot's active battle form or base Pokémon (`urshifu-rapid-strike-gmax`), the one G-Max lookup the team list, instance picker, team detail and slot config use (#515)
- `form_data.dart` — PS form exception maps and cosmetic sprite stem constants
- `form_descriptor.dart` — `FormDescriptor` value object: bundles form name, sprite hint, and battle-meaningful flag
- `form_filter.dart` — `filterFormChips()`: form chip gating for `SlotConfigScreen` (mega/gmax/female always excluded, ability/item-gated forms, gen-gated regional/Unown forms); `varietyNamesForFormChips()` builds its `varieties` argument, prepending a default-form stand-in only when the source list doesn't already carry one — the backend's `/resolved` varieties field never includes the default variety, unlike the offline PokéAPI fallback's raw species varieties

`logic/` files:

- `ps_form_resolver.dart` — heuristics for resolving a PS form name from PokéAPI variety name; exceptions-first lookup
- `ps_import_parser.dart` — pure text parser (`parsePsTeam`) for pasted Showdown exports; no API calls, unit-testable independent of `PsImportSheet`; also exposes `applyGenGates()` (strips fields the target generation doesn't have — ability/nature Gen 3+, item/gender/shiny/happiness Gen 2+, Gigantamax Gen 8 only, Tera Type Gen 9 only, mirroring `SlotConfigScreen`'s own gates) and `psIvToStored()`/`psIvDefault()` (converts PS's doubled Gen 1/2 IV scale back to raw 0–15 DVs)
- `tag_widgets.dart` (in `presentation/`) — `kTagPalette`, `TagDot`, `TagChip`, `TagChipRow` (max 3 + "+N", skips deleted tags), `AssignTagsSheet` / `showAssignTagsSheet()` (multi-select with an inline "New tag" field; applies each toggle at once), `TagColorPicker` (#464)
- `hidden_power.dart` — Hidden Power type/power from IVs (Gen 2 DV formula vs. Gen 3+ IV-LSB formula); shared by `SlotConfigScreen`, `TeamDetailScreen`, and `showdown_export.dart`

`providers/` files:

- `teams_provider.dart` — `foldersProvider`, `allTeamsProvider`, `teamsByFolderProvider`, and the team/folder actions that write to Drift and enqueue sync ops
- `tags_provider.dart` — `tagsProvider` (all tags in tag-manager order) and tag actions (`createTag`, `renameTag`, `setTagColor`, `reorderTags`, `deleteTag`, `setTeamTags`, `setFolderTags`), thin wrappers over `TagRepository` (#463)
- `team_list_view_provider.dart` — `teamListViewProvider` (`TeamListView`: query, folder/format/tag/kind filters, sort field, direction) and `filteredTeamListProvider`, which runs `buildTeamListSections()` to produce the folder / ungrouped / format-group / tag-group / flat sections the screen renders (#460). A team's tags for the Tags filter and sort are its own plus its folder's; the Tags sort puts a team under each tag, "Untagged" last, and with a tag filter on shows only the picked tags' groups; a deleted tag drops out of the filter (#464). With "Remember team list view" on, the notifier restores the saved filters and sort on load (dropping deleted folder and tag ids) and saves changes after a 300 ms debounce; search text is never saved (#461)

**`services/showdown_export.dart`** — `buildShowdownExport(team, slots)` produces standard Showdown `.txt` format, including Happiness/Gigantamax/Tera Type lines when set.

---

### `moves/`

Moves browser with full detail.

- Search by name
- Filter by damage class (Physical / Special / Status) and type (all 18)
- Z-move, Max move, G-Max move chips on tiles
- `MoveDetailScreen` (`/moves/:name`) — type, category, power, accuracy, PP, effect, contest data, TM/HM/TR list (from the backend catalog, #525: per game, newest first, the machine's label and that game's disc read from its catalog item; offline the catalog entry has them from the bundled `shared/machines.json`, #538, with no discs), Learned by Pokémon list

---

### `items/`

Items browser.

- Search by name, or by a move a TM/HM/TR teaches in any game (#540); pocket filter; "Gen" chip (generation introduced, 1–9, #540); sort A→Z / Z→A / ID↑ / ID↓
- Machines pocket: a type chip row filters TMs/HMs/TRs by their newest game's move type (`BackendItemEntry.defaultMachine`); leaving the pocket clears it (#540)
- A machine's row shows its move and type (`shownMachine`: the move a search matched, else the newest game's) instead of the category chip
- `ItemDetailScreen` (`/items/:name`) — title (the catalog's display name, e.g. `TM112`; PokéAPI's English name offline, the title-cased slug only without either), sprite (the catalog's, from the sprite service; PokéAPI's only while it loads or offline), fling power, attributes, effect, flavor text, baby trigger, move taught (TM/HM/TR, from the backend catalog, #525: per game, newest first, its disc, the move and its type at the time; offline from the bundled `shared/machines.json`, #538, with no discs), Held by Pokémon

---

### `abilities/`

Abilities browser.

- Search by name; generation filter (Gen 3–9)
- `AbilityDetailScreen` (`/reference/abilities/:name`) — generation, main-series flag, short/long effect, generation-specific effect changes, Pokémon list

---

### `types/`

Type effectiveness reference.

- Full 18×18 attack vs defence matrix
- Colour-coded cells: 2× (green), ½× (red), 0× (dark), 1× (neutral)
- `_TypeDetailSheet` (bottom sheet) — attacking and defending matchups for a single type

---

### `locations/`

Locations browser.

- Browse by region
- `LocationDetailScreen` — collapsible location areas, version filter chips, encounter table (sprite, method, level range, encounter rate %); each sprite is the backend icon for the encounter's Pokémon id (from its PokéAPI URL, so regional forms keep their variety id), like the move, ability and item lists (#517)

---

### `natures/`

25 natures in a sortable table with +/− stat columns. Neutral natures labelled.

---

### `reference/`

Hub screen that links to Locations, Abilities, Types, and Natures.

---

### `auth/`

- `LoginScreen` — email + password; Enter key on password field submits; auto-sync on success
- `RegisterScreen` — email + password + confirm; same flow
- `expireSession` / `sessionExpiredProvider` (`auth_provider.dart`) — when the server rejects the saved token (401), clears it and signs out; `LoginScreen` shows "Session expired — sign in again." until the next sign-in (#438)

---

### `settings/`

- `SettingsScreen` — API base URL, theme mode (Light/System/Dark), accent colour (9 presets), PS directory export toggle; Teams section with max box size and the "Remember team list view" toggle (off by default, #461)
- `SyncMonitorScreen` — history of sync runs, pending op count, error details
- `credits_sheet.dart` — `kCredits` (every data/image source, keep in sync with the root README's Data Sources table), `showCreditsSheet()` / `CreditsList` opened from Settings → About → *Credits & data sources* (with a trademark notice and a link to Flutter's licence page), and `registerThirdPartyLicenses()` (called from `main()`) which adds PokéSprite's MIT licence to that page (#335)
- `docs_tile.dart` — `kDocsUrl` (the docs site, #403) and `DocsTile`, the Settings → About *Documentation* entry that opens it (`onOpen` lets tests capture the URL)
