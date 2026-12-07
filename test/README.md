# test/

Automated test suite. Three layers: unit, widget, and integration.

---

## Structure

```
test/
├── unit/                           # Pure Dart — no Flutter framework dependency
├── widget/                         # Flutter widget tests — in-memory Drift DB
├── integration/                    # Multi-layer tests against real Drift DB
├── services/                       # API client, backend repository + models, catalog, PS data, withBackendFallback
├── features/                       # Per-feature provider / widget tests
├── fixtures/                       # Recorded backend responses (misc_ribbon.json: /misc/ribbon, #425)
└── helpers/                        # Shared test utilities
```

---

## Running Tests

```bash
# All tests
flutter test

# By layer
flutter test test/unit/
flutter test test/widget/
flutter test test/integration/

# Single file
flutter test test/unit/stat_calculator_test.dart

# With coverage
flutter test --coverage
genhtml coverage/lcov.info -o coverage/html
```

---

## Unit Tests (`test/unit/`)

Pure logic tests — no Flutter, no Drift, no network.

| File | Tests | What it covers |
|------|-------|---------------|
| `stat_calculator_test.dart` | ~20 | Gen III+ stat formula for HP and non-HP stats; edge cases (min/max EVs, neutral/boosting/lowering natures) |
| `showdown_export_test.dart` | ~20 | `buildShowdownExport()` — Showdown text format, EV zero-omission, shiny flag, nickname handling, Happiness/Gigantamax/Tera Type lines |
| `ps_import_parser_test.dart` | ~15 | `parsePsTeam()` — nature line parsing (real PS syntax + legacy prefix), Gigantamax/Tera Type/Happiness parsing, period-stripping in species names |
| `ps_directory_uri_test.dart` | 8 | `PsExportService.directoryPathFromUri()` — the `pickDirectory()` URI round-trips to the same path (spaces, non-ASCII, `#`/`%`, UNC, drive and POSIX roots); non-file URIs give null |
| `sync_service_test.dart` | ~25 | Push drain (happy path, retry, discard after 5), pull merge (create/update/delete), conflict resolution (local newer / remote newer / remote deleted) |
| `background_sync_test.dart` | 3 | `runBackgroundSync()` (#479): signed in it pushes queued ops and pulls using the stored base URL and token; signed out (null or empty token) it does nothing and leaves the queue |
| `format_models_test.dart` | ~20 | `GameFormat.fromJson()`, `GenerationMechanics.forGen()`, `PsMoveEntry`/`PsItemEntry`/`PsAbilityEntry` parsing |
| `form_filter_test.dart` | ~55 | `filterFormChips()` — regional variants, Mega, Gigantamax, alternate forms; `varietyNamesForFormChips()` — default-variety stand-in only when the source list doesn't already carry one |
| `pokedex_filter_test.dart` | 2 | `kGameToPokedexNames` — every game maps to a regional dex PokéAPI has (snapshot of its 35 dex names); BDSP uses `original-sinnoh` (#384) |
| `dynamax_test.dart` | — | `resolveMaxMove()` — Max Move resolution; `gmaxVarietyFor()` (#515): the default variety's and the active battle form's `-gmax` (Urshifu Rapid Strike, Toxtricity Low Key, not the first listed), null for no G-Max, no varieties or a species that can't Gigantamax |
| `z_moves_test.dart` | — | `resolveZMove()`, `gmaxMoveForSpecies()`, exclusive Z-move lookup |
| `pokemon_data_resolver_test.dart` | — | `resolvePokedexImageUrl()` and `cosmeticFormArtworkUrl()` read only the backend's `SpriteUrlsFull` (variety Mimikyu-Busted, form entry Shellos-East, female form, Unown's pinned artwork, sprite mode per gen) (#360) |
| `pokemon_data_registry_test.dart` | — | `PokemonDataRegistry.initialize()` — parses `shared/pokemon_registry.json` (and checks it has no sprite URL override maps or versioned-sprite maps, #360, #361) and loads the `boxIcons` map (incl. the shiny female Indeedee icon, #334); every version group name is PokéAPI's (checked against `shared/machines.json`), BD/SP is `brilliant-diamond-shining-pearl` (#539) |
| `resolved_pokemon_cache_test.dart` | 3 | `ResolvedPokemon` / `PokemonEntry` cache round-trip keeps the base and shiny official artwork URLs; entries cached without `official_artwork_url` take it from `sprite_urls` |
| `resolved_pokemon_provider_test.dart` | — | `resolvedPokemonProvider` — Hive cache → backend → PokéAPI fallback ordering |
| `linkable_slots_provider_test.dart` | 4 | `linkableSlotsProvider` — regional-form (Alolan/Galarian/etc.) cross-species matching by suffix, single-form branch fallback, plain same-species linking |
| `icon_scale_test.dart` | 13 | Icon scale normalisation (#231, #333): `opaqueBounds()` alpha bounding box used to crop icon padding; `iconSourceOf()` classification (box icon / Sword/Shield / koenig / other, upstream and self-hosted #358); `IconLayout.destinationSize()` for fill, relative-fallback and Sword/Shield pixel-scale layouts; `IconLayout.cropTop` turning a koenig icon into a box icon |
| `team_list_view_test.dart` | 33 | `TeamListView` defaults, `TeamListViewNotifier.setSort()` direction rules, `buildTeamListSections()` — folder / folder-name / team-name / format / last-updated sorts both directions, search on team and folder names, folder (incl. "No folder"), format (incl. "No format") and kind filters, empty-folder hiding, missing-folder teams (#460); `toJson`/`fromJson` round trip and bad input, remember off by default, save on toggle + debounced saves, restore without search text and with deleted folders dropped, user change before load wins, toggle off clears (#461); tag filter by own or folder tags, "Untagged", tag sort groups (a team under each tag, Untagged last, both directions, only picked tags when filtering), restored view drops deleted tags, deleting a tag drops it from the filter (#464) |
| `client_sprite_urls_test.dart` | 2 | #360 rule: a scan of `lib/` fails on any HOME artwork path (`other/home`, `sprites/home/`) outside the offline builder `sprite_url_builder.dart` (#516), and on any Showdown or PokeAPI GitHub sprite host outside the four offline fallbacks (#517) |
| `sprite_cache_manager_test.dart` | 8 | Image disk cache (#505): `SpriteCacheManager` holds ≥ 2,000 images for ≥ 365 days under its own key; `clearLegacyImageCacheWith()` empties the old index and deletes the `libCachedImageData` temp folder (orphans included, the new cache's folder untouched), copes with the folder already gone, and still deletes it when emptying the index fails, without throwing; `FallbackNetworkImage` loads through it; a scan of `lib/` fails on any `CachedNetworkImage` / `CachedNetworkImageProvider` without `cacheManager: SpriteCacheManager.instance` and on any `NetworkImage` / `Image.network` |
| `fallback_network_image_web_render_test.dart` | 3 | Web loader per URL (#358 follow-up): `webRenderMethodFor()` picks `HttpGet` for `.gif` and `.webp` URLs (so animated front sprites keep their frames) and the `<img>` loader for everything else; `FallbackNetworkImage` passes it to each `CachedNetworkImage` |
| `cosmetic_form_label_test.dart` | 45 | Form labels: `cosmeticFormLabel()` (title case, Unown letters, punctuation, Vivillon patterns, female forms), `cosmeticFormLabels`/`cosmeticVarietyNames` from the registry, `shortFormLabel()`/`shortBaseFormLabel()`, and every `baseFormNameOverrides` key being a real PokéAPI default variety name |
| `cosmetic_forms_provider_test.dart` | 1 | `cosmeticFormsProvider`: one failing `/pokemon-form/{name}` fetch drops only that form instead of failing the whole list |
| `evolution_chain_builder_test.dart` | 38 | `isRegionalVariety()`, `regionalSuffixOf()` (incl. compound forms), `chainHasFormDetails()`, `formSuffixForSpecies()`, `buildFormChain()` for the default and Galarian chains (Zigzagoon → Obstagoon), `formLabel()`/`shortFormLabel()`, `computeBaseFormLabel()` |
| `pokedex_form_filter_test.dart` | 27 | `battleMeaningfulForms()` — regional forms, Rotom appliances, Meowstic-F, Urshifu, Lycanroc kept; default variety, Megas, cap Pikachu and Eternamax excluded; plus the registry's `cosmeticVarietyNames` |
| `form_data_test.dart` | 6 | `PokemonDataRegistry.psFormExceptions`: Showdown → PokéAPI names for the Ogerpon masks; unknown names give null; keys are lowercase and hyphenated |
| `form_descriptor_test.dart` | 11 | `FormDescriptor.effectiveApiName` — base species, variety form, Mega from the held stone (`kMegaStoneMap`), and no Mega without a matching stone |
| `ps_form_resolver_test.dart` | 8 | `resolveFormFromVarieties()` — exact match, forward and reverse prefix (`ogerpon-wellspring` → `-mask`, `necrozma-dawn-wings` → `necrozma-dawn`), last-segment match (`maushold-four`), and which rule wins |
| `ps_import_overrides_test.dart` | 7 | PS import dialog overrides: `resolveTeamName()` (override, trimmed, else parsed) and `resolveFormatId()` |
| `db_maintenance_relink_test.dart` | 12 | `DatabaseMaintenanceRepository.relinkOrphanedDescendants()` — orphaned instances' children re-parented to the nearest linked ancestor (or made roots) across chains, branches and runs of orphans; no instance deleted |
| `pokemon_instance_relink_chain_test.dart` | 40 | `PokemonInstanceRepository.relinkOrphanedChain()` after an unlink or slot removal — children of orphaned instances (soft-deleted slots count as orphaned) re-parented to the nearest linked ancestor, `pokemon_instance:update` sync ops queued for re-parented instances that have a `remoteId`, the return value; and `deleteOrphanedInstances()` |

---

## Widget Tests (`test/widget/`)

Flutter widget tests pumped via `pumpTestApp()`. Each test:
1. Opens a fresh in-memory Drift DB
2. Seeds required data
3. Pumps the screen under test inside a full ProviderScope + GoRouter
4. Asserts on the rendered widget tree

| File | Tests | What it covers |
|------|-------|---------------|
| `teams_screen_test.dart` | 29 | Empty state, FAB, folder name, team name, multiple teams, team under folder, offline indicator, folder reorder buttons; search/filter/sort (#460): no search bar when empty, search by team and folder name, reordering hidden outside the default view, "No teams match" + Clear filters, kind and "No folder" filters, team-name sort with folder captions; opens with the saved view when remembering is on (#461); tags (#464): chips on tile and folder header, Tags filter via folder tags, Tags sort headers, "Tags…" creates and assigns a tag inline, Manage tags button; lazy folders (#497): off-screen folder teams aren't built (default and filtered view), drag-reorder within a folder, team dropped on another folder, folder dropped on another folder's header, collapse/expand |
| `ribbon_avatar_test.dart` | 13 | The ribbon catalog (`shared/ribbons.json`, #490) against `test/fixtures/misc_ribbon.json` (the real `/misc/ribbon`) and `sprites/app/index/misc_extra.json`: every ribbon's name matches, only the 5 extra ribbons lack art, 106 unique ribbons in 7 categories, no never-distributed ribbons, PKHeX gens, every pre-#490 ID is mapped or retired (never both), old IDs resolve. Ribbon images (#425): the category JSON round-trips; `RibbonAvatar` shows the image, and the fallback icon for a ribbon without art, a retired one, while loading and when `/misc/ribbon` fails |
| `slot_thumbnail_test.dart` | 2 | Slot thumbnails (#516): the box → team "Select Pokémon for Team" dialog and the move/copy sheet's occupied target slot show `TeamSlotThumbnail` with the team's format, empty slots keep the add icon |
| `slot_picker_location_sprites_test.dart` | 2 | Backend sprites (#517): a slot picker tile shows the resolved front sprite (`gameFront`), not a client-built GitHub URL; location encounters show the resolved icon for the id in the PokéAPI URL (a regional form by its variety id), never a Showdown URL |
| `slot_config_gmax_test.dart` | 3 | Slot config G-Max (#515): the header shows the backend `-gmax` variety's art (and its shiny art) with no `pokemonByNameProvider` call; with the factor but G-Max off, no G-Max art and the switch (not "Loading form…") shows |
| `slot_config_ribbons_test.dart` | 3 | Slot config ribbons with the #490 catalog: pre-#490 IDs show as their ribbon (Hoenn contest, not Sinnoh) and retired ones are dropped (#491); Save writes the new IDs; an unknown ID is listed apart and can be removed |
| `manage_tags_screen_test.dart` | 4 | `ManageTagsScreen` (#464): empty state + create from the FAB, rename clash refused with a snackbar, recolour, delete confirmation with usage count strips the tag |
| `team_slot_sprite_test.dart` | 2 | `TeamSlotSprite` loading state (#504): a plain slot and a form slot, with backend data that never arrives, show a static icon-sized box (no `CircularProgressIndicator`) and settle |
| `item_detail_header_test.dart` | 6 | Item detail header (#421): the catalog's icon, PokéAPI's while the entry loads or fails; title: the catalog's name (`TM112`), else PokéAPI's English name, else the title-cased slug |
| `machine_cards_test.dart` | 8 | TM/HM/TR cards (#525): item detail shows each game newest first with move, type (`???` for Curse in Gen 2) and disc, for a TM, an HM and a TR; discs load through the sprite cache; move detail shows each game's machine label and its disc from the item's catalog entry (none while that entry fails); an offline-built entry (no discs) shows its rows with placeholder discs, and no catalog entry at all shows no card (#538) |
| `team_detail_screen_test.dart` | 4 | Team name in AppBar, empty team, format label, AppBar action icons |
| `gmax_sprite_test.dart` | 7 | G-Max from the shared lookup (#515): the team list icon (`TeamSlotSprite`) shows the `-gmax` icon for Charizard, Urshifu Rapid Strike (its own, not the first listed) and Toxtricity, the base icon with G-Max off; the instance picker shows a form slot's G-Max (Toxtricity Low Key), shiny G-Max art, the base art with G-Max off |
| `team_detail_slot_fetch_test.dart` | 10 | Slot card forms/varieties requests (#499): a plain slot, and one with the G-Max factor but G-Max off, request neither; a variety form (Rotom-Wash) still shows its types and sprite; a form-entry cosmetic (Shellos East) still shows its sprite without `pokemonByNameProvider`; a Mega (Rayquaza, by Dragon Ascent) requests varieties only and shows the Mega art; G-Max art from backend varieties (#515): Charizard (and shiny), Urshifu Rapid Strike and Single Strike, Toxtricity Low Key, never `pokemonByNameProvider` |
| `pokemon_detail_screen_test.dart` | 8 | Renders without crash, Pokémon name, tab bar, stats section; Moves tab TM numbers (#526): the selected game's TM per move sorted by number with Showdown rows last, another game's numbers with TMs before HMs, no TM column for a game without machine data, game chips in release order with short labels (BD/SP) |
| `items_list_filters_test.dart` | 8 | Items list filters (#540): gen filter, machine type filter (newest game's type only), search by move taught in any game, `shownMachine`; the machine row's move and type, the Gen chip, the type row only under Machines (leaving the pocket clears it), a move search shows the matched game's move |
| `slot_config_tm_badges_test.dart` | 5 | Team builder TM numbers (#539): `machineVersionGroupFor` (sv, gen 8, USUM, BD/SP → `brilliant-diamond-shining-pearl`), `machineItemsFor`, the slot row badge (TM067), the move picker badge (TM125), no format → no badges |
| `slot_config_ev_iv_test.dart` | 6 | Renders without crash, Save button, EV overflow snackbar, EV total display, IV defaults, female header falls back to the backend `home_female` (#360) |
| `form_picker_sheet_test.dart` | 7 | `FormPickerSheet`: title and labels, tapping a form or the base form calls `onSelect`, many forms render, a cosmetic form tile works, and the base tile makes no `pokemonByNameProvider` call |

**Key helper**: `pumpTestApp(tester, screen, db: db, extraOverrides: [...])` in `helpers/test_app.dart` — wraps the screen in a minimal `ProviderScope` + `GoRouter` + `MaterialApp.router`.

**Timer cleanup pattern** — each test ends with:
```dart
await tester.pumpWidget(const SizedBox());
await tester.pump(const Duration(milliseconds: 1));
```
This disposes the Drift stream subscriptions during the test body (before `_verifyInvariants()` checks for pending timers).

---

## Integration Tests (`test/integration/`)

Tests that exercise multiple layers together against a real in-memory SQLite database.

| File | Tests | What it covers |
|------|-------|---------------|
| `crud_flow_test.dart` | ~15 | Create folder → team → slot; rename; soft-delete; cascade delete |
| `sync_conflict_test.dart` | ~12 | Last-write-wins (local newer wins, remote newer wins), remote delete propagation, folder cascade, instance chain updates |
| `tag_sync_test.dart` | 19 | Tags (#463): `TagRepository` (name reuse/validation/clash, reorder, assignment, delete strip, folder rename keeps tags); push (tag created and assigned in one batch, remote vs client ids, heal of an unsynced tag, deleted tag dropped, update flags, duplicate folded in); pull (tags first + id translation, last-write-wins, remote delete strip, adopting a pending tag, server without tags) |
| `migration_v13_test.dart` | 2 | v12 → v13 upgrade on a file DB: adds `tags` and `tag_ids`, keeps rows, tolerates a dev build that already has them |
| `migration_v14_test.dart` | 4 | v13 → v14 upgrade on a file DB (#491): slot and instance ribbon IDs rewritten (old → new, retired dropped, duplicates merged, today's and unreadable text untouched); a fresh v14 DB; the frozen maps match `shared/ribbons.json`; `normalizeRibbonJson` keeps order and unknown IDs |

---

## Services Tests (`test/services/`)

Tests for the Flutter-side service layer: backend-resolved Pokémon data, catalog, API client, PS data and `withBackendFallback` (see [`lib/services/README.md`](../lib/services/README.md#pokemon_resolved)).

| File | What it covers |
|------|---------------|
| `models_test.dart` | `AbilityInfo`, `MoveLearnDetail` (incl. `machine`, #526), `MoveSummary`, `SpriteUrlsFull`, `PokemonResolvedBackendResponse` JSON parsing and `toPokemonEntry()` (incl. the shiny official artwork)/`toPokemonSpeciesEntry()`/`toCosmeticForms()` conversion |
| `pokemon_backend_repository_test.dart` | HTTP calls to `GET /pokemon/{id}/resolved` and sub-endpoints |
| `self_hosted_sprites_test.dart` | Sprite service URLs (#358): `upstreamSpriteUrl()` for each git source (same commit; an animated PNG's WebP copy maps back to the PNG) and Showdown, relative URLs, non-self-hosted URLs; `withUpstreamFallbacks()` order, upstream first while `SpriteHostHealth` has the host down and back after the cooldown |
| `sprite_url_builder_icon_test.dart` | Icon URL selection after the upstream removal of `generation-viii/icons` (#327): `iconUrlCandidates()` folder chain (incl. legacy-URL rewrite and `female/`), `buildIconUrl()`, `apiIconUrl()` preference order; box icons (#332): `BoxIconMap` lookup, priority over the PokéAPI icon for base/Mega/G-Max/variety/Gen 9/form-entry cosmetic, PokéAPI fallback for uncovered names (Z-A Mega, Unown-B); shiny/female box icons (#334): `BoxIconMap` variants, `iconShiny`/`iconFemale`/`iconFemaleShiny` from the map, PokéAPI female ignored for covered names, uncovered names keep PokéAPI female + shiny front sprite, form-entry shiny |
| `sprite_url_builder_gen6_test.dart` | Gen 6 battle-sprite fallbacks: PokéAPI's renamed `omega-ruby-alpha-sapphire` folder and response key (#375), and Showdown shinies from `dex-shiny/` since there's no `gen6-shiny/` (#369) |
| `resolved_pokemon_provider_test.dart` | `resolvedPokemonProvider` overriding `pokemonResolvedCacheProvider`/`pokemonBackendRepositoryProvider` to exercise the PokéAPI fallback path without Hive or a live backend; female form entries carry the base `home_female` as artwork (#360); a second session renders the cached entry at once and rebuilds with the backend's changed data after the background refresh, with one backend call (#496) |
| `api/api_client_test.dart` | `ApiClient` (#498), through a fake `HttpClientAdapter`: the base URL is read from the database once and then follows a settings change; at most `kMaxConcurrentPokemonRequests` `/pokemon/*` GETs in flight with the rest following; a failed request frees its slot; `/sync/*` and non-GET requests aren't held |
| `ps_data/ps_data_machines_test.dart` | The bundled `shared/machines.json` (#538), loaded from the real asset (fails if `pubspec.yaml` stops bundling it): `machineItem()` (label, kind, first gen, every game), `machineFor()`/`machinesForMove()`/`versionGroupGen()`, and `withMachineItems()` filling an offline learnset's machine rows (`tm24`) |
| `catalog/catalog_offline_merge_test.dart` | Offline catalog builders: Conquest abilities and data cards excluded; item gen and name (#522); machines from the bundled data (#538): a TM's kind and every game's move and type with no disc, the machine's first gen over glitch `game_indices` (TM51), none for other items, a move's machines |
| `util/backend_provider_utils_test.dart` | `withBackendFallback`: cache read/write failures never lose a result, a malformed entry is a miss, cache then offline fallback, `BackendUnavailableException`; stale-while-revalidate (#496): a fresh entry returns without waiting, a changed payload is cached and calls `onRefreshed`, an unchanged one writes nothing for an entry from the last day and gets a new 7-day expiry (same payload, no `onRefreshed`) for an older one, which is then served from the cache next session (#510), once per key per session, a failed refresh keeps the cache, an expired entry and `revalidate: false` still wait for the backend, at most `kMaxConcurrentRevalidations` refreshes at once |
| `catalog/catalog_backend_repository_test.dart` | `PokemonBackendRepository`'s catalog calls (`fetchCatalogMoves`/`Move`, `Items`/`Item`, `Abilities`/`Ability`): parsed responses on 200, an error otherwise |
| `catalog/catalog_models_test.dart` | `BackendMoveEntry`, `BackendItemEntry`, `BackendAbilityEntry` `fromJson`/`toJson` round trips; machine fields (#525), and entries cached before #522 parse with none |

---

## Feature Tests (`test/features/`)

| File | What it covers |
|------|---------------|
| `abilities/abilities_provider_test.dart` | Abilities list provider |
| `items/items_provider_test.dart` | Items list provider |
| `moves/moves_provider_test.dart` | Moves list provider |
| `settings/credits_sheet_test.dart` | Credits list names every icon source and the trademark notice; every credit URL is https; `registerThirdPartyLicenses()` adds PokéSprite's MIT licence (#335) |
| `settings/docs_tile_test.dart` | The *Documentation* tile shows its title and subtitle and opens `kDocsUrl`; the URL is the GitHub Pages site over https (#403) |

`test/widget_test.dart` is an empty placeholder left from the project template; it has no tests.

---

## Helpers (`test/helpers/`)

| File | Exports | Purpose |
|------|---------|---------|
| `test_app.dart` | `pumpTestApp()` | Minimal widget harness: ProviderScope with DB + auth + connectivity overrides, GoRouter with stub routes |
| `test_database.dart` | `openTestDatabase()` | Returns `AppDatabase(NativeDatabase.memory())` — fully isolated, no file system |
| `gmax_fixtures.dart` | `kGmaxTestVarieties`, `kGmaxTestDefaultNames`, `gmaxTestSprites()` | Backend varieties for Charizard, Urshifu and Toxtricity shaped like prod's `/pokemon/varieties/{id}` (#515); each URL names its variety (`https://s/<name>[-shiny].png`) |

### pumpTestApp signature

```dart
Future<void> pumpTestApp(
  WidgetTester tester,
  Widget screen, {
  required AppDatabase db,
  String? authToken,           // null = logged out
  List<dynamic> extraOverrides = const [],
})
```

Standard overrides always applied:
- `appDatabaseProvider` → the provided in-memory DB
- `authTokenProvider` → `authToken` (null by default)
- `isOnlineProvider` → `Stream.value(false)` (offline by default)
