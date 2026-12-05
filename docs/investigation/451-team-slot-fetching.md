# Investigation: Team List and Team Slot Fetching

**Issue:** [#451](https://github.com/KwasiAsante/PokeTeamDex/issues/451)  
**Branch:** `investigation/team-slot-fetching`  
**Status:** Investigation complete, ready for implementation

---

## 0. Summary

Opening the team list or a team calls `GET /pokemon/{id}/resolved` once per filled slot. Slots with a form, Mega or G-Max also call `GET /pokemon/varieties/{id}` and `GET /pokemon/forms/{id}`. With 44 teams of 10–12 slots that is about 500 requests, plus the form extras. The installed **release** build on Windows becomes very slow; web, mobile and Linux are fine.

The request count isn't the only problem. Four client-side issues multiply it:

1. The Hive cache in `withBackendFallback` is read **only after a backend failure**, so a valid 7-day entry never saves a request. Every app start re-fetches every slot.
2. Teams inside folders are built **eagerly** (`shrinkWrap` list or `Column`), so off-screen teams fetch too.
3. Every request runs a **SQLite query** to look up the API base URL.
4. Nothing limits how many requests run at once.

The fix is client-side first. Each per-slot provider stays as it is; they just stop doing unnecessary work. A backend batch prefetch endpoint is planned as a conditional follow-up.

| Decision | Choice |
|---|---|
| Overall approach | Client-side fixes now (Tasks 2–5). Batch prefetch endpoint as a follow-up only if cold starts are still slow (Task 7). |
| Per-slot providers | **Kept.** No dedicated team-icons endpoint: it would move Mega/G-Max/cosmetic sprite selection server-side and duplicate the detail screen's logic. |
| Cache order | **Stale-while-revalidate**: return the Hive copy immediately, refresh it in the background once per session, and rebuild the provider if the payload changed. |
| Sprite admin changes | Still reach devices, one screen load later than today (see §2.2). |
| Windows-specific cause | Not yet proven. Task 1 profiles a release-equivalent build before the disk-related Task 6 is decided. |

---

## 1. Current State

### 1.1 Team list

| Piece | Location | Notes |
|---|---|---|
| `_TeamsList` | `teams_screen.dart:219` | `CustomScrollView` (`:268`). Folders and ungrouped teams are each a `SliverReorderableList`, which builds lazily. |
| `_FolderSection` | `teams_screen.dart:987` | Expanded by default. Its teams are a `ReorderableListView.builder(shrinkWrap: true, physics: NeverScrollableScrollPhysics())` (`:1225-1227`) or, in the filtered view, a plain `Column` (`:1215-1223`). **Both build every team in the folder.** |
| `_TeamTile` | `teams_screen.dart:1436` | Renders `_TeamSpriteRow` |
| `_TeamSpriteRow` | `teams_screen.dart:1964` | Watches `teamSlotsProvider(teamId)`. Every slot sits in a horizontal `SingleChildScrollView` + `Row`: 6 for a team, every filled slot for a box. |
| `TeamSlotSprite` | `teams_screen.dart:2036` | Plain slot: watches `resolvedPokemonProvider((id, gen: null))` and draws `spriteUrls.icon*` (`gameFront*` as fallback). Spinner until loaded. |
| `_SlotSpriteFormAware` | `teams_screen.dart:2174` | Used when `_hasActiveForm` (`:2055`). Also watches `pokemonVarietiesProvider` and `pokemonFormsProvider`. Picks the G-Max > Mega > form variety > cosmetic form > base sprite set. Draws nothing until all three load. |

A slot only draws a **box icon**, yet it downloads the whole `/resolved` payload (types, stats, species fields, 16 sprite URLs, Smogon format ids).

### 1.2 Team detail

| Piece | Location | Notes |
|---|---|---|
| `_SlotList` | `team_detail_screen.dart` | `ReorderableListView.builder`, lazy |
| `_FilledSlotCard` | `team_detail_screen.dart:746` | Watches `resolvedPokemonProvider`, `pokemonFormsProvider` and `pokemonVarietiesProvider` **unconditionally** (`:795-797`), keyed on `gen: formatGen` |

`formsData` and `varietiesData` are only read when a form is active or the slot is Mega-evolved (form variety lookup, Mega detection, cosmetic sprite). A plain slot fetches both for nothing.

The list keys on `gen: null` and the detail screen on `gen: formatGen`, so a Pokémon is fetched under two keys (`resolved_25` and `resolved_25_g9`). That is **correct**: sprites differ per gen. It is not changed.

### 1.3 Providers and cache

| Piece | Location | Notes |
|---|---|---|
| `resolvedPokemonProvider` | `features/pokedex/providers/resolved_pokemon_provider.dart:39` | `FutureProvider.family`, kept alive. One backend call through `withBackendFallback`. |
| `pokemonVarietiesProvider` / `pokemonFormsProvider` | `services/pokemon_resolved/pokemon_resolved_providers.dart:189`, `:309` | `FutureProvider.family` + `ref.keepAlive()`. `gen: null` is sent as `gen=9`. |
| `withBackendFallback` | `services/util/backend_provider_utils.dart:74` | 1. backend call (cache 7d), 2. on failure, Hive (up to 24h past expiry), 3. offline reconstruction, 4. throw. **Hive is never read before the network** (`:127-140`). |

Riverpod dedupes identical keys within a session (the providers are kept alive), so the cost is per app start, not per screen visit.

### 1.4 HTTP client

| Piece | Location | Notes |
|---|---|---|
| `apiClientProvider` | `services/api/api_client.dart` | One `Dio`, 10s timeouts, default `IOHttpClientAdapter`. No HTTP cache, no concurrency limit, no batching. |
| `_AppInterceptor.onRequest` | `api_client.dart:75` | `options.baseUrl = await _configRepo.getApiBaseUrl();`, a Drift `SELECT` on **every** request. |
| `apiBaseUrlProvider` | `database/database_providers.dart:67` | `StreamProvider` over `watchApiBaseUrl()`. Already exists; can feed an in-memory base URL. |

### 1.5 Backend

| Piece | Location | Notes |
|---|---|---|
| `GET /pokemon/{id}/resolved` | `backend/app/routers/pokemon.py:162` | Cache hit: one Postgres `SELECT` on `pokemon_resolved` (7-day TTL), rebuild the full JSONB, trim, then one live `POST` to the sprite service to overlay URLs. |
| `/varieties`, `/forms` | `pokemon.py:47`, `:71` | Same row; full `VarietyData`/`FormData`, each with a 16-URL sprite set |
| Batch | none | No multi-id Pokémon endpoint. The sprite service already has `POST /v1/resolve` (up to 500 keys). |
| Response headers | `backend/app/main.py` | No Cache-Control, ETag or GZip |

---

## 2. Research Findings

### 2.1 Where the time goes

| # | Finding | Effect |
|---|---|---|
| 1 | Hive cache is fallback-only | Every app start makes one request per distinct (Pokémon, gen), plus varieties/forms for form slots |
| 2 | Folder teams built eagerly | Expanded folders fetch every team's slots, visible or not |
| 3 | Base URL read from SQLite per request | About 500 extra database queries on one screen load |
| 4 | No concurrency limit | Hundreds of requests start at once and compete for sockets and the UI isolate's JSON decoding |
| 5 | Team detail fetches forms/varieties for every slot | Two extra requests per plain slot |
| 6 | Whole `/resolved` payload for an icon | Each response is about 3–6 KB to decode and write to Hive |

### 2.2 Why `withBackendFallback` is backend-first

Before #299, `resolvedPokemonProvider` **was cache-first**: a Hive hit returned without a network call (`git show e99ec49^:lib/features/pokedex/providers/resolved_pokemon_provider.dart`). #276/#297 replaced it with the shared `withBackendFallback`, which always tries the backend first.

That ordering is what lets server-side changes reach devices:

- Every sprite admin change (pin, preference, import) clears the backend's `/resolved` cache (`sprites/README.md:147`).
- `DELETE /admin/cache/pokemon` exists "so the fix is visible immediately instead of waiting out the 7-day TTL" (`backend/README.md:223`).

A cache-first client would hide those changes for up to 8 days (7-day TTL + 24h grace). **Stale-while-revalidate** keeps the guarantee: the background refresh picks up the change on the first screen load and updates the screen when it lands. In the worst case it shows on the next one.

### 2.3 Why Windows only (hypotheses)

The slowdown was seen in the installed release build, so the debug-only `LogInterceptor(responseBody: true)` is not the cause. No networking code is Windows-specific (`Platform.isWindows` is only used for tray, update, logging and touch). Candidates, to be measured in Task 1:

1. **Hive writes.** Each successful request does a `box.put` of the payload. Windows Defender's real-time scanning slows small, frequent file writes in a way Linux doesn't.
2. **JSON decoding on the UI isolate.** Several hundred responses are decoded and then re-encoded for Hive on the UI thread.
3. **Layout and build work** from eagerly built folder teams.
4. **Sockets.** Hundreds of concurrent connections on `dart:io`'s Windows implementation.

Findings 1–4 in §2.1 reduce all four regardless of which dominates; Task 6 targets the disk only if Task 1 shows it matters.

### 2.4 Options considered

| Option | Calls on cold start | Calls on warm start | Risk | Verdict |
|---|---|---|---|---|
| **A. Client fixes** (stale-while-revalidate, lazy folders, base URL in memory, concurrency limit, gated detail fetches) | One per distinct Pokémon on screen, limited | None blocking, background refresh only | Low; providers unchanged | **Now** |
| **B. Batch prefetch** `POST /pokemon/resolved/batch` seeding the Hive cache | One per screen | None | Medium; new endpoint, same payload so no logic drift | **Follow-up** (Task 7) |
| **C. Team-icons endpoint** returning one icon URL per slot | One per screen | One per screen | High; replaces the per-slot providers and moves sprite selection server-side, a second copy of the detail screen's logic | **Rejected** |

---

## 3. Investigation Questions Answered

1. **Why so many calls?** One `/resolved` per distinct (Pokémon, gen) on every app start, because the Hive cache isn't consulted first. Expanded folders build every team, so off-screen slots count too. Form slots add `/varieties` + `/forms`.
2. **Why was cache-first not used?** Backend-first lets sprite admin changes and cache flushes reach devices at once (§2.2). Stale-while-revalidate keeps that.
3. **Do we need a batch endpoint?** Not to fix warm starts. With stale-while-revalidate, a warm start renders entirely from Hive. A batch endpoint only helps cold starts (first install, cleared cache, new device after sync), so it's a conditional follow-up.
4. **Should the per-slot providers be replaced?** No. They are the same providers the detail screen uses, which keeps the detail screen the source of truth for form and sprite logic.
5. **Why Windows?** Not yet proven; see §2.3 and Task 1.

---

## 4. Design

### 4.1 Stale-while-revalidate in `withBackendFallback`

A new opt-in parameter keeps every other caller on today's contract:

```text
withBackendFallback(cacheKey, backendCall, offlineFallback, fromJson, toJson,
                    revalidate: true, onRefreshed: ref.invalidateSelf)

1. Fresh Hive entry (not expired)?
   → return it now
   → if cacheKey not yet revalidated this session:
       mark it; queue backendCall() in the background (concurrency-limited)
       success + payload changed   → write Hive (7d), call onRefreshed()
       success + payload unchanged → nothing (no Hive write)
       failure                     → keep the cached value, log once
2. Otherwise: today's contract (backend → Hive up to 24h past expiry
   → offline reconstruction → BackendUnavailableException)
```

- **Session set:** an in-memory `Set<String>` of revalidated keys stops the rebuild after `onRefreshed` from revalidating again.
- **Change detection:** compare the encoded JSON of the cached and new payloads.
- **Opt-in callers:** `resolvedPokemonProvider`, `pokemonVarietiesProvider` and `pokemonFormsProvider`. Catalog providers stay as they are.
- **Cache version:** no `kBackendFallbackCacheVersion` bump; the stored shape doesn't change.

### 4.2 Lazy folder teams

Replace the folder's `shrinkWrap` `ReorderableListView` and the filtered view's `Column` with slivers inside the existing `CustomScrollView`, so only visible team tiles build. Two layouts are viable:

- **One `SliverReorderableList` per expanded folder**, after its header sliver. This keeps each folder's reorder scope as it is today.
- **A flattened sliver** of folder-header and team rows. This needs custom reorder logic to stop teams crossing folders.

The first is preferred. Both must keep `ValueKey(team.id)` on each tile (CLAUDE.md list rule) and the existing drag-to-folder behaviour.

### 4.3 API client

- Hold the base URL in memory, updated from `apiBaseUrlProvider` (`watchApiBaseUrl()`). The interceptor reads it synchronously instead of querying Drift.
- A small concurrency limit (6–8 in flight) on `/pokemon/*` GETs, shared by foreground requests and stale-while-revalidate background refreshes. The `_mapBounded` pattern in `catalog_offline_merge.dart:66` shows the shape.

---

## 5. Risks

| Risk | Mitigation |
|---|---|
| Sliver change breaks reordering within a folder or drag-to-folder | Widget tests for reorder in a folder, the filtered view, and moving a team between folders; manual check on desktop and mobile |
| Visible flicker when a revalidated payload changes the icon | Only happens when the data actually changed (rare: sprite admin changes); unchanged payloads don't rebuild |
| Startup burst of background refreshes | Limited by Task 4's concurrency limit; once per key per session |
| Sprite admin change shows one screen load later | Accepted |
| Stale data offline | Unchanged: an expired entry still falls back as today |

---

## 6. Implementation Plan

Each task ships on its own branch and PR. Sub-issues inherit `enhancement` from #451, plus the labels below.

| # | Task | Depends on | Labels |
|---|---|---|---|
| 1 | **Windows baseline profile.** Profile-mode build on Windows and Linux with the same account (44 teams, folders expanded). DevTools timeline + network for the team list and a team's detail screen: request count, time until every icon shows, frame times, Hive write time. Post the numbers on #451. Decides Task 6. | — | `enhancement`, `windows` |
| 2 | **Stale-while-revalidate in `withBackendFallback`** (§4.1). Opt-in for the resolved, varieties and forms providers. Tests: a cache hit returns without waiting; a changed payload calls `onRefreshed`, an unchanged one doesn't; once per key per session; a refresh failure keeps the cached value; existing fallback paths unchanged. Update `lib/services/README.md`. | — | `enhancement` |
| 3 | **Lazy folder teams** (§4.2). Slivers instead of the `shrinkWrap` list and `Column` in `_FolderSection`. Reorder and drag-to-folder tests. Update `lib/features/README.md`. | — | `enhancement`, `ui/ux` |
| 4 | **API client: base URL in memory + concurrency limit** (§4.3). Tests for a base URL change and the limit. | — | `enhancement` |
| 5 | **Team detail: gate forms/varieties.** `_FilledSlotCard` watches `pokemonFormsProvider`/`pokemonVarietiesProvider` only when a form, Mega or G-Max is active, matching `TeamSlotSprite._hasActiveForm`. Test: a plain slot makes neither request. | — | `enhancement`, `ui/ux` |
| 6 | *(Only if Task 1 shows disk time matters.)* **Cheaper Hive writes.** Encode/decode large payloads off the UI isolate (`compute`); measure again on Windows. | 1, 2 | `enhancement`, `windows` |
| 7 | *(Follow-up; only if cold starts are still slow after 2–5.)* **Batch prefetch.** Backend `POST /pokemon/resolved/batch {ids, gen}` returning the same `PokemonResolvedResponse` list (one sprite service `POST /v1/resolve` per batch); the team screens prefetch the distinct ids on screen and seed the Hive cache, so the per-slot providers hit a warm cache. Backend tests; README updates in `backend/` and `lib/services/`. | 2 | `enhancement` |

### Unrelated findings (separate issues)

- `/resolved`'s `links` (`backend/app/services/pokemon_resolver.py:1472-1490`) point at routes that don't exist (`/pokemon/{id}/varieties` instead of `/pokemon/varieties/{id}`).
- The team detail card builds G-Max HOME artwork URLs on the client (`pokemonHomeUrl(gmaxPokemon.id)`), which may conflict with the #360 rule.

---

## Open Questions (defaults chosen, change if you disagree)

1. **Concurrency limit value:** default 6 in flight for `/pokemon/*`. Task 1's numbers may suggest a different value.
2. **Stale-while-revalidate for catalog providers** (moves, items, abilities): default **no**. They load once per session as large lists and aren't part of this issue.
3. **Task 7 trigger:** default is to open it only if a cold start of the team list still takes more than a few seconds on Windows after Tasks 2–5.
