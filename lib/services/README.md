# lib/services/

Cross-feature services. These are pure logic / IO layers — no Flutter widgets, no direct UI dependencies.

---

## `api/`

Thin wrappers around Dio for backend communication.

| File | Class | Purpose |
| ---- | ----- | ------- |
| `api_client.dart` | `ApiClient` | Dio instance; injects `Authorization: Bearer <token>` header on every request; base URL from `AppConfigs`, read once and then kept in memory, following the setting via `watchApiBaseUrl()` (#498); `GET /pokemon/*` capped at `kMaxConcurrentPokemonRequests` (6) in flight, the rest queued in order and a slot freed on response, error or cancel; other requests aren't held (#498); a 401 on a request that carried a token calls `expireSession` (signs out, #438) |
| `auth_api.dart` | `AuthApiClient` | `login(email, password)`, `register(email, password)` — returns JWT token |
| `team_sync_api.dart` | `TeamSyncApi` | `push(ops)` → `SyncPushResponse`, `pull(since)` → `SyncPullResponse` |

---

## `connectivity/`

| File | Provider | Output |
| ---- | -------- | ------ |
| `connectivity_provider.dart` | `isOnlineProvider` | `Stream<bool>` via `connectivity_plus`; emits `false` on no connection |

Used by `SyncService` to gate sync attempts and by `TeamsScreen` to show the offline banner.

---

## `firebase/`

| File | Purpose |
| ---- | ------- |
| `fcm_service.dart` | `FcmService.init()` — initialises Firebase, asks for notification permission and subscribes to the `app-updates` topic the backend's `/admin/notify-update` pushes to. Never throws: a failure is logged and the app starts anyway. `isSupported` is true only on Android, iOS and macOS (Windows/Linux poll GitHub Releases; web has no push, #443); gate `FirebaseMessaging` calls on `isReady` |

---

## `format/`

Format (Layer 1 metadata) management and slot validation. Slimmed to
formats-only — PS learnset/item/ability/event data and its Hive-backed
update-checking loop moved to [`ps_data/`](#ps_data) once the backend started
merging that data server-side for every provider that used to read it here
(see [`ps_data/`](#ps_data) and [`util/`](#util) below).

| File | Purpose |
| ---- | ------- |
| `format_service.dart` | Loads `assets/data/ps/formats.json`; exposes `formats`/`formatsOfType()`/`formatById()`/`mechanicsForGen()` |
| `format_models.dart` | `GameFormat`, `GenerationMechanics`, plus the (now `FormatService`-independent) `PsMoveEntry`/`PsItemEntry`/`PsAbilityEntry`/`PsEventEntry` model classes; `machineVersionGroupFor(format)` (the game whose TM numbers a format uses: its own game, else the gen's last version group) and `machineItemsFor(moves, vg)` (move → machine item, #539) |
| `format_providers.dart` | Riverpod: `formatServiceProvider`, `allFormatsProvider`, `generalFormatsProvider`, `gameFormatsProvider`, `slotValidationProvider` |
| `slot_validator.dart` | `validateSlot()`/`validateSlotSync()` → `SlotValidation` (per-move/item/ability legality flags). Takes gen-filtered `List<BackendAbilityEntry>`/`List<BackendItemEntry>` (from `abilitiesListProvider`/`itemsListProvider`) instead of a `FormatService` — move legality reads straight off the backend-resolved `MoveSummary` list, which already has PS learnset data merged in server-side |

### Key methods

| Method | Returns | Description |
| ------ | ------- | ----------- |
| `formats` | `List<GameFormat>` | All available formats |
| `formatsOfType(type)` | `List<GameFormat>` | Formats filtered by `FormatType.general`/`.game` |
| `formatById(id)` | `GameFormat?` | Look up a format by its PS ID |
| `mechanicsForGen(gen)` | `GenerationMechanics` | Which mechanics exist (abilities, held items, Z-crystals, etc.) |

---

## `pokeapi/`

PokéAPI integration with Hive TTL cache.

| File | Purpose |
| ---- | ------- |
| `poke_api_client.dart` | Dio configured for `https://pokeapi.co/api/v2` |
| `poke_api_repository.dart` | `fetchPokemon(id)`, `fetchPokemonSpecies(id)`, `fetchPokemonByName(name)`, `fetchPokemonEncounters(id)`, `fetchMove(name)`, `fetchItem(name)` |
| `poke_api_cache.dart` | Hive box wrapper; TTL = 24h for list data, 7d for detail data |
| `poke_api_providers.dart` | `pokeApiRepositoryProvider` (injectable in tests via override) |
| `models/` | JSON models, one file each: `PokemonEntry` (+ `PokemonMoveSlot`), `PokemonSpeciesEntry` (+ `PokemonVariety`, flavor text), `PokemonFormEntry`, `PokemonListEntry`, `EncounterEntry`, `EvolutionChainLink`/`EvolutionNode`, `MoveEntry`, `ItemEntry`, `AbilityEntry`, `TypeEntry` |

`PokeApiRepository` keeps an in-memory map per entity type (`_pokemonById`, `_speciesById`, `_abilityByName`, `_evolutionChainById`, `_formByName`, `_moveByName`, `_itemByName`) layered on top of the Hive cache, so repeat lookups of the same Pokémon/move/item/ability skip re-parsing the cached JSON. Item-pocket filtering (`lib/features/items/providers/items_provider.dart`'s `_kCategoryToPocket`) no longer goes through this repository at all — it derives pocket membership from each catalog entry's own `category` field via a static, verified PokéAPI category→pocket map, so it works identically online and offline with no live `/item-pocket` fetch.

---

## `pokemon_resolved/`

Backend-resolved Pokémon data infrastructure — the Flutter-side counterpart to the backend's `/pokemon/{id}/resolved` aggregation endpoint (see the [Backend API reference](https://kwasiasante.github.io/PokeTeamDex/reference/backend/)). Provides the cache, repository, and models that other layers build on; the merging provider that consumers actually `watch()` lives in `lib/features/pokedex/` (see below), not here.

| File | Purpose |
| ---- | ------- |
| `models.dart` | `AbilityInfo`, `MoveLearnDetail` (+ `viaPrev`/`prevo` fields, and `machine`: the TM/HM/TR item for a PokéAPI `machine` row, #522/#526), `MoveSummary`, `LearnsetSupplementMove`, `SpriteUrlsFull`, `VarietyBackendData`, `FormBackendData`, `PokemonResolvedBackendResponse` — typed models for the backend response, plus `toPokemonEntry()`/`toPokemonSpeciesEntry()`/`toCosmeticForms()` converters |
| `pokemon_backend_repository.dart` | `PokemonBackendRepository` — HTTP calls to `GET /pokemon/{id}/resolved` and the `varieties`/`forms`/`smogon`/`moves`/`flavor-text` sub-endpoints; `fetchMoves(id, {gen})` accepts an optional gen param and parses the backend's gen-keyed dict response |
| `pokemon_resolved_providers.dart` | `pokemonBackendRepositoryProvider`, and lazy-loaded sub-resource providers (`pokemonMovesProvider({id, gen?})`, `pokemonVarietiesProvider`, `pokemonFormsProvider`, `pokemonFlavorTextProvider`, `validLearnsetProvider({id, gen})`) — each wraps [`withBackendFallback`](#util). Offline, `pokemonMovesProvider` fills each PokéAPI `machine` row's TM (`withMachineItems()`, from the bundled `shared/machines.json`, #538) like the backend |
| `self_hosted_sprites.dart` | Self-hosted sprite URLs (#358). `upstreamSpriteUrl()` maps a sprite service URL (`…/files/<source>/<revision>/<path>`) to the same file upstream: GitHub at the same commit for the git sources (byte-identical), Showdown for `showdown`. `withUpstreamFallbacks()` puts that copy after each self-hosted URL (before it while `SpriteHostHealth` has the host marked down: one failed self-hosted image puts upstream first for 60 s, so a server outage doesn't cost a connect timeout per image). `FallbackNetworkImage` applies it to every URL list. |
| `sprite_url_builder.dart` | Offline-fallback sprite-URL construction mirroring the backend's `pokemon_resolver.py` (`_build_variety_sprite_urls`/`_build_base_sprite_urls`/`_build_form_sprite_urls`/`_build_pokeapi_sprite_url`/`_build_showdown_sprite_url`/`_build_icon_url`/`_to_showdown_name`). `buildVarietySpriteUrls()` is shared by the base Pokémon and each variety (both have a raw PokéAPI `sprites` object); Icons: a `BoxIconMap` (from `shared/pokesprite_icons.json`, passed as `boxIcons`) is tried first — pinned PokeSprite (Gen 1–8) / bamq (Gen 9) box icons on one 68×56 canvas, keyed by the Pokémon/form name (#231, #332), and its `shiny`/`female` variants feed `iconShiny`/`iconFemale`/`iconFemaleShiny` (#334); both repos are pinned to commit SHAs (update procedure: [scripts/README.md](../../scripts/README.md#updating-a-pinned-sha)); names it doesn't cover fall through to the PokéAPI chain: `buildIconUrl()` targets `generation-viii/sword-shield/icons` for gen 8+/no gen, `apiIconUrl()` picks the first icon PokéAPI returns (Sword/Shield → gen VII → Scarlet/Violet), and `iconUrlCandidates()` expands any icon URL — including stale cached `generation-viii/icons` ones, a folder deleted upstream (#327) — into that same ordered folder chain for `FallbackNetworkImage`. Those folders don't share a scale, so `iconSourceOf()` classifies a URL (box icon / Sword/Shield icon / koenig icon / other) for `FallbackNetworkImage`'s `IconScale.relative` normalisation (#333), for upstream URLs and the sprite service's `/files/<source>/` copies alike (#358). This file still builds upstream URLs only: it's the backend-down fallback, unchanged by the sprite service. `buildFormSpriteUrlsProbed()` HEAD-probes constructed HOME/official-artwork URLs for cosmetic form-entries, which have no `sprites` object of their own — same probing behaviour as the backend's `_fetch_forms` |

Backend-response caching moved from a dedicated `PokemonResolvedCache` Hive
wrapper to the shared `backend_fallback_cache` box owned by
[`util/backend_provider_utils.dart`](#util) — see that section for the
fresh/stale/offline contract every provider here follows.

### Where `resolvedPokemonProvider` lives

The provider most screens actually consume, `resolvedPokemonProvider` (`FutureProvider.family`, `keepAlive`), and its return type `ResolvedPokemon`, live in the `pokedex` feature module rather than here — see [`features/README.md` → pokedex](../features/README.md#pokedex):

- `lib/features/pokedex/models/resolved_pokemon.dart` — `ResolvedPokemon`: merges `PokemonEntry` + `PokemonSpeciesEntry` + cosmetic forms + `SpriteUrlsFull` (+ optional Smogon analyses) into one object, kept alive for the app session; has its own `toJson()`/`fromJson()` cache round-trip, independent of the backend response wire format
- `lib/features/pokedex/providers/resolved_pokemon_provider.dart` — builds a `ResolvedPokemon` via [`withBackendFallback`](#util):
  ```text
  resolvedPokemonProvider(id, gen)
  ├── Fresh cache entry (not expired) → return it now; once per session,
  │   GET /pokemon/{id}/resolved in the background → if changed: cache 7d
  │   + ref.invalidateSelf() → rebuild from the cache (#496)
  ├── Backend reachable → GET /pokemon/{id}/resolved → cache 7d → return
  ├── Cache hit (fresh, or ≤24h past expiry) → return
  ├── Backend unreachable but online → assemble from PokeApiRepository
  │   (fetchPokemon + fetchPokemonSpecies + cosmeticFormsProvider), patched
  │   with PsDataService gen-accurate stat/type overrides + learnset
  │   supplement moves → cache 24h → return
  └── No cache, no internet → throw BackendUnavailableException
  ```

`PokemonEntry.types`/`stats`/`abilities`/`moves` are typed (`List<String>`, `Map<String,int>`, `List<AbilityInfo>`, `List<MoveSummary>`) regardless of which path populates them, so consumers (detail screen, slot config, team screens) don't need to know which source served the data.

---

## `catalog/`

Dart models for the standalone `/moves`, `/items`, `/abilities` catalog endpoints, and `/misc` (#425).

| File | Purpose |
| ---- | ------- |
| `catalog_models.dart` | `BackendMoveEntry`, `BackendItemEntry`, `BackendAbilityEntry`, `BackendMiscEntry`, `BackendMiscCategory` (each with `fromJson`/`toJson`), `PaginatedCatalogResponse<T>`. Machine data (#525): `BackendItemEntry.machineKind` / `machines` (`BackendItemMachine`: version group, gen, label, move, type at the time, that game's disc; `defaultMachine` is the newest game's, #540) and `BackendMoveEntry.machines` (`BackendMoveMachine`: version group, gen, item, label); `[]` for entries cached before #522 and for offline-built entries |
| `misc_providers.dart` | `miscCategoryProvider(category)` (`/misc/{category}`, Hive-cached, no offline source) and `ribbonSpritesProvider` (ribbon key → image) (#425) |
| `catalog_offline_merge.dart` | `buildOfflineMoveCatalog()`/`buildOfflineItemCatalog()`/`buildOfflineAbilityCatalog()` — client-side replication of the backend's `CatalogService._preload_kind` merge (enumerate PokéAPI names → fetch each concurrently → enrich with [`PsDataService`](#ps_data) → append PS-only entries) for `movesListProvider`/`itemsListProvider`/`abilitiesListProvider`'s offline fallback. Items PS lacks take PokéAPI's English name, then the machine's first gen from the bundled `shared/machines.json`, then the lowest `game_indices` gen, like the backend (#522, #538). TMs/HMs/TRs get `machineKind`/`machines` and moves get `machines` from the same file (`offlineItemMachines()`/`offlineMoveMachines()`, #538); offline there's no sprite service, so no discs |

Fetch methods are in `pokemon_resolved/pokemon_backend_repository.dart`.
Riverpod providers (`movesListProvider`, `itemsListProvider`, `abilitiesListProvider`) live in the respective `lib/features/*/providers/` files and wrap [`withBackendFallback`](#util). There is no PokéAPI-name sentinel fallback anymore — every path returns a fully-populated catalog or throws.

---

## `ps_data/`

Raw Pokémon Showdown data access — the same `shared/ps_data/` files the
backend's `CatalogService` and `PokemonResolverService` read, bundled into the
Flutter asset tree so offline-fallback code can replicate the backend's
PokéAPI+PS merge client-side.

| File | Purpose |
| ---- | ------- |
| `ps_data_service.dart` | `PsDataService` — loads `moves.json`/`items.json`/`abilities.json`/`pokedex.json`/`pokedex-gen-overrides.json` eagerly on `initialize()`, plus `shared/machines.json` (#538: `machineItem()`, `machinesForMove()`, `machineFor(versionGroup, move)`, `versionGroupGen()`; an empty table if the asset is missing); loads per-gen `learnset_N.json` lazily via `learnsetForGen(gen)`. Also exposes `psIdFromName()`, `psSlugFromDisplayName()`, `normalizeShowdownStatKeys()`, `genAccuratePokedexOverride()`, `learnsetSupplementMoves()` — shared helpers used by every offline-fallback implementation |
| `ps_data_providers.dart` | `psDataServiceProvider` |

Raw data only — no gen-filtering or interpretation happens here (that's the
backend's job on the happy path, and each provider's own `offlineFallback`
closure on the fallback path). `formatServiceProvider` remains the place to
go for format management (`formatById()`, etc.) — `PsDataService` is
unrelated to it.

---

## `util/`

| File | Purpose |
| ---- | ------- |
| `backend_provider_utils.dart` | `withBackendFallback<T>()` — the single fallback contract every backend-catalog/resolver provider uses; optional stale-while-revalidate (`revalidate:`, #496) |

`withBackendFallback` replaces the inline try/catch each provider used to
write for itself:

```text
withBackendFallback(cacheKey, backendCall, offlineFallback, fromJson, toJson)
1. backendCall() succeeds → cache 7d (Hive box `backend_fallback_cache`) → return
2. backendCall() fails → Hive cache hit (accepted up to 24h past its own
   expiry) → return
3. No usable cache + device online → offlineFallback() → cache 24h → return
4. No usable cache + device offline → throw BackendUnavailableException
```

**Stale-while-revalidate** (`revalidate: true`, `onRefreshed:`, #496), used
by `resolvedPokemonProvider`, `pokemonVarietiesProvider` and
`pokemonFormsProvider` (the team screens' per-slot providers):

```text
0. Fresh cache entry (not yet expired) → return it at once. Once per cacheKey
   per app session, backendCall() runs in the background (at most
   kMaxConcurrentRevalidations = 4 at a time):
   - payload changed   → cache 7d → onRefreshed() (providers pass
                         ref.invalidateSelf; the rebuild reads the cache)
   - payload unchanged → entry more than a day old: same payload, new 7d
                         expiry (#510); newer entry: no cache write
   - failure           → keep the cached value (logged at debug level)
   Missing or expired entry → steps 1–4 as above.
```

Backend-first (#297) exists so sprite admin changes and backend cache flushes
reach devices straight away; with revalidation they still do, one screen load
later. Without it every app start re-fetched every slot of every team: about
370 requests for a 44-team account (#451). The session set of revalidated keys
(`resetBackendRevalidation()` clears it, for tests) is what stops the rebuild
after `onRefreshed` from refreshing again. The catalog providers (moves,
items, abilities, flavor text) don't opt in.

No provider returns an empty list or a degraded sentinel on error —
`offlineFallback` is a full reconstruction from PokéAPI + bundled PS data
(via [`ps_data/`](#ps_data)), not a fallback-of-last-resort placeholder.
`box`/`isOnline` are optional constructor-style parameters so tests can
override the Hive box and connectivity check without touching real storage or
platform channels.

---

## `sync/`

Bidirectional sync engine.

| File | Purpose |
| ---- | ------- |
| `sync_service.dart` | `SyncService.run(token)` — orchestrates push then pull; a 401 stops the run with `kSessionExpiredMessage` and leaves queued ops untouched (#438); pulled ribbon lists go through `RibbonCatalog.normalizeStored` (old ribbon IDs mapped, retired dropped, #491) |
| `sync_providers.dart` | `syncServiceProvider`; `triggerSync(ref)` helper called from screens |
| `background_sync.dart` | `runBackgroundSync(db, token)` — one sync run with no Riverpod, for the Android WorkManager task in `main.dart` (hourly). Builds the repositories and a `SyncService`, passes the token to `run()` (it skips the run without one, #479), and logs the result instead of using `SyncStateNotifier`, which needs a provider container. Does nothing when signed out |
| `sync_status.dart` | `SyncResult` (success/failure/partial), `SyncPhase` enum |

### Push phase (`_drain`)

1. Fetch all `PendingSyncOps` from Drift
2. Discard ops with `attempts >= 5` (permanent failure)
3. Heal orphaned ops (enqueue missing parent creates; a create for any tag with no `remoteId` and no create op)
4. Build op payload dicts; resolve `client_local_id` references within batch
   - Tags (#463): `tag:create/update/delete` → `tag_create/update/delete` (the server runs them before team/folder ops). Team/folder creates always send the row's tags; updates send them with `update_tag_ids` only when the payload has `tag_ids`. Local tag ids become `tag_ids` (synced) or `tag_client_local_ids` (created in this batch); deleted tags are dropped; an unsynced tag outside the batch makes the op wait
5. `POST /sync/push`
6. On success: update `remoteId` fields in Drift, delete ops from queue. If the server maps a tag create onto a tag already pulled under another local id, the duplicate is folded into it
7. On network error: `attempts++`, retry next run
8. On malformed op (`StateError`): discard silently

### Pull phase (`_pull`)

1. Read `last_pull_at` from `Meta` table
2. `GET /sync/pull?since=last_pull_at`
3. Merge tags → folders → teams → instances → slots (last-write-wins on `updated_at`). Tags go first so folder/team `tag_ids` (remote) map to local ids; unknown ids are dropped, and a response without `tag_ids` leaves local tags alone. A new remote tag with the name of a local tag still waiting for its create adopts that local tag
4. Remote `is_deleted: true` → hard-delete locally (cascade where needed; a deleted tag is stripped from every team and folder)
5. Write new `last_pull_at` to `Meta`

---

## `tray/`

Desktop-only system tray integration via the native APIs of `tray_manager` 0.9 (`TrayIcon`, `Menu`, `MenuItem`) and `window_manager` 0.7 (`Window`), both built on `nativeapi`.

| File | Purpose |
| ---- | ------- |
| `tray_service.dart` | `TrayService` — `enable()` creates the tray icon (bundled `assets/images/app_icon.png`; 16 px icon on macOS) and its right-click menu (Show, Sync Now, Quit), left-click shows the window; `disable()` disposes it. While enabled, a close listener on the window cancels close requests and hides the window instead. `showWindow()` / `quit()` (close the window, which ends the app) serve the tray menu and `main.dart`'s shutdown. The `Window` is looked up once in `init()` and kept, since `getCurrent()` prefers the active window. Keeps every native wrapper in a field (a collected wrapper removes the icon) and frees the menu a turn later, since Quit runs inside its own item's click callback |

Active only on macOS, Windows, and Linux. No-op on iOS/Android/Web. On Linux the icon is a StatusNotifierItem: the panel opens the menu itself and reports no icon clicks; GNOME needs the AppIndicator extension.

---

## `update/`

In-app update checker. Queries the GitHub Releases API and compares against the running app version.

| File | Class / Provider | Purpose |
| ---- | ---------------- | ------- |
| `update_service.dart` | `UpdateService` | `checkForUpdate()` — fetches latest GitHub release, semver-compares against current version, returns `UpdateInfo?` if newer |
| `update_info.dart` | `UpdateInfo` | Data class: version string + per-platform download URLs (APK, MSI, EXE) |
| `update_provider.dart` | `updateCheckProvider` | `FutureProvider<UpdateInfo?>` — consumed by `UpdateBanner` in `shared/widgets/` and the Settings version tile; always null on web, where every deploy is live after a reload (#449) |

`platformDownloadUrl(info)` selects the correct URL for the running platform (APK on Android, EXE/MSI on Windows, release page otherwise; null on web).

---

## `logs/`

Remote log forwarding to the backend `/logs/device` endpoint.

| File | Class | Purpose |
| ---- | ----- | ------- |
| `logs_server_output.dart` | `LogsServerOutput` | `LogOutput` subclass (from the `logger` package); buffers lines by level and flushes every 3 s or when 20 lines accumulate; drops silently on network failure |

Used by `AppLogger` in `lib/utils/app_logger.dart`. Requires a valid auth token — lines are dropped when unauthenticated. Call `updateToken(token)` after login/logout.
