# PokeTeamDex — Progress Tracker

> Updated 2026-12-07 (v1.2.0 released; TM/HM/TR work since then is unreleased). Every open GitHub issue has an unchecked entry below.

---

## Phase 1 — Project Scaffolding ✅

- [x] Flutter project + folder structure (`lib/features/`, `lib/services/`, `lib/shared/`)
- [x] go_router with bottom tab `StatefulShellRoute` (Pokédex / Moves / Items / Reference / Teams)
- [x] Material 3 theme with dark/light mode support
- [x] PokéAPI HTTP service layer + Hive read-through cache
- [x] Hive cache TTL (24h lists, 7d details)
- [x] Riverpod state management throughout

---

## Phase 2 — Pokédex Browser ✅

- [x] Pokémon list — sprite thumbnails, Dex#, name, type badges
- [x] Search by name or Dex number
- [x] Filters: Generation (1–9), Type, Sort (Dex# / Name)
- [x] Detail — **Overview** (artwork, types, height/weight, Pokédex entries, egg groups, gender ratio)
- [x] Detail — **Base Stats** (bar chart, BST, min/max at L50/L100)
- [x] Detail — **Abilities** (name, effect, hidden flag, generation)
- [x] Detail — **Moves** (grouped by learn method, version filter, power/accuracy/PP columns)
- [x] Detail — **Evolutions** (full chain with conditions, tap to navigate)
- [x] Detail — **Forms** (regional variants, Mega, Gigantamax with stat diffs)
- [x] Detail — **Locations** (by game version, encounter method + rate)
- [x] Detail — **Add to Team** (slot selector with type-based theming)

---

## Phase 3 — Reference Browsers

- [x] Moves — list (search + damage class filter), detail bottom sheet (type, category, power, accuracy, PP, effect)
- [x] Abilities — list (search), detail bottom sheet (short/long effect, generation, expand toggle)
- [x] Items — list (search), detail bottom sheet (sprite, category, price, effect)
- [x] Types — type effectiveness grid + detail sheet (2× / ½× / 0×)
- [x] Natures — table of 25 natures with +/− stat columns, neutral labelled
- [x] **Locations browser** — browse by region + search; location detail with collapsible areas, version filter chips, encounter table (sprite, method, level range, chance %)

---

## Phase 4 — Backend & Database

- [x] PostgreSQL schema — `users`, `team_folders`, `teams`, `team_slots` with sync columns (`updated_at`, `local_id`)
- [x] Alembic migrations (initial schema + nullable `folder_id` patch)
- [x] Auth endpoints (`POST /auth/register`, `POST /auth/login`)
- [x] Folders CRUD (`GET/POST /folders`, `PATCH/DELETE /folders/:id`)
- [x] Teams CRUD (`GET/POST /teams`, `GET/PATCH/DELETE /teams/:id`)
- [x] Slot endpoints (`POST/PUT/PATCH/DELETE /teams/:id/slots/:slotId`)
- [x] `GET /sync/pull?since=` endpoint (returns folders + teams + slots updated after timestamp)
- [x] **`POST /sync/push` batch endpoint** — PRD §9 specifies a single batch-push; current client calls individual CRUD endpoints per queued op instead *(no `/sync/push` route exists)*
- [x] **Replace python-jose with PyJWT** — critical Dependabot alert (GHSA-3qf3-8w2g-rqmx, python-jose ≤ 3.5.0, no patched release); low practical exposure (HS256 + restricted algorithms) but the library is unmaintained *(#340)*
- [x] **Pokémon endpoints read whole cached rows from Neon on every request** — each `/pokemon/*` endpoint loads the full `pokemon_resolved` row (~165 KB) even when it needs one field, with no in-memory copy; the main cause of going over Neon's 5 GB/month data-transfer quota on 2026-12-20. Add a small in-memory LRU and read only the needed JSON keys — fixed in PR #555: 32-row in-memory LRU + key-only JSON reads *(#553, PR #555)*
- [x] **Neon backup copies the cache tables' data** — `backup.sh` dumps `pokemon_resolved` and `catalog_cache` (~31 MB of the 44 MB) every run, ~1 GB/month of Neon's transfer quota; dump their schema only and leave them out of the row-count check — fixed in PR #555: dumps went from 17 MB to 120 KB *(#554, PR #555)*

---

## Phase 5 — Team Builder ✅

- [x] Folder hierarchy UI — collapsible sections, create/rename/delete, team count badge
- [x] Teams list with folder grouping and ungrouped fallback section
- [x] Create / rename / delete team
- [x] Team detail — full-width slot cards (redesigned from grid)
- [x] Filled slot card — sprite (shiny-aware), nickname/species, type badges, level, gender, item sprite + name, ability, nature, calculated stat bars, move strip
- [x] Slot long-press menu — configure slot, replace Pokémon, remove from team
- [x] Empty slot — tap → Slot Picker → Slot Config (context.replace, no intermediate Team Detail step)
- [x] Slot picker screen (search Pokédex, select Pokémon for a slot)
- [x] **Slot Config screen** — all per-slot fields:
  - [x] Ability cards (valid abilities for species, with effect description, labelled Hidden)
  - [x] Nature dropdown (25 natures with +/− stat labels inline)
  - [x] Held item — searchable picker with sprite + effect sub-text
  - [x] 4 move slots — learnable moves with type badge + power/acc/pp + effect description
  - [x] EV grid (0–252 each; running total, blocks save over 510)
  - [x] IV grid (0–31 each, default 31)
  - [x] Level (1–100, slider, default 50)
  - [x] Shiny toggle (swaps sprite to shiny URL)
  - [x] Gender picker (Male / Female / None chips)
  - [x] Friendship/happiness (0–255 slider)
- [x] **Local DB slot config columns** — schema v3: all slot config fields + `is_deleted` + `sync_status` on all entity tables, `format_label` + `sort_order` on teams, `sort_order` on folders
- [x] **Stat preview** — real-time Gen III+ calculator updating as EVs/IVs/nature/level change
- [x] **Drag-reorder** — slots within a team; teams within a folder; folders (all `ReorderableListView` / `SliverReorderableList`)
- [x] **`format_label` UI** — format picker in Create Team dialog + tune button on Team Detail; 32 formats (Gen 1–9 general + 22 mainline games)

---

## Format Engine Epic (format-engine/*)

- [x] **data-layer** — PS data sync script (`sync_ps_data.py`), bundled learnsets/moves/items/abilities JSON, `GET /ps-data/version` backend endpoint, `FormatService` with Hive cache + background update
- [x] **format-picker** — format selection on team create/edit, format display on team tile + detail AppBar, `updateTeamFormat` action, sync null-cast + stale-op fixes
- [x] **gen-mechanics** — slot config UI gates sections by generation: abilities/nature hidden Gen 1–2, held item hidden Gen 1, shiny toggle hidden Gen 1, friendship hidden Gen 1, EVs labelled "Stat Experience" Gen 1–2, IVs renamed "DVs" with max 15, Gen 1 shows 5 stats (HP/Atk/Def/Spc/Spe)
- [x] **gen-sprites** — PS transparent sprites for Gen 1–5 (gen5ani animated GIFs for BW), HOME/official artwork for Gen 6+; "Use generation sprites" toggle in Settings
- [x] **gen-learnsets** — move picker filtered by format version groups; game formats check exact version-group, gen formats union all groups in that gen; validation flags illegal moves/abilities/items
- [x] **event/gift movesets** — event and gift Pokémon movesets sourced from PS learnset data; surfaced in slot config move picker and used during move legality validation
- [ ] **format-sync** — fetch and sync competitive formats (tiers, rulesets) from Pokémon Showdown and Smogon *(deferred — post-release)* *(#193)*
- [ ] **custom-formats** — custom format builder UI *(deferred — post-release)* *(#194)*

---

## Phase 6 — Offline & Sync

- [x] `pending_sync_ops` Drift table (op_type, entity_type, payload, attempts, created_at)
- [x] Sync engine — push phase drains queue (skips after 5 attempts), calls per-entity API endpoints
- [x] Sync engine — pull phase fetches since `last_pull_at`, merges with last-write-wins on `updated_at`
- [x] `meta` Drift table for `last_pull_at` and `device_id`
- [x] Conflict resolution — last-write-wins on `updated_at`
- [x] Offline banner on Teams screen
- [x] Pending sync dot badge on team tiles
- [x] Sync error badge on team tiles (≥ 3 failed attempts, with subtitle)
- [x] Connectivity listener — auto-triggers sync when network returns
- [x] Auto-sync on login and register
- [x] WorkManager registered with 1-hour periodic task (non-web)
- [x] `is_deleted` + `sync_status` columns on all entity tables (schema v3)
- [x] **WorkManager background sync callback** — bootstraps standalone DB + API stack and calls `SyncService.run()` in the background isolate
- [x] **Soft-delete propagation** — backend soft-deletes (migration 0003); pull merge handles `is_deleted: true` by hard-deleting locally; folder delete cascades to teams + slots; CORS headers added to all error responses
- [x] **Pull-to-refresh on Teams screen** — `RefreshIndicator` on mobile; compact "Sync now" bar on desktop

---

## Phase 7 — Polish

- [x] Type colour palette (18 types, used on badges + detail pages)
- [x] Dark/light mode toggle (system-driven)
- [x] Sync status indicators — pending dot + error badge on team tiles
- [x] **Full Showdown export** — PRD §11.3 format: nickname, item, ability, level, shiny, nature, EVs (zeros omitted), 4 moves
- [x] **EV/IV validation** — 0–252 per stat, 510 total cap with red highlight; save blocked when over limit
- [x] **Shiny sprite** — shiny artwork shown when slot `is_shiny = true`
- [x] Performance pass — list providers no longer `autoDispose`; survive tab navigation
- [x] **Drag-reorder** — reorder slots within team; reorder teams within folder; reorder folders
- [x] **Team list card sprites** — 6 mini sprites (36px) on team tile; Poké Ball icon for empty slots

---

## Phase 8 — Testing

- [x] Unit tests — `SyncService` (push drain, pull merge, conflict resolution)
- [x] Unit tests — `buildShowdownExport`
- [x] Unit tests — stat formula calculator
- [x] Unit tests — `filterFormChips`, `resolveZMove`, `gmaxMoveForSpecies`, `resolveMaxMove`, `GenerationMechanics.forGen`, `GameFormat`, `PsMoveEntry/PsItemEntry/PsAbilityEntry` (123 tests total across 7 files)
- [x] Widget tests — `TeamsScreen`, `TeamDetailScreen`, `PokemonDetailScreen`
- [x] Widget tests — slot config form (EV overflow, IV clamping)
- [x] Integration tests — full CRUD flow: create folder → team → add slots → verify Drift DB
- [x] Integration tests — conflict resolution (local newer, remote newer, remote deleted)
- [ ] Integration tests — offline → online sync (write offline, come online, verify push + pull) *(requires HTTP mock layer; deferred post-release)* *(#195)*
- [x] CI: run the backend tests (`backend/tests`) on PRs *(#477)*

---

## UI / UX Polish & Responsive Layouts

### Desktop Platform

- [x] **System tray** — minimize or close the app to the system tray on Windows/macOS/Linux; tray icon with quick-sync and quit actions (`tray_manager` package). The 15-min periodic Timer continues running while minimized to tray, giving near-WorkManager behaviour without needing a closed-app scheduler.
- [x] **Installer version checks** — on an existing install, block if the installed version is newer ("uninstall first") and pre-fill the existing install folder if it's older; block on an architecture mismatch (32/64-bit), naming both versions. No MSI↔EXE cross-detection; EXE keeps its upgrade prompt. MSI currently allows silent downgrades and its folder pre-fill never matches; EXE allows a downgrade with a data wipe; Linux `install.sh` has no version check; macOS has no release build yet *(#551)*

### Navigation & Shell

- [x] **Adaptive nav** — `BottomNavigationBar` < 600dp, `NavigationRail` 600–840dp, permanent `NavigationDrawer` > 840dp; overflow fixes for team tile sprites, slot card type badges, location encounter table
- [ ] **Pokéathlon stats in Slot Config** — display Pokéathlon stats per Pokémon in Slot Config; requires investigation into a viable data source (PokéAPI `/pokeathlon-stat/` only returns nature-affinity data, not per-Pokémon base values) *(requires investigation)* *(#196)*
- [x] **Connectivity status button** — wifi icon + coloured dot on every screen's AppBar; green = online + signed in, amber = online + not signed in, red = offline; tapping opens sheet with live Device / PokéAPI / Backend API / Account status rows + refresh button
- [x] **Teams tab** — shows "On your teams" list (team name, slot #, nickname, format label, tap to navigate); "Add to a team" sheet with team picker → slot grid showing current occupants; replacement confirmation dialog; "New team" creation from the sheet; inserts slot with defaults (L50, IVs 31) and queues sync op

### Pokédex

- [x] **List layout** — adaptive: list (1/row) default with view toggle chip → 2-col grid (600–840dp) or 3-col grid (>840dp)
- [x] **Pokédex entry card** — type-gradient background; adaptive images: icon (<600dp) / sprite (600–840dp) / official artwork (>840dp); applies to both list tiles and grid cards
- [x] **Detail screen layout** — on wide screens (> 840dp) show tabs as a left sidebar (220dp rail with icon + label) rather than a horizontal `TabBar`; sprite + type badges shown in rail header
- [x] **Stat bars** — staggered animated fill on first render (70ms per stat, `AnimationController` + `Curves.easeOut`)
- [x] **Evolution chain** — card-style nodes with border/background; linear chains use `_EvolutionArrow` with condition chip + arrow icon; branching chains (Eevee etc.) spread horizontally in a `Wrap` with `Icons.call_split_rounded` at branch point
- [x] **Type effectiveness grid** — full 18×18 matrix (Chart tab); 2×/½×/0×/1× colour-coded cells; scrollable; Types tab keeps existing detail sheet
- [x] **Hero animation** — shared element transition (sprite) from list card to detail screen

### Reference Browsers (Moves / Items / Abilities)

- [x] **Skeleton placeholders** — replace `LinearProgressIndicator` in tile subtitles with a shimmer skeleton while per-item detail loads
- [x] **Move/Item/Ability list layout** — 2-column grid on tablet+
- [x] **Filter persistence** — search/filter providers changed to non-autoDispose; SearchController text restored in initState on tab return

### Team Builder

- [x] **Team detail — wide layout** — on tablet/desktop, show the 6-slot list alongside a detail panel so tapping a slot opens its config without full navigation
- [x] **Empty-state illustrations** — replace generic icon + text with a more polished empty state (e.g. Poké Ball graphic for empty team list)
- [x] **Folder drag-and-drop** — reorder folders with long-press drag

### Bug Fixes & Polish Needed

- [x] **MSI "Launch after Finish" doesn't start the app** — the `<Publish>` lived in an unreferenced `<Fragment>`, so the WiX linker dropped it and the Finish button never ran `LaunchApp`; moved inside `<Package>`, install-tested ticked and unticked *(#96, PR #550)*
- [x] **"NoSuchError" on web while teams load** — teams and the API base URL field in Settings hung, then errored (reported 2026-06-05). Old bug from before the web fixes in #449/#457/#481; closed as not planned *(#110)*
- [x] **Web app crashes on startup since #457** — `.env` was never deployed (`firebase.json` ignores `**/.*`); the old catch-all rewrite served `index.html` for it, which `flutter_dotenv` accepted, but `assets/` misses now 404 and `dotenv.load` throws. Catch the load failure in `main()`; `.env` stays an IDE-only debug switch *(#481, PR #482)*
- [x] **Background sync never syncs** — the Android WorkManager task calls `SyncService.run()` without the token, so it returns immediately; pass `token:` *(#479)*
- [x] **Unsaved changes guard** — when leaving slot config with unsaved changes, show a dialog offering "Discard" or "Save" before navigating away; works in both narrow (PopScope on Scaffold) and wide layout (back button on team detail intercepted via canCloseNotifier)
- [x] **Sync failure feedback** — push failures are now surfaced; pull still runs on push failure but sync reports error instead of success
- [x] **Connectivity button → login shortcut** — Account row in the connectivity sheet is tappable when not signed in and navigates to the login screen
- [x] **Login screen keyboard submit** — pressing Enter/Return on the password field triggers the login attempt
- [x] **`sync_ps_data.py` — moves.json/abilities.json `gen` field wrong for every entry** — all moves report `gen: 1`, all abilities report `gen: 3` because PS's raw TS source has no `gen` field at all (confirmed against live source); mitigated in `CatalogService` by sourcing `gen` from PokéAPI's `generation` field instead, so `MoveEntry`/`AbilityEntry` now carry the correct generation — on-disk PS JSON `gen` remains a harmless unused artifact (#293)

- [x] **Pokémon icons broken (team screen + Pokédex)**: PokeAPI/sprites removed `generation-viii/icons`. Repoint the icon URLs to `scarlet-violet` / `sword-shield` / `generation-vii` icons with an ordered fallback and invalidate cached URLs (#327)

- [x] **Backend name lookup 404s for some species** — `/pokemon/varieties/mimikyu` (and `/resolved`, `/forms`, `/moves`, `/smogon`, `/flavor-text`) return 404 for the 37 species whose default variety has a suffix (`mimikyu-disguised`, `aegislash-shield`, …); `_resolve_name_or_id` should fall back to `/pokemon-species/{name}` → default variety ID. App unaffected (uses IDs) *(#351)*

- [x] **Showdown `gen6-shiny/` URLs 404** — `_build_showdown_sprite_url` (backend) and `_buildShowdownSpriteUrl` (Flutter) build `gen6-shiny/` URLs, a folder Showdown doesn't have; use `dex-shiny/` (or none) for Gen 6 shinies. Latent today, because the PokeAPI URL is always tried first for Gen 6 *(#369)*

- [x] **Gen 6 battle sprites 404** — PokéAPI renamed `omegaruby-alphasapphire` to `omega-ruby-alpha-sapphire` (response key and sprites folder); `_GEN_SPRITE_CONFIG[6]` (backend) and the Dart mirror in `sprite_url_builder.dart` still use the old name, so every `gen=6` `game_front*` URL is a 404. Rename, flush the resolved cache, pin with a test *(#375)*

- [x] **`/resolved` cache mixes no-gen and gen 9** — both use the cache row for gen 9 (`data_gen = gen or 9`), but no gen returns the main front sprite and gen 9 the Scarlet/Violet one; whichever is asked first decides both for 7 days. Fixed by storing both sprite sets in the gen-9 row (`sprite_urls_no_gen`); old rows refetch themselves *(#376)*

- [x] **Pokédex BDSP game filter fails** — `kGameToPokedexNames` maps `bdsp` to `updated-sinnoh`, which PokéAPI doesn't have (404), and `fetchRegionalPokedex` throws, so the Pokédex list and the slot picker's game filter error for BDSP. Use `original-sinnoh` (PokéAPI's BDSP version group) *(#384)*

- [x] **Gen 3/4 animated battle sprites still on web** — Emerald and HGSS `animated/` sprites are APNGs, which Flutter web draws as a still frame, and the app only loads `.gif` as bytes. The sprite service now writes lossless animated WebP copies (pins move to them), the app loads `.webp` as bytes, and WebPs are served as `image/webp`; run `convert-webp pokeapi` once after deploying *(#435, PR #434)*

- [x] **Sync shows a raw 401 DioException when the saved token is rejected** — an expired token (30 days) or one signed with another `SECRET_KEY` left the app "signed in" and retrying forever, and each push retry counted an attempt, so 5 would delete unsynced edits. A 401 now signs out, shows "Session expired — sign in again.", and leaves queued ops alone *(#438, PR #439)*

- [x] **Web releases don't reach returning visitors** — `firebase.json` caches every `.js`/`.css`/`.wasm` for a year (`immutable`), but Flutter's file names never change and `flutter_bootstrap.js`'s `no-cache` rule is overridden by the later glob, so browsers keep the old app until a hard reload. Closed as a duplicate of #449, fixed in #450 (verified live) *(#437)*

- [x] **Missing `/assets/` files return `index.html` cached for a year** — the SPA rewrite sent unknown paths to `index.html`, and the `/assets/**` `immutable` header (#450) applied to that response, so `/assets/does-not-exist.png` was a 200 `text/html` cached `immutable`. The rewrite source is now `!/assets/**`, so missing assets 404; app routes use hash URLs and still reach `index.html` *(#457, PR #458)*

- [x] **Team list fetches PokeAPI sprites before backend data loads** — `_SlotSprite` built its URL list while `resolvedPokemonProvider` was loading, so a hard-coded `raw.githubusercontent.com` PokeAPI URL was the only entry and every slot downloaded it before swapping to the backend icon. Wait for backend data and take every URL from `SpriteUrlsFull`; also removes the same client-built URL from `_SlotSpriteFormAware` and four detail-screen spots *(#453, PR #454)*
- [x] **Run analyze and tests on pull requests** — no workflow ran on PRs, so Flutter code was first compiled by `deploy-web.yml` after merging to `main`. Add `pr-check.yml` running `flutter analyze` and `flutter test` on the pinned Flutter 3.50.1 *(#455, PR #456)*

### Bug Fixes & Polish Applied

- [x] **Gender form sprites missing in Link selection & team screen** — `InstancePickerSheet`'s slot tile and `_SlotSprite` on the teams list never checked `slot.gender`, so gender-diff species (Indeedee, Pyroar, Unfezant, …) always showed the male/default sprite; now prefers the backend's `homeFemale`/`iconFemale` fields when present, falling through to the regular sprite for the vast majority of female Pokémon with no visual difference (#273)
- [x] **Double navigation on startup** — main screen navigated to the Pokédex screen twice on app start/reload; root cause was `GoRouter` being rebuilt on every `authTokenProvider` change instead of once per app lifetime (#232)
- [x] **Cross-form slot linking** — same-species Pokémon with different forms (Lycanroc Midnight/Midnight, Alolan Sandshrew, Aegislash Shield/Blade, Meowstic gender forms) could not be linked; fixed with precise same-form + mutable-species rules, gender matching, and correct form sprites in the picker and team list (#229)
- [x] **Regional form gen gating** — Alolan/Galarian/Hisuian/Paldean form chips are now hidden when the team format's gen is below their introduction gen (7/8/9/9); uses `.contains()` so infix forms like `darmanitan-galar-zen` are also covered (#202)
- [x] Moves damage class filter no longer leaves blank gaps — `itemExtent` disabled when filter active
- [x] Moves list: type filter chips (all 18 types, API-backed, cached)
- [x] Slot Config: ⓘ info icons on ability cards, held item, move slots → link to detail screens
- [x] Move Detail screen — type, stats, effect, flavor text, past values, contest, TM/HM/TR (→ Item Detail), Learned by (→ Pokédex)
- [x] Item Detail screen — sprite, fling, attributes, effect, flavor text, baby trigger, move taught (→ Move Detail), Held by Pokémon (→ Pokédex)
- [x] Ability Detail screen — generation, main series badge, effect changes, flavor text, Pokémon list (→ Pokédex)
- [x] Items list: pocket filter + sort (A→Z / Z→A / ID↑ / ID↓)
- [x] Abilities list: generation filter (Gen III–IX) + sort toggle

### Theming & Visual Consistency

- [x] **Colour-scheme seeding** — 9 preset accent colour swatches in Settings → Appearance; theme mode toggle (Light / System / Dark); both persist via Drift and apply instantly app-wide
- [x] **Type badge sizing** — standardised badge to `labelSmall` (11sp, w600, 0.3 letter-spacing), capitalized; consistent across Pokédex list, detail tabs, and team slot cards
- [x] **Pokédex pagination** — virtual infinite scroll (50 per page); filter/search operate on full dataset; resets to page 1 on filter change
- [x] **Pokédex game filter** — game chip appears when generation is active; filters to that game's regional dex; Dex # sort uses regional entry numbers; generation change clears game filter
- [x] **Loading states** — replace full-screen `CircularProgressIndicator` on list screens with a paginated skeleton list
- [x] **Error states** — themed error colours (errorContainer/onErrorContainer), friendly "Something went wrong" copy, detail in bodySmall, "Try again" FilledButton; EmptyState now uses a surfaceContainerHighest circle icon container
- [x] **Skeleton loaders in machine tiles** — replaced `LinearProgressIndicator` with `SkeletonBox` in move and item detail `_MachineTile`
- [x] **Snackbar → floating** — `SnackBarBehavior.floating` applied to all 12 `showSnackBar` calls across settings, sync monitor, teams, slot picker, slot config, team detail screens
- [x] **Error states** — add a branded error illustration and a clear retry CTA; current `ErrorState` widget is plain text
- [x] **Snackbar → toast migration** — use Material 3 `SnackBar` styling consistently; avoid stacking snackbars
- [x] **Haptic feedback** — mediumImpact on slot card long-press; lightImpact on Showdown export copy

### Accessibility

- [x] **Semantic labels** — add `Semantics` / `tooltip` to icon-only buttons (sync, export, settings)
- [x] **Minimum touch targets** — audit all tappable widgets for 48 × 48 dp minimum
- [x] **Text scaling** — verify layouts don't break at large (1.3×) and extra-large (1.5×) system font sizes
- [x] **Screen reader order** — ensure tab order on wide layouts is logical (left-to-right, top-to-bottom)

### Responsive Breakpoints (reference)

| Breakpoint | Width      | Layout change |
| ---------- | ---------- | ------------- |
| Compact    | < 600 dp   | Current layout — bottom nav, single column |
| Medium     | 600–840 dp | `NavigationRail`, 2-column grids |
| Expanded   | > 840 dp   | Permanent `NavigationDrawer`, master-detail panels, 3-column grids |

---

## Planned Features — Wave 1 (Pre-release, simpler)

### Team Management
- [x] **Team: Move to folder** — "Move to folder" in team context menu; bottom sheet lists all folders + Ungrouped; one DB write + sync op
- [x] **Team: Drag to folder** — folder section headers as `DragTarget`; team tiles as `Draggable`; cross-section drag replaces folder assignment
- [x] **Team: Duplicate** — "Duplicate team" in context menu; deep-copies team row + all slots with "(Copy)" suffix; queues create ops
- [x] **Promote/demote Team ↔ Box** — context menu option on any team or box to flip the `isBox` flag; synced to backend
- [x] **Slot: Multi-select** — long-press enters selection mode; bulk delete, copy, or move selected slots to another team
- [x] **Slot: Move/copy to another team** — single-slot context menu action; destination picker sheet shows all teams with available slots
- [x] **PS Import: name & format override** — dialog lets user enter a custom team name and pick a format before the paste is committed to DB
- [x] **Sync sort order and isBox** — team and folder `sort_order` + team `is_box` synced end-to-end to backend (push + pull)

### Pokédex
- [x] **Favorites** — star `IconButton` on Pokédex list tile, detail header, team slot card, and slot config AppBar; favorites `FilterChip` in Pokédex filter bar; `favorites` Drift table (`pokemon_id` PK)
- [x] **Slot picker: format auto-filter** — when team has a `formatLabel`, pre-seed the generation filter (and game chip for game-specific formats) in the slot picker so only eligible Pokémon are shown
- [x] **Form switching on Pokédex list screen** (#192) — form chip on every list tile and grid card that has switchable forms; chip opens a bottom-sheet picker; selecting a form updates the card's sprite, gradient, and display name in place; covers battle-meaningful variety forms, cosmetic variety forms (`kCosmeticVarietyNames`), and form-entry cosmetics (`cosmeticFormsProvider`); tapping a card with a battle form selected navigates to the detail screen with that form pre-selected

### Reference Browsers
- [x] **Move chips: Z / Max / G-Max** — "Z" chip (IDs 622–658, 695–703, 719, 723–728), "Max" chip (IDs 734, 757–774) on move tiles + detail; "G-Max" chip derived from PS `moves.json` (names starting with `g-max-`)
- [x] **Contest data enhancement** — super contest + contest spectacular data in move detail; heart bar for appeal (❤️/🤍 per point), jam bar (🖤/🤍); contest-type badge chips (Cool/Beautiful/Cute/Clever/Tough)

### Slot Config
- [x] **Contest stats + radar chart** — 6 contest stat sliders (Coolness/Beautifulness/Cuteness/Cleverness/Toughness/Sheen, 0–255) in slot config, visible only for gen 3/4/no-format; rendered as a radar/spider chart via `fl_chart RadarChart`; DB migration adds 6 columns to `team_slots`
- [x] **Ribbons** — hardcoded ribbon catalog by category (League, Contest, Tower, Memorial, Gift, Special) sourced from Bulbapedia; `ribbons` JSON column on `team_slots`; chip-grid picker in slot config
- [x] **Tera Type** — 18-type chip selector in slot config; shown only for Gen 9 / SV formats; `tera_type` column on `team_slots`; displayed on team card
- [x] **Cosmetic form support** — Unown letters, Vivillon patterns, Alcremie decorations, and other cosmetic-only variants tracked per slot; cosmetic forms do not change stats/typing/moves
- [x] **Ability gen gating** (#218) — ability picker filters by format generation: hidden abilities suppressed for Gen 1–4 (Dream World didn't exist); abilities not yet introduced filtered via PokéAPI `generationName`; currently-selected ability always kept visible so the violation banner explains any mismatch

### Pokémon Showdown Sync
- [x] **PS import** — parse PS team `.txt` format (Nickname (Species) @ Item, Ability, EVs, moves) → create teams + slots locally; folder mapping from PS subfolder structure
- [x] **PS export to directory** — setting to point to PS teams directory (path picker); write/update `.txt` on every team save; subfolder per app folder
- [x] **PS export: format header** — PS format ID prefixed in exported filename (`[gen6anythinggoes] Team Name.txt`); file body is clean Pokémon blocks only (no header inside)

---

## Planned Features — Wave 2 (Pre-release, complex — after Wave 1)

### Generation Gimmicks (format-engine/gimmicks epic)
- [x] **Mega Evolution** — mega stone → mega form mapping JSON; in slot config when held item is a Mega Stone and Pokémon has a mega form: sprite/image swaps to mega form, base stats recalculate, toggle to switch between base and mega; `is_mega_evolved` bool column on `team_slots`
- [x] **Z-Moves** — Z-crystal → Z-move lookup JSON (18 type crystals + ~20 exclusive crystals with required base moves); in slot config when Z-crystal is held show corresponding Z-move next to each of the 4 moves; exclusive Z-move shown if base move present
- [x] **Dynamax / Gigantamax** — all Pokémon: show type-appropriate Max Move next to each move; G-Max capable list + G-Max move per species from PS data; `has_gigantamax` + `gigantamax_enabled` booleans on `team_slots`; G-Max toggle swaps sprite to `-gmax` form; Alpha Pokémon flag (`is_alpha` bool) for Legends Arceus

### Pokémon Instances (continuity across teams)
- [x] **Data model** — `pokemon_instances` table (schema v9): `id`, `parent_instance_id` (nullable self-ref chain), `nickname_aliases` (JSON), `inherited_ribbons` (JSON); `team_slots.instance_id` nullable FK; `PokemonInstanceRepository` with full CRUD + `getChain` / `getDirectChildren`
- [x] **Link UI** — "Pokémon Identity" section in slot config; link type chooser (child vs origin); instance picker sheet; chain view showing ancestors + current slot + direct children with origin/child badges; "Add child" button on linked state; copy-to-team-slot destination picker (new team or empty slot in existing team)
- [x] **Data inheritance** — ribbon merging from `inheritedRibbons`; "Previously known as" alias display when nickname differs from parent; gender/isShiny propagated when copying to child slot
- [x] **Inherited ribbons excluded from picker** — ribbons already in the instance chain are shown in the read-only "Inherited" chips section only; filtered out of the selectable catalog so they can't be redundantly toggled (#207)
- [x] **Ribbon gen gating** — ribbon picker filtered by format generation; each ribbon carries a `minGen` and is hidden when the team format's gen is below it; no-format teams remain unrestricted (#205)
- [x] **Navigation** — tapping a chain row navigates to that slot's config screen
- [x] **Chain sync fix** — `parent_instance_id` now preserved across devices: backend pull ordered by ID, push topologically sorts instance ops, Flutter merge uses two-pass resolution (#214)
- [x] **Unlink / remove resets chain** — unlinking a slot or removing a Pokémon from a team immediately re-parents orphaned chain descendants and deletes orphaned instances; chain view filters out orphaned ancestor nodes; backend `InstanceUpdateOp` extended with `update_parent_instance` + `parent_instance_remote_id` for sync (#204)

---

## Optional / Post-release Enhancements

- [ ] **Master-detail side panel** — on wide layouts (> 840dp) show Pokédex list + detail and Teams list + team detail as side-by-side panels rather than full navigations; primarily a desktop UX polish item, irrelevant on mobile *(#197)*
- [x] **API docs for the sprite service and backend** — docstrings, field descriptions and examples on every endpoint; gen and other fixed-value parameters as dropdowns; Authorize button for the admin secrets *(#405)*
- [x] **Logging for the sprite service** — the backend's sinks (JSON stdout, rotating file, Loki) and request log, admin events (sign-ins, imports, cache flushes, who changed what), and the admin UI's browser errors via `POST /admin/logs` *(#406)*
- [x] **Empty sprite git clones' checkout after publish** — the working tree in `git/<source>/` is a third copy of the files (≈5.3 GB for `pokeapi`, alongside the pack and `files/`); empty it after each import and keep `.git`, so later imports still fetch only changes *(#485)*
- [ ] **Unlink all children / all parents** — on a linked slot, cut every link below it (descendants become unlinked) or every link above it (the slot becomes the new origin), alongside today's single Unlink *(#222)*
- [ ] **Interactive Pokémon link graph screen** — a graph view of a Pokémon's instance chain where parent/child links can be created and removed *(#223)*
- [x] **Wiki and API documentation page** — how to use and deploy the app, backend, database and sprite service, plus an API reference for the backend and the sprite service *(#403)*
- [ ] **Architecture docs on the docs site** — move the root README's internals sections (architecture, state, Drift schema, services, format engine, models, auth, sync, data-flow diagrams) into an Architecture section of `docs/site/` *(#546)*

---

## Investigations

- [x] **Team list: search, filter, sort and tags** — search teams; filter by folder / no folder / format / tags; sort by folder, team name, format, tags (asc/desc); synced tags on teams and folders; optional "remember view" setting *(#433)*
  - [x] **Task 1** — Search, filter and sort *(#460)*
  - [x] **Task 2** — "Remember team list view" setting *(#461)*
  - [x] **Task 3** — Tags backend *(#462)*
  - [x] **Task 4** — Tags Flutter data layer and sync *(#463)*
  - [x] **Task 5** — Tags UI *(#464)*

- [x] **GMax moves shown under wrong base moves** — `resolveMaxMove()` returns the G-Max move for any non-status base move instead of only moves matching the G-Max move's type *(#248)*
  - [x] Extend `kGMaxMovesBySpecies` with move type data *(#259)*
  - [x] Update `gmaxMoveForSpecies()` return type to record *(#260)*
  - [x] Add type guard in `resolveMaxMove()` *(#261)*
  - [x] Update callers to use `.moveName` from new record type *(#262)*
  - [x] Update and extend `dynamax_test.dart` with type-guard tests *(#263)*

- [x] **Unified Pokémon data resolution layer** — cross-source gaps (PokéAPI / Showdown / Smogon), scattered override maps, and unresiolved form data are recomputed on every request with no single cached result; investigate a unified model that does gap-filling once and caches the resolved output *(#201)*
  - [x] **Task A** — Consolidate override maps into JSON asset and `PokemonDataRegistry` singleton *(#234)*
  - [x] **Task B** — Unified sprite resolver (`PokemonDataResolver`) replacing 4 divergent sprite URL implementations *(#235)*
  - [x] **Task C** — `resolvedPokemonProvider` with `keepAlive` caching to eliminate per-scroll provider rebuilds *(#236)*
  - [x] **Task D** — Backend `GET /pokemon/{id}/resolved` endpoint with Showdown + Smogon aggregation and PostgreSQL caching *(#237)*
  - [x] **Task E** — Flutter hybrid integration: `resolvedPokemonProvider` → backend first, Hive offline fallback *(#238)*
  - [x] **Task F** *(optional)* — Frontend lazy-loading and provider hygiene audit post-B+C *(#239)*
  - [x] **Sprite consolidation investigation** — single backend resolver for icons, battle sprites (all gens), HOME artwork, official artwork across all form variants; **decision: self-hosted sprite service** (mirrors PokeAPI/sprites, Showdown, PokeSprite, bamq, koenig on the home server; index + configurable preferences + admin UI; backend fills `SpriteUrlsFull` from it) *(#244)*
    - [x] Sprite service skeleton with self-served files (+ `https` navigation URL fix) *(#353)*
    - [x] Importers: PokeAPI/sprites, PokeSprite, bamq, koenig *(#354)*
    - [x] Showdown importer *(#355)*
    - [x] Index + matcher + unmatched report *(#356)*
    - [x] Lookup API + preferences (seeded from current behaviour; Unown/Xerneas HOME fixes) *(#357)*
    - [x] Backend fills `SpriteUrlsFull` from the sprite service (`SPRITE_SERVICE_URL`, fallback to current builders) *(#358)*
    - [x] Admin web UI: Pokémon browser, preferences, unmatched queue, imports *(#359)*
    - [x] Move client sprite override logic (`cosmeticFormHomeUrlOverrides`, `compactIconUrl`, …) to the backend *(#360)*
    - [x] Delete dead client sprite code (`resolveVersionedSprite`, `gameIdToVersionPath`, `cosmeticSpriteStems`) *(#361)*
    - [x] Sprite service: merge each Pokémon's default form into its base entry (`burmy-plant` → `burmy`; default = form id equal to the Pokémon id, so Xerneas is Active) *(#390)*
    - [x] Sprite admin UI: preferences hub (Defaults, Pokémon overrides, Advanced rules, YAML), per-Pokémon rules, cross-kind pins, preview of every save *(#391)*
    - [x] Sprite service: custom source for hand-picked art (e.g. fan-made Unown A official artwork, with credits) *(#392)*

- [x] **Supabase vs alternatives vs local hosting** — Supabase free-tier project at risk of pausing from inactivity; investigated keep-alive ping, alternative managed Postgres (Neon), and self-hosting alongside the already-self-hosted API; **decision: migrate to Neon** *(#311)*
  - [x] Provision Neon project + database matching current schema *(#313)*
  - [x] Migrate production data from Supabase to Neon *(#314)*
  - [x] Point production `DATABASE_URL` at Neon *(#315)*
  - [x] Update `backend/SETUP.md` and `CLAUDE.md` for Neon architecture *(#316)*
  - [x] Decommission the Supabase project *(#317)*
  - [x] Local Postgres backup target for Neon on the API server *(#323)*

- [x] **Use PokeSprite as a resource for icons** — PokéAPI icon chain mixes 68×68, 40×30 and cropped HD (Scarlet/Violet) canvases so icons render at inconsistent scales; **decision: PokeSprite (Gen 1–8) → bamq/pokemon-sprites (Gen 9) → PokéAPI fallback**, hotlinked at pinned SHAs *(#231)*
  - [x] Icon map generator: PokéAPI names → PokeSprite/bamq icon paths *(#331)*
  - [x] Use PokeSprite/bamq icons in backend + Flutter icon URL builders; team-row slots crop icons to fill the slot *(#332)*
  - [x] Normalise scale of PokéAPI fallback icons — relative-scale lists draw Sword/Shield icons at box-icon pixel scale and fit other fallbacks to half the box *(#333)*
  - [x] Shiny and female box icons from PokeSprite/bamq — team slots honour shiny; female icons only where a real gender difference exists *(#334)*
  - [x] Attribution + README updates for PokeSprite/bamq icons — Settings → About credits sheet, PokéSprite MIT licence on the licence page, pinned-SHA update procedure *(#335)*

- [x] **Move/item/ability/learnset validation architecture** — PS supplementation incorrectly overrides PokéAPI version-group exclusions (e.g. Freeze-Dry on Alolan Ninetales in Gen 9); move heavy validation to backend with frontend offline fallback *(#276)*
  - [x] **Sub-issue A** — `sync_ps_data.py` + infra: `shared/ps_data/` folder, per-gen learnset files with `via_prevo`, TS source for moves/items/abilities, updated Dockerfile/docker-compose *(#278)*
  - [x] **Sub-issue B** — Backend: `LearnsetService` loading per-gen files from `PS_DATA_DIR` *(#279)*
  - [x] **Sub-issue C** — Backend: update `/pokemon/moves` with `gen` param + full consolidation logic *(#280)*
  - [x] **Sub-issue D** — Frontend: update move models, `pokemonMovesProvider`, `validLearnsetProvider`, slot validator refactor *(#281)*
  - [x] **Sub-issue E** — Backend: new `/items`, `/moves`, `/abilities` endpoints *(#282)*
  - [x] **Sub-issue F** — Backend: extend PostgreSQL DB caching to all data endpoints *(#283)*
  - [x] **Sub-issue G** — Frontend: integrate backend catalog endpoints for moves, items, and abilities *(#296)*
  - [x] **Sub-issue H** — Frontend: `withBackendFallback<T>` utility; migrate item/move/ability pickers + list/detail screens *(#297)*

- [x] **Item and misc sprites in the sprite service** — item art (PokeSprite first, PokéAPI fallback) and PokeSprite misc art (ribbons, marks, origin marks, sigils, type icons), keys/preferences/admin UI, backend overlays `/items` sprites and a new `/misc` controller; see `docs/investigation/411-item-sprites.md` *(#411)*
  - [x] Sprite service: item and misc keys and sources (index schema 6) *(#416)*
  - [x] Sprite service: item lookup and preferences *(#417)*
  - [x] Sprite service: item and misc admin API *(#418)*
  - [x] Sprite service: item and misc admin UI *(#419)*
  - [x] Backend: overlay item sprites from the sprite service *(#420)*
  - [x] App: item detail header uses the catalog sprite *(#421)*
  - [x] Item sprite change report and cut-over *(#422)*
  - [x] Sprite service: misc lookup *(#423)*
  - [x] Backend: misc controller (/misc) *(#424)*
  - [x] App: ribbons use /misc/ribbon *(#425)*

- [x] **Ribbon catalog from PokeSprite's misc.json** — replace the hand-written `ribbon_catalog.dart` (made-up Battle Tower Normal–Master, Battle Tree (Super), Once in a Day and Count ribbons) with `/misc/ribbon`'s names and gens, after checking `misc.json` is right; Twinkling Star needs custom art and a key *(#490)*
  - [x] Clean up ribbon IDs stored on team slots and instances: old → new ID map, drop the fake ribbons, migrate app (Drift) and backend (Alembic) together so sync doesn't bring old IDs back *(#491)*
  - [x] Missing ribbons: the catalog is now complete against PKHeX's ribbon tables *(#208)*

- [x] **Team list and team slot fetching** — each slot calls `/pokemon/{id}/resolved` (+ `/varieties`/`/forms` for forms) on every app start, about 500 requests for 44 teams, very slow on Windows; stale-while-revalidate cache, lazy folder teams, base URL in memory + concurrency limit, gated team detail fetches, batch prefetch as a follow-up; see `docs/investigation/451-team-slot-fetching.md` *(#451)*
  - [x] Profile the team screens on Windows vs Linux; decides Task 6 — done, Hive ~0.1% CPU so Task 6 not needed *(#495)*
  - [x] Stale-while-revalidate in `withBackendFallback` for the resolved, varieties and forms providers *(#496)*
  - [x] Build folder teams lazily on the team list (slivers instead of `shrinkWrap`/`Column`) *(#497)*
  - [x] API client: base URL in memory and a `/pokemon/*` request limit *(#498)*
  - [x] Team detail: fetch forms/varieties only for slots with an active form *(#499)*
  - [x] *(Conditional)* Move Hive cache encode/decode off the UI isolate — not needed, profiling showed Hive at ~0.1% CPU *(#500)*
  - [x] *(Conditional follow-up)* Batch `/pokemon/resolved` prefetch for team screens — not needed, startup down to 101 requests in 4.4 s after #497 *(#501)*
  - [x] Team list: replace per-slot loading spinners with a static placeholder (40% of UI CPU on Windows) *(#504)*
  - [x] Sprite image cache holds only 200 entries, so every start downloads all images again: dedicated sprite `CacheManager` with a higher limit, all platforms *(#505)*
  - [x] Stale-while-revalidate: extend a cache entry's expiry when a background refresh finds it unchanged, so entries don't lapse every 7 days *(#510)*

- [x] **Client-built G-Max and HOME artwork URLs** — the team detail card fetches the `-gmax` variety from PokéAPI and builds its HOME artwork URL with `pokemonHomeUrl()` (Mega uses the backend `spriteUrls`), bypassing sprite admin pins (#360 rule); `pokemonHomeUrl`/`pokemonHomeShinyUrl` are also used in slot config, instance picker and move copy *(#493)*
  - [x] G-Max artwork from backend varieties, one shared G-Max lookup for the team list, instance picker, team detail and slot config (G-Max > Mega > form > base) *(#515)*
  - [x] Slot thumbnails (box → team dialog, move/copy sheet) from the team list icon; delete `pokemonHomeUrl`/`pokemonHomeShinyUrl` *(#516)*

- [x] **Client-built sprite URLs in the slot picker and location detail** — slot picker shows `PokemonListEntry.imageUrl` (PokéAPI artwork or a built GitHub URL) though it has `resolved.spriteUrls`; location detail builds Showdown gen 5 URLs from the name; `EvolutionNode.spriteUrl` is unused (#360 rule) *(#517)*

- [x] **Broken links in `/pokemon/{id}/resolved`** — `moves_url`, `smogon_url`, `varieties_url`, `forms_url` and `flavor_text_url` point at `/pokemon/{id}/<x>` routes that don't exist (the real ones are `/pokemon/<x>/{id}`); investigation done: fix the builder, flush the cache once after deploy *(#494)*
  - [x] Fix the `/resolved` navigation links and test them against the routes; flush the cache after deploy *(#531)*

- [x] **Investigate TMs, HMs and TRs** — machine data (one machine per version group: its move and type), per-type disc sprites, whether the backend item catalog needs a refactor (every TM/HM is `gen: 1` today, no move or machine data), and how to make better use of PokéAPI's `/machine` data (today only the app calls it, once per row) *(#467)* — investigation merged (#519), plan in `docs/investigation/467-machine-items.md`
  - [x] Script: generate `shared/machines.json` from PokéAPI CSVs (per item and game: label, move, type at the time, default game) *(#521)*
  - [x] Backend: gen and `display_name` for all items (Showdown → machines → `game_indices`), machine data on items, moves and learnsets *(#522)*
  - [x] Sprite service: PokeSprite type discs per item and game, machine-disc rule, per-game pins *(#523)*
  - [x] Backend: overlay machine sprites on items *(#524)*
  - [x] App: item and move detail use backend machine data, drop the `/machine` calls *(#525)*
  - [x] App: TM numbers in Pokémon learnsets *(#526)*

- [x] **TM/HM/TR follow-ups** (after #467)
  - [x] App: bundle `shared/machines.json` for offline machine data, drop the `/machine` calls *(#538)*
  - [x] Team builder move picker: TM numbers for the format's game *(#539)*
  - [x] Items list: gen filter UI, machine type filter, search by move taught *(#540)*


- [ ] **Import / read Pokémon save files** — read a game save, load its teams and boxes as read-only teams synced to the backend, which can be copied to normal teams; PKHeX as reference *(#176)*
- [x] **Handle the Neon free-plan quota** — the project went over on 2026-12-20 and the API was down until it was moved to the local backup copy by hand. Investigate: usage alerts at ~50% / ~90–95% plus detecting the reset; switching the API to local Postgres before the limit (fresh dump first, so nothing is lost) and back after the reset, copying the local data back to Neon; where it runs (API vs backup runner / db-manager); alternatives: alerts only, local Postgres as the main database, or a paid plan *(#556, investigation: `docs/investigation/556-neon-quota-failover.md`, PR #557)*
  - [x] Neon usage monitor + Discord alerts at 50%/90%, reset detection, `GET /admin/database` *(#558, PR #564)*
  - [x] Switchable database: state file, runtime engine swap, write pause, `POST /admin/database/switch?copy=false`, compose network/volume *(#559, PR #565)*
  - [x] Copy-then-switch between Neon and local (`postgresql-client-18` in the image, dump/restore/row-count check) *(#560, PR #566)*
  - [x] Automatic failover at 90%, sync back on reset, emergency path with manual reconciliation *(#561, PR #567)*
  - [x] Backup runner follows the active database (dumps local to files while local is live) *(#562, PR #568)*
  - [x] Docs: database failover page, backups page update *(#563, PR #570)*
- [x] **Reconcile after an emergency database switch** — merge Neon's rows changed after `stale_since` into the live data (fresh ids for colliding new rows, references updated, review list for rows edited on both sides), and a way to make devices fully resync (e.g. a data epoch in `/sync/pull`) since they track rows by server id *(#569, PR #571: id gap + `POST /admin/database/reconcile`; no device resync needed)*
---

## Deferred / Post-release

- [x] **Android: Gradle 9.3.1+ and unpin Flutter** (#428) — Done in #430: AGP 9.3.1, Gradle 9.5.0, built-in Kotlin; file_picker 13, package_info_plus 10, workmanager 0.10; CI pinned to Flutter 3.50.1
- [x] **Linux: upgrade `tray_manager` for Ubuntu 26.04** (#429) — Done in #436: tray_manager 0.9.2 native API (nativeapi, no libayatana); CI and Flatpak no longer build or bundle libayatana; `build-linux` stays on `ubuntu-24.04` on purpose for the lower glibc baseline
- [x] **Migrate to the `material_ui` package** (#431) — Done in #440: 59 imports switched to `package:material_ui/material_ui.dart`; go_router 18, cached_network_image 4, shimmer 4 (built on material_ui); also fixed web startup crashing where the browser lacks the Notification API (`flutter run` since Flutter 3.50). Dependencies updated to latest in #444 (except window_manager 0.7, #442)
- [x] **`FilePicker.pickDirectory()` for the PS folder picker** (#432) — Done in #445: Browse uses `pickDirectory()`; `PsExportService.directoryPathFromUri()` converts the URI back and drops the trailing separator `Uri.directory` adds, so the stored path is unchanged
- [x] **Sprite service: upgrade Pillow to 13.0.0** (#441) — Done in #446: fixes all 43 Dependabot alerts (5 critical) on Pillow 12.3.0; no 13.0.0 breaking change touches the APNG → WebP importer
- [x] **Upgrade `window_manager` to 0.7** (#442) — Done in #447: native API (`Window`; close listener cancels and hides for minimize-to-tray, `window.close()` to quit); `TrayService` owns the window; the native API has a web stub, so no conditional import was needed
- [x] **Replace `FirebaseMessaging.getToken()`** (#443) — Done in #448 by dropping push on web instead: the web token was fetched and discarded and the backend only sends to the `app-updates` topic, so web never received a push but always asked for permission; `FcmService.isSupported` is false on web, `firebase-messaging-sw.js` removed
- [x] **Web: browsers keep serving an old build from cache** (#449) — Done in #450: `--web-content-hash` build; `firebase.json` serves everything `no-cache` and only `main.dart.<hash>.js` and `assets/**` as `immutable` (verified live); bootstrap inlined in `index.html`; no update checks on web

- [ ] **Legends Z-A and Champions support** — Pokémon, items, Mega Evolution, stats, formats, filters, moves and slot configuration for both games *(#175)*
- [ ] **G-Max moves in move list + detail** — G-Max moves (`g-max-*`) are currently accessible via the moves browser but don't appear in PokéAPI's learned-by lists; source from PS/Bulbapedia data and surface them as a filterable category in the move list and as a distinct section in Pokémon detail Moves tab *(#198)*
- [ ] **PS sync: live directory watch** — `Directory.watch()` + three-way conflict resolution (PS file mtime vs local `updated_at` vs remote `updated_at`) *(#199)*
- [ ] **Contest moves toggle** — contest move mode in slot config; separate 4-move picker showing contest information (appeal, jam, type) per move *(#200)*
