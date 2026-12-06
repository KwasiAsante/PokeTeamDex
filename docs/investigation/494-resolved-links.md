# Investigation: Broken Resource Links in `/pokemon/{id}/resolved`

**Issue:** [#494](https://github.com/KwasiAsante/PokeTeamDex/issues/494)  
**Branch:** `investigation/resolved-links`  
**Status:** Investigation complete, ready for implementation

---

## 0. Summary

`GET /pokemon/{id}/resolved` returns five navigation links (`moves_url`, `smogon_url`, `varieties_url`, `forms_url`, `flavor_text_url`). All five are built as `/pokemon/{id}/<resource>`. The real routes are `/pokemon/<resource>/{id}`, so every link returns 404 on prod. Nothing follows the links today, so users see no effect.

| Decision | Choice |
|---|---|
| The links | **Fix the builder** to the real routes. No aliases, and the fields stay. |
| Cached rows | Keep caching the links; **flush the cache once after deploy** (`DELETE /admin/cache/pokemon?all=true`). |
| Regression guard | A backend test that each link fully matches a real GET route. |

The work is one task, backend only. Nothing changes in Flutter and there is no migration.

---

## 1. Current State

The links are built in `backend/app/services/pokemon_resolver.py:1472-1490`. The routes are in `backend/app/routers/pokemon.py` (prefix `/pokemon`).

| Field | Built as | Real route | Prod (Charizard, `6`) |
|---|---|---|---|
| `moves_url` | `/pokemon/{id}/moves` | `/pokemon/moves/{name_or_id}` (:119) | built 404, real 200 |
| `smogon_url` | `/pokemon/{id}/smogon` | `/pokemon/smogon/{name_or_id}` (:95) | built 404, real 200 |
| `varieties_url` | `/pokemon/{id}/varieties` | `/pokemon/varieties/{name_or_id}` (:47) | built 404, real 200 |
| `forms_url` | `/pokemon/{id}/forms` | `/pokemon/forms/{name_or_id}` (:71) | built 404, real 200 |
| `flavor_text_url` | `/pokemon/{id}/flavor-text` | `/pokemon/flavor-text/{name_or_id}` (:142) | built 404, real 200 |

The local Docker Compose stack (`http://localhost:8009`) gives the same result: each built link returns 404, each real route 200. There the links use the request host, since `PUBLIC_BASE_URL` is unset locally.

The one other navigation link, `VarietyData.resolved_url` (`pokemon_resolver.py:940`, `:982`), is built as `/pokemon/{variety_id}/resolved`. It is **correct**: it matches the route at `pokemon.py:162`, and prod returns e.g. `https://poketeamdex.duckdns.org/pokemon/10034/resolved`, which returns 200 on prod and locally.

---

## 2. Research Findings

### 2.1 Only the builder is wrong

The response schema already documents the right routes. In `backend/app/schemas/pokemon_resolved.py:258-280`, for example, `moves_url` is "Absolute URL of /pokemon/moves/{pokemon_id}". The builder came from the hybrid-integration plan (`docs/superpowers/plans/2026-06-18-task-e-flutter-hybrid-integration.md:600-619`), which used the `/pokemon/{id}/<resource>` pattern; the routes were written as `/pokemon/<resource>/{id}`. Fixing the builder brings the response in line with its own documentation.

The only backend test asserts the links are non-null (`backend/tests/test_pokemon_resolver.py:1148-1149`), so a wrong path passed.

### 2.2 Nobody follows the links

- **Flutter:**
  - `PokemonResolvedBackendResponse` parses `moves_url` and `flavor_text_url` (`lib/services/pokemon_resolved/models.dart:277`, `:292`, `:361`, `:385`) and writes them back in `toJson` (`:411`, `:425`). No code reads them.
  - `_fromBackendResponse` (`lib/features/pokedex/providers/resolved_pokemon_provider.dart:160`) doesn't copy them into `ResolvedPokemon`, so the app's Hive cache never holds them.
  - `VarietyBackendData.resolvedUrl` (`models.dart:561`) is parsed but also unused.
- **Sprite service and admin UI (`sprites/`), `scripts/`:** no references.
- **Docs:** only descriptive mentions:
  - `backend/README.md:122` and `backend/SETUP.md:52` (`PUBLIC_BASE_URL`)
  - `docs/investigation/244-backend-sprite-url-consolidation.md` §2.8
  - `docs/investigation/451-team-slot-fetching.md`

### 2.3 The links live in the cache

- `_resolve_data` caches the full response (`pokemon_resolver.py:1250-1266`). `_cache_row_data` (`:1796`) stores `response.model_dump()` in `pokemon_resolved.data` (JSONB): the links are included, with the host from the request that filled the row.
- `_cached_response` (`:1808`) returns the stored links unchanged.
- Rows live for `ttl_days = 7` (`backend/app/models/pokemon_resolved.py:22`). Without a flush, a row cached before the fix keeps its 404 links for up to 7 days.
- Sprite URLs avoid this because `_with_sprite_service` (`:1206`) overlays them on each response. The links have no such overlay.

---

## 3. Investigation Questions Answered

**1. Is anything consuming these links: the app, the sprite admin UI, scripts or docs?**  
No (§2.2). The app parses two of them and drops them. Nothing else reads them.

**2. Fix the links, add path aliases, or drop the fields?**  
**Fix the links.** It is five f-strings, the documented contract stays, and the Flutter model already parses whatever string comes back.
- Aliases would add a second route per resource that nothing needs.
- Dropping the fields would break a documented response and touch the Flutter model plus about six test fixtures (`test/services/pokemon_resolved/*`, `test/widget/slot_config_*`), for no gain.

**3. Do cached `pokemon_resolved` rows need a flush after the fix?**  
**Yes** (§2.3). Run `DELETE /admin/cache/pokemon?all=true` (`backend/app/routers/admin.py:178`, `X-Admin-Secret` header) once after deploying. Every Pokémon is then re-fetched from PokéAPI on its next view, the same load as a normal TTL rollover.

**4. Add a backend test that every link resolves to a real route?**  
**Yes**, with no DB or network needed:
- Resolve a Pokémon with `_fetch_pokeapi`, `_fetch_varieties` and `_fetch_forms` mocked (the existing pattern at `test_pokemon_resolver.py:1130`), with a known `base_url`.
- Strip the base from each link. The path must **fully** match a GET route in `app.main.app.routes` (Starlette `route.matches(scope)` → `Match.FULL`).
- A second case covers a variety's `resolved_url`, built by the real `_fetch_varieties` with its PokéAPI calls mocked.
- On today's code the test fails for all five links.

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| The flush makes the next view of each Pokémon slower (one PokéAPI round trip per Pokémon) | The same as the weekly TTL rollover. The app shows its local copy first (stale-while-revalidate, #496), so users don't wait on it. |
| Rows cached between deploy and flush keep their old links | Flush right after `docker compose up -d`. Nothing follows the links in the meantime. |
| The host is baked into cached links, so a `PUBLIC_BASE_URL` change also needs a flush | Already true today for `resolved_url` and noted in `backend/SETUP.md:52`. Out of scope. |

---

## 5. Implementation Plan

One task, one sub-issue (labels: `bug`).

### Task 1: Fix the `/resolved` navigation links and test them against the routes

- `backend/app/services/pokemon_resolver.py:1472-1490`: build `/pokemon/moves/{id}`, `/pokemon/smogon/{id}`, `/pokemon/varieties/{id}`, `/pokemon/forms/{id}`, `/pokemon/flavor-text/{id}`.
- `backend/tests/test_pokemon_resolver.py`: the route-match tests from Q4, for the five links and a variety's `resolved_url`. They replace the non-null asserts at :1148-1149.
- `backend/README.md`: note that the navigation links follow the router paths, and that changing them needs a cache flush.
- **Deploy (manual, listed in the PR):**
  1. `docker compose down && docker compose up -d`
  2. `curl -X DELETE -H "X-Admin-Secret: …" "https://poketeamdex.duckdns.org/admin/cache/pokemon?all=true"`
  3. Check that each of the five links in `/pokemon/6/resolved` returns 200.
- No Flutter change and no migration (only JSONB contents change).
