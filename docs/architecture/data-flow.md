# PokeTeamDex — Full Data Flow & Screen Architecture

> Read this if you are confused about how data moves through the app, what each screen fetches, and how forms work. Updated 2026-12-07; for the fallback contract in full see [`lib/services/README.md` → `util/`](../../lib/services/README.md#util).

---

## Table of Contents

1. [Big Picture — Data Sources](#1-big-picture--data-sources)
2. [App Startup Sequence](#2-app-startup-sequence)
3. [Caching Stack](#3-caching-stack)
4. [Pokédex List / Grid Screen](#4-pokédex-list--grid-screen)
5. [Pokémon Detail Screen](#5-pokémon-detail-screen)
6. [Teams Screen](#6-teams-screen)
7. [Team Detail Screen](#7-team-detail-screen)
8. [Slot Config Screen](#8-slot-config-screen)
9. [How Forms Work — The Critical Flow](#9-how-forms-work--the-critical-flow)
10. [The Backend Resolved Endpoint](#10-the-backend-resolved-endpoint)
11. [Provider Dependency Map](#11-provider-dependency-map)

---

## 1. Big Picture — Data Sources

```
┌─────────────────────────────────────────────────────────────────────────┐
│                             DATA SOURCES                                │
├────────────────────────────┬─────────────────────┬──────────────────────┤
│ Our backend (primary)      │ PokéAPI (direct)    │ Bundled assets       │
│                            │                     │ (shared/)            │
├────────────────────────────┼─────────────────────┼──────────────────────┤
│ • /pokemon/{id}/resolved:  │ • Pokémon list      │ • pokemon_registry   │
│   types, stats, abilities, │ • Selected variety  │   (form labels,      │
│   SpriteUrlsFull, species  │   (pokemonByName)   │   gating, megas)     │
│ • varieties / forms / moves│ • Evolution chains  │ • pokesprite_icons   │
│   (PokéAPI + Showdown +    │ • Encounters        │ • ribbons.json       │
│   Smogon merged)           │ • Type / dex lists  │ • ps_data/ +         │
│ • /moves /items /abilities │ • Offline fallback  │   machines.json      │
│   (+ TM/HM/TR per game)    │   for everything    │   (offline only)     │
│ • /misc (ribbons, marks)   │   on the left       │ • formats.json       │
│ • Image URLs from the      │                     │                      │
│   sprite service           │                     │                      │
│ • 7-day PostgreSQL caches  │                     │                      │
└────────────────────────────┴─────────────────────┴──────────────────────┘
```

**Key rule:** the backend is the primary source for Pokémon, move, item and ability data and for every image URL (#297, #360). Providers go through `withBackendFallback`: backend → Hive cache → offline rebuild from PokéAPI + bundled Showdown data. PokéAPI is still called directly for things the backend doesn't serve (the list, a selected variety's full entry, evolution chains, encounters, type and regional dex lists).

---

## 2. App Startup Sequence

```
main()
  │
  ├─ 1. WidgetsFlutterBinding.ensureInitialized()
  ├─ 2. dotenv.load('.env')                     ← optional, IDE-only debug switch
  ├─ 3. Error handlers → AppLogger; third-party licences
  ├─ 4. FcmService.init()                       ← Android/iOS/macOS push; never throws
  │
  ├─ 5. Hive.initFlutter()
  │      openBox('pokeapi_cache')               ← PokéAPI responses
  │      openBox('backend_fallback_cache')      ← backend responses (withBackendFallback)
  │      clearBackendFallbackCacheIfStale()     ← cache format version check
  │      clearLegacyImageCache() (background)   ← pre-#505 image cache
  │
  ├─ 6. PokemonDataRegistry.initialize()        ← BLOCKS until done
  │      shared/pokemon_registry.json → form/label/gating maps
  │      shared/pokesprite_icons.json → boxIcons
  │      shared/ribbons.json          → RibbonCatalog
  │
  ├─ 7. loadStoredToken()                       ← auth token from SharedPreferences
  ├─ 8. Workmanager hourly sync                 ← Android only
  │
  └─ 9. runApp(ProviderScope(MyApp(...)))
         └─ MyApp: system tray (desktop), 15-min sync timer, lifecycle listener
              Backend / PokéAPI calls begin lazily as screens request them.
```

**What this means:** every form label, gating rule, Mega stone mapping and box icon is available from frame 1, before any network request happens. Showdown data (`PsDataService`) is loaded only when an offline fallback first needs it.

---

## 3. Caching Stack

### Backend-first providers (`withBackendFallback`)

Used by `resolvedPokemonProvider`, `pokemonVarietiesProvider`, `pokemonFormsProvider`, `pokemonMovesProvider`, the flavor-text provider and the move/item/ability catalog providers.

```
Riverpod provider (in memory; resolvedPokemonProvider is keepAlive)
        │  first read
        ▼
Hive 'backend_fallback_cache' — fresh entry?
  yes, and the provider opts into revalidation (resolved, varieties, forms):
        return it now; once per key per session, call the backend in the
        background (max 4 at a time). Changed → re-cache 7 d + rebuild.
        Unchanged and > 1 day old → same payload, new 7-day expiry (#510).
        │  no fresh entry (or provider doesn't revalidate)
        ▼
Backend GET (ApiClient: base URL in memory, max 6 /pokemon/* in flight)
  ok → cache 7 days → return
        │  fails
        ▼
Hive entry up to 24 h past expiry → return
        │  none
        ▼
Online? → offline rebuild from PokéAPI + bundled PS data → cache 24 h → return
Offline → BackendUnavailableException
```

### PokéAPI-direct providers

```
PokeApiRepository in-memory maps (session)
  _pokemonById, _speciesById, _formByName, _moveByName, _itemByName, …
        │  not in maps
        ▼
Hive 'pokeapi_cache' (disk)
  Pokémon / species / moves / items / abilities / evolution chains: 7 days
  Contest effects: 30 days        Pokémon list: 24 hours
        │  expired or missing
        ▼
PokéAPI network request (~100–500 ms)
```

### Images

Every image is a sprite service URL from the backend. `FallbackNetworkImage` tries it, then the same file upstream (GitHub at the same commit, or Showdown); one failed self-hosted image puts upstream first for 60 s. Files are kept by `SpriteCacheManager` (≥ 2,000 images, 365 days, #505).

**Why `resolvedPokemonProvider` is `keepAlive`:** the Pokédex list has ~50 tiles on screen. Without keepAlive, scrolling away and back would rebuild every tile's provider, each re-reading Hive and re-parsing JSON.

---

## 4. Pokédex List / Grid Screen

### What the user sees
- Scrollable list or grid of all 1025 Pokémon
- Filter bar: generation, type, game (regional dex), search, favorites
- Each tile: sprite, name, dex number, types, form chips

### Provider chain

```
pokedexFilterProvider
    generation, type, game, sort
         │
         ▼
filteredPokemonListProvider
    ├─ pokemonListProvider        PokéAPI GET /pokemon?limit=… (24h TTL), ids 1–1025
    ├─ _typeFilterIdsProvider     PokéAPI GET /type/{name}       (when type selected)
    ├─ _gamePokedexProvider       PokéAPI GET /pokedex/{dexName} (when game selected)
    ├─ pokemonSearchProvider
    ├─ showFavoritesOnlyProvider
    └─ favoritesSetProvider       (Drift)

    Emits: List<PokemonListEntry> (paginated, 50 per page)
```

### Per tile providers

```
For each tile (PokemonListTile or PokemonGridCard):

resolvedPokemonProvider((id, gen: null))     ← KEEPALIVE, backend first
    GET /pokemon/{id}/resolved
    → ResolvedPokemon { detail, species, cosmeticForms, spriteUrls }

pokemonFormsProvider((id, gen: null))        ONLY if it has form-entry cosmetics
pokemonVarietiesProvider((id, gen: null))    ONLY if it has battle or cosmetic varieties
    full sprite data for the form chips

pokemonByNameProvider(selectedForm)          ONLY when a variety chip is selected
    PokéAPI GET /pokemon/{name} → that form's types

Image URL:
  PokemonDataResolver.resolvePokedexImageUrl(…)
  Every URL is the backend's SpriteUrlsFull (no client overrides, #360);
  sprite mode with a gen filter reads game_front from /resolved?gen=N.
```

### Form chip in the list tile

```
User taps a form chip (e.g. "Alolan" on Raichu):

If cosmetic (form entry or cosmetic variety, e.g. Burmy-Sandy):
  → sprite from pokemonFormsProvider / pokemonVarietiesProvider data
  → types stay the same, no pokemonByNameProvider call

If battle-meaningful variety (e.g. Alolan Raichu):
  → pokemonByNameProvider("raichu-alola")  autoDispose
  → sprite and types update (Electric/Psychic)

Navigation on tap:
  cosmetic / base:  push('/pokedex/{id}')
  battle variety:   push('/pokedex/{id}?form=raichu-alola')
```

---

## 5. Pokémon Detail Screen

**Entry:** `push('/pokedex/{pokemonId}?form={formName}')`  
**pokemonId is always the BASE species ID (1–1025).**

### What the user sees
- Header with sprite, name, types, form switcher chips
- Tabs: Overview, Stats, Abilities, Moves, Evolutions, Forms, Locations, Teams

### Provider chain

```
PokemonDetailScreen(pokemonId: 487, initialFormName: 'giratina-origin')
    │
    ├─ resolvedPokemonProvider((id, gen: null))   ← same entry as the list tile
    ├─ pokemonFormsProvider / pokemonVarietiesProvider   only when it has cosmetics
    │
    ├─ Local state:
    │    _selectedFormName           (battle variety, from form chips)
    │    _selectedCosmeticFormName   (cosmetic, from header chips)
    │    _shiny
    │
    └─ pokemonByNameProvider(_selectedFormName)   autoDispose
         ONLY when a battle variety is selected → its stats/types/abilities
```

### Tab-specific providers

```
Stats tab:      resolved detail.stats, or pokemonByNameProvider(selected form)
Abilities tab:  catalogAbilityProvider(name)     backend /abilities/{name}
Moves tab:      pokemonMovesProvider((id, gen))  backend /pokemon/moves/{id}
                  PS supplement + TM/HM/TR per game (MoveLearnDetail.machine, #526)
                moveProvider(name)               per row (type, power, PP)
                priorEvoMoveSetsProvider          pre-evolution moves
Evolutions tab: evolutionChainProvider(chainId)  PokéAPI
Forms tab:      pokemonByNameProvider(variety)   per variety (Mega/G-Max/regional)
Locations tab:  pokemonEncountersProvider(id)    PokéAPI
Teams tab:      Drift (slots using this Pokémon)
```

### Form switching in detail screen

```
initialFormName = "giratina-origin"
    → _selectedFormName = "giratina-origin"
    → pokemonByNameProvider("giratina-origin")   (Ghost/Dragon, Origin stats)
    → header + Stats tab show Origin Forme

User taps "Altered":
    → _selectedFormName = null
    → back to resolvedPokemonProvider data (Altered stats)
```

---

## 6. Teams Screen

### What the user sees
- Folders with their teams (built lazily as slivers, #497), plus search, filter, sort and tags (#460–#464)
- Each team row: name, format, tags, 6 slot icons
- Add team / add folder / import from Showdown / sync status

### Provider chain

```
TeamsScreen
    ├─ foldersProvider            Stream<List<TeamFolder>>  (Drift)
    ├─ allTeamsProvider           Stream<List<Team>>        (Drift)
    ├─ tags + teamListView        search / filter / sort / tags (remembered if set, #461)
    ├─ syncStateProvider, pendingSyncCountProvider
    ├─ isOnlineProvider
    └─ authTokenProvider

Slot icon (TeamSlotSprite, per filled slot):
    resolvedPokemonProvider((id, gen: null))     ┐ stale-while-revalidate:
    pokemonVarietiesProvider((id, gen: null))    │ cached data renders at once,
    pokemonFormsProvider((id, gen: null))        ┘ refreshed once per session
    gmaxVarietyFor(...)  → the -gmax variety's icon when G-Max is on (#515)
    Static placeholder while nothing is cached (#504); no PokéAPI call
```

---

## 7. Team Detail Screen

**Entry:** `push('/teams/{teamId}')`

### What the user sees
- **Narrow:** slot list (6 cards stacked), tap to open config fullscreen
- **Wide (≥840px):** slot list on left, embedded config panel on right

### Provider chain

```
TeamDetailScreen(teamId)
    ├─ teamByIdProvider(teamId)
    ├─ teamSlotsProvider(teamId)
    ├─ formatServiceProvider      (format → gen)
    └─ maxBoxSizeProvider

Per filled slot card (_FilledSlotCard):
    ├─ resolvedPokemonProvider((id, gen: formatGen))   always
    ├─ pokemonFormsProvider(...)                       ONLY with an active form
    ├─ pokemonVarietiesProvider(...)                   ONLY with a form, Mega or G-Max on (#499)
    │    Mega / G-Max / battle-form types, stats and art come from the varieties —
    │    no pokemonByNameProvider call
    ├─ catalogItemProvider(heldItem)
    └─ slotValidationProvider(slot, format)
```

---

## 8. Slot Config Screen

**Entry:** `push('/teams/{teamId}/config/{slotNumber}')` or embedded in wide layout

### What the user sees
- Sprite (shiny toggle, form-aware)
- Basics: level, gender, friendship
- Ability, nature, held item
- Mega/Gigantamax/Alpha/Tera toggles (gen-gated)
- Form chips (variety + cosmetic)
- 4 move slots with learnset picker (TM numbers for the format's game, #539)
- EV/IV bars + stat preview
- Contest conditions (Gen 3/4)
- Ribbons + instance chain linking

### Provider chain

```
SlotConfigScreen(teamId, slotNumber)
    ├─ teamSlotsProvider(teamId), teamByIdProvider(teamId)   format → gen
    │
    ├─ resolvedPokemonProvider((id, gen: formatGen))   ← MAIN GATEWAY
    ├─ pokemonFormsProvider / pokemonVarietiesProvider((id, gen))
    │    form chips, Mega and G-Max data (from varieties)
    ├─ pokemonMovesProvider((id or form id, gen))      legal moves + TMs
    ├─ priorEvoMoveSetsProvider                         pre-evolution moves
    │
    ├─ allFormatsProvider, formatServiceProvider        formats
    ├─ useFormatSpritesProvider                         sprite mode setting
    │
    ├─ catalogAbilityProvider(name)   per ability (effect text)
    ├─ catalogMoveProvider(name)      per move (type, power, PP)
    └─ catalogItemProvider(name)      held item
```

### What triggers a new fetch in SlotConfig

```
Action                    │ Fetch triggered?                 │ What changes
──────────────────────────┼──────────────────────────────────┼──────────────────────────
Open screen               │ resolved, forms, varieties, moves│ Base data, learnset
Tap form chip (variety)   │ pokemonMovesProvider(form id)    │ Types, stats, moves
Tap form chip (cosmetic)  │ NONE                             │ Sprite only
Hold a Mega Stone         │ NONE                             │ Shows mega toggle
Toggle mega / gmax        │ NONE (varieties already loaded)  │ Types, stats, art, G-Max move
Change level/nature/EVs   │ NONE                             │ Stat preview recalculates
Change tera type          │ NONE                             │ Visual only (Gen 9)
Change ability / move     │ catalog entry for the new one    │ Validation re-runs
```

---

## 9. How Forms Work — The Critical Flow

This is the most complex part. There are **three distinct form types** and they behave differently everywhere.

### Form type classification

```
┌────────────────────────────────────────────────────────────────┐
│                    FORM TYPES                                  │
├──────────────────┬─────────────────┬───────────────────────────┤
│ Battle Variety   │ Cosmetic Variety │ Form-Entry Cosmetic       │
├──────────────────┼─────────────────┼───────────────────────────┤
│ Different stats  │ Same stats      │ Same stats                │
│ Different types  │ Same types      │ Different sprite only     │
│ Different moves  │ Same moves      │                           │
│                  │                 │                           │
│ Has own          │ Has own         │ Has /pokemon-form         │
│ /pokemon/{id}    │ /pokemon/{id}   │ endpoint only             │
│ resource         │ resource        │ NO /pokemon resource      │
│                  │                 │                           │
│ Examples:        │ Examples:       │ Examples:                 │
│ Giratina-Origin  │ Wormadam-Sandy  │ Shellos-East              │
│ Alolan Raichu    │ Vivillon-Polar  │ Unown-A through Z         │
│ Mega Venusaur    │ Mimikyu-Busted  │ Burmy-Sandy               │
│ Kyurem-Black     │ Rotom-Wash*     │ Flabébé-Blue              │
│ Deoxys-Speed     │                 │                           │
│                  │ * Rotom forms   │                           │
│                  │ are variety     │                           │
│                  │ (different      │                           │
│                  │ types in gen4)  │                           │
└──────────────────┴─────────────────┴───────────────────────────┘

Source:
  Battle variety:   pokemon_registry.json → battleMeaningfulNames
  Cosmetic variety: pokemon_registry.json → cosmeticVarietyNames
  Form-entry:       cosmeticFormsProvider (from /pokemon-form endpoint)
```

### How each form type is fetched

```
Battle Variety (e.g. "raichu-alola"):
  Source:  the backend's varieties (/pokemon/varieties/{id}) — types, stats,
           abilities and sprite_urls for every non-default variety
  Pokédex list / detail also call pokemonByNameProvider("raichu-alola")
  (PokéAPI) for the selected form's full entry
  Navigation: push('/pokedex/{base_id}?form=raichu-alola')

Cosmetic Variety (e.g. "wormadam-sandy"):
  Source:  the same varieties list
  Classified cosmetic because battleMeaningfulNames excludes it
  Used for: sprite only (stats same as base)
  Navigation: push('/pokedex/{base_id}')  ← NO form param

Form-Entry Cosmetic (e.g. "shellos-east"):
  Source:  the backend's forms (/pokemon/forms/{id}); offline,
           cosmeticFormsProvider → PokéAPI /pokemon-form/{name}
  NO stats, types, abilities — just sprites
  Navigation: push('/pokedex/{base_id}')  ← NO form param
```

### The Mega Evolution special case

Mega forms are a **battle variety** but gated by item:

```
In SlotConfig / team detail:
  1. User picks Venusaurite as held item
  2. megaStoneMap["venusaurite"] → venusaur-mega
  3. Mega toggle appears
  4. User toggles mega ON
  5. The venusaur-mega entry of pokemonVarietiesProvider gives the types,
     stats (Thick Fat, 625 BST) and artwork — no extra request

In the Forms tab of the detail screen:
  varieties include venusaur-mega regardless of item
  pokemonByNameProvider("venusaur-mega") fires on display
```

G-Max works the same way: `gmaxVarietyFor()` picks the `-gmax` variety for the default form or the active battle form (Urshifu Rapid Strike, Toxtricity Low Key) from the same varieties list, one lookup shared by the team list, team detail, instance picker and slot config (#515).

---

## 10. The Backend Resolved Endpoint

### What it does

```
GET /pokemon/{id}/resolved?gen=N

Aggregates from:
  1. PokéAPI /pokemon/{id} + /pokemon-species/{id}
  2. Showdown pokedex.json + pokedex-gen-overrides.json → gen-accurate types/stats
  3. Showdown learnsets → event/egg/tutor/prior-evolution moves PokéAPI lacks
  4. Smogon (pkmn.github.io) → competitive sets (background preload)
  5. shared/machines.json → the TM/HM/TR for each PokéAPI machine move row
  6. Sprite service → every sprite_urls set (per response, not cached)

Caches in PostgreSQL (pokemon_resolved, 7-day TTL), one row per Pokémon and gen.
Sub-resources: /pokemon/varieties/{id}, /forms/{id}, /moves/{id}, /smogon/{id},
/flavor-text/{id} — see backend/README.md.
```

### How Flutter uses it

```
resolvedPokemonProvider((id, gen))
  ├─ Fresh Hive entry 'resolved_{id}[_g{gen}]' → return; refresh in background
  ├─ Else GET /pokemon/{id}/resolved?gen → cache 7 d → return
  ├─ Backend down → Hive entry ≤ 24 h past expiry
  └─ Else (online) rebuild from pokemonDetailProvider + pokemonSpeciesProvider
       + cosmeticFormsProvider, patched with bundled PS stat/type overrides and
       learnset supplement moves → cache 24 h
```

### Gen-aware resolution example

```
Request: GET /pokemon/35/resolved?gen=5   (Clefairy in Gen 5)

Backend resolution:
  1. Fetch PokéAPI /pokemon/35  → types: ["Normal", "Fairy"] (modern)
  2. Load Showdown pokedex.json → base entry: types: ["Normal", "Fairy"]
  3. Scan gen overrides upward from gen=5:
       gen5/clefairy → { types: ["Normal"] }  ← FOUND, apply
  4. Result: types: ["Normal"]  ← correct Gen 5 value

Request: GET /pokemon/35/resolved?gen=6   (Clefairy in Gen 6)

  3. Scan gen overrides upward from gen=6:
       gen6 → no Clefairy entry
       gen7 → no Clefairy entry
       gen8 → no Clefairy entry
       gen9 → no Clefairy entry
       No override found → use base types: ["Normal", "Fairy"]
  4. Result: types: ["Normal", "Fairy"]  ← correct Gen 6+ value
```

---

## 11. Provider Dependency Map

```
Backend first (withBackendFallback → ApiClient → FastAPI)
  ├─ resolvedPokemonProvider((id, gen))        FutureProvider.family, KEEPALIVE, revalidates
  │    → ResolvedPokemon { detail, species, cosmeticForms, spriteUrls }
  ├─ pokemonVarietiesProvider((id, gen))       revalidates
  ├─ pokemonFormsProvider((id, gen))           revalidates
  ├─ pokemonMovesProvider((id, gen))           offline: PokéAPI moves + PS + machines.json
  ├─ validLearnsetProvider((id, gen))
  ├─ movesListProvider / itemsListProvider / abilitiesListProvider
  ├─ catalogMoveProvider / catalogItemProvider / catalogAbilityProvider
  └─ miscCategoryProvider(category), ribbonSpritesProvider   (/misc, no offline source)

PokéAPI direct (PokeApiRepository: memory maps → Hive 'pokeapi_cache' → network)
  ├─ pokemonListProvider                        Pokédex list
  ├─ pokemonByNameProvider(name)                autoDispose.family — selected variety
  ├─ pokemonDetailProvider(id), pokemonSpeciesProvider(id)   offline fallback inputs
  ├─ cosmeticFormsProvider(name)                offline fallback for form entries
  ├─ moveProvider(name), abilityProvider(name)  detail-screen extras
  ├─ evolutionChainProvider(chainId)
  ├─ pokemonEncountersProvider(id)
  └─ priorEvoMoveSetsProvider(...)

Drift (local DB, streams)
  ├─ foldersProvider, allTeamsProvider, teamByIdProvider(id), teamSlotsProvider(id)
  └─ favoritesSetProvider, settings (AppConfigs)

Formats
  ├─ formatServiceProvider                      assets/data/ps/formats.json
  ├─ allFormatsProvider                         gates slot validation and the move picker
  └─ slotValidationProvider(slot, format)       uses moves list + gen-filtered catalogs

Bundled data
  ├─ PokemonDataRegistry.instance               registry, box icons, ribbons (startup)
  └─ psDataServiceProvider                      shared/ps_data + machines.json (offline)
```

---

## Quick Reference: "I want to know X about a Pokémon"

| What you want                          | Provider / Source                              |
|----------------------------------------|------------------------------------------------|
| Name, types, stats, images             | `resolvedPokemonProvider((id, gen))`           |
| Gen-accurate types/stats (e.g. gen 5)  | `resolvedPokemonProvider((id, gen: 5))`        |
| Species info, varieties list           | `resolvedPokemonProvider(...).species`         |
| Variety data (Mega, G-Max, regional)   | `pokemonVarietiesProvider((id, gen))`          |
| Cosmetic form sprites                  | `pokemonFormsProvider((id, gen))`              |
| A selected variety's full PokéAPI entry| `pokemonByNameProvider("form-name")`           |
| What moves it can learn (gen-filtered) | `pokemonMovesProvider((id, gen))`              |
| Which TM teaches a move in a game      | `MoveLearnDetail.machine`, `BackendMoveEntry.machines` |
| Ability / move / item details          | `catalogAbilityProvider` / `catalogMoveProvider` / `catalogItemProvider` |
| Smogon competitive sets                | `GET /pokemon/smogon/{id}`                     |
| Where it appears in the wild           | `pokemonEncountersProvider(id)`                |
| Pre-evolution exclusive moves          | `priorEvoMoveSetsProvider(...)`                |
| Mega stone → which form it unlocks     | `PokemonDataRegistry.megaStoneMap`             |
| Form name override (PS → PokéAPI)      | `PokemonDataRegistry.psFormExceptions`         |
