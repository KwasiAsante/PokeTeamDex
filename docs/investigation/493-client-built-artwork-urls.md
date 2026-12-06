# Investigation: Client-Built G-Max and HOME Artwork URLs

**Issue:** [#493](https://github.com/KwasiAsante/PokeTeamDex/issues/493)  
**Branch:** `investigation/client-built-artwork-urls`  
**Status:** Investigation complete, ready for implementation

---

## 0. Summary

The #360 rule: every Pokémon image URL comes from the backend's `SpriteUrlsFull`, which is the sprite service's choice with admin pins applied. The client never builds one.

The team screens break this in two ways:
- **G-Max artwork** on the team detail card and the slot config screen.
  - The app fetches the `-gmax` variety from **PokéAPI directly**.
  - It then builds a GitHub HOME URL from the variety's id.
  - So it ignores sprite admin pins and the self-hosted sprite service, and makes an extra PokéAPI call per G-Max slot.
- **Two small thumbnails** are base-species HOME art built from the id, so forms, Megas, G-Max and shiny are ignored:
  - the "Select Pokémon for Team" dialog (box → team)
  - the move/copy slot sheet

**The fix is client-only.** The backend's `/pokemon/varieties/{id}` already returns every G-Max variety with a complete sprite set (all 34 checked on prod). G-Max can read it exactly the way Mega already does.

| Decision | Choice |
|---|---|
| G-Max artwork source | The `-gmax` entry in `pokemonVarietiesProvider`, the same as Mega. `pokemonByNameProvider` is no longer used for G-Max. |
| G-Max lookup | **One shared helper** (`gmaxVarietyFor`) used by the team list, instance picker, team detail and slot config, with one priority everywhere: **G-Max > Mega > variety form > cosmetic form > base**. |
| Thumbnails (box → team dialog, move/copy sheet) | The team list's `TeamSlotSprite` icon: form/Mega/G-Max/shiny-aware and already cached. |
| `pokemonHomeUrl` / `pokemonHomeShinyUrl` | **Deleted.** No callers remain, and the offline HOME fallback already lives in `sprite_url_builder.dart`. |
| Other client-built URLs (slot picker, location detail) | Out of scope: tracked in a new, separate issue. |
| Backend changes | None. |

---

## 1. Current State

### 1.1 Client-built URLs in scope

| # | Where | What it shows | How the URL is made |
|---|---|---|---|
| 1 | `lib/features/teams/presentation/team_detail_screen.dart:967-990` (`_FilledSlotCard`) | G-Max artwork on the slot card | `pokemonByNameProvider('$gmaxSpeciesName-gmax')` (`:973`), a **PokéAPI call**, then `pokemonHomeUrl(id)` / `pokemonHomeShinyUrl(id)` (`:979`); PokéAPI official artwork as its fallback |
| 2 | `lib/features/teams/presentation/slot_config_screen.dart:696-700`, `:830-843`, `:925` | G-Max header art; the G-Max toggle's "Loading form…" state | Same as #1 |
| 3 | `lib/features/teams/presentation/team_detail_screen.dart:1677` (`_DemoteSlotSelectionDialog`, opened from `:562` when a box with more than 6 Pokémon becomes a team) | 40 px thumbnail per slot | `pokemonHomeUrl(slot.pokemonId)`: base species only |
| 4 | `lib/features/teams/presentation/move_copy_slot_sheet.dart:505` (`_SlotTile`, "Slot N — replace") | 40 px thumbnail of the slot's current Pokémon | Same as #3 |
| 5 | `lib/features/teams/presentation/instance_picker_sheet.dart:276-277` | Last-resort image while backend data loads | `homeUrl ??= pokemonHomeUrl(slot.pokemonId)` |

The helpers (`lib/shared/widgets/pokemon_sprite.dart:74-78`) hardcode `https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/home/{id}.png` (and `.../home/shiny/{id}.png`).

Mega, by contrast, already follows the rule: `megaVariety.spriteUrls?.home` / `homeShiny` / `officialArtwork` (`team_detail_screen.dart:953`).

### 1.2 How each screen picks the G-Max variety today

| Screen | Source | Match | Priority | Gate |
|---|---|---|---|---|
| Team list, `_SlotSpriteFormAware` (`teams_screen.dart:2287`) | `pokemonVarietiesProvider` | `v.isGmax && (v.name == formName \|\| v.name.contains("$formName"))`, else the first `isGmax` | G-Max > Mega > form (`:2307`) | Format `mechanics.hasGigantamax` |
| Instance picker (`instance_picker_sheet.dart:246`) | `pokemonVarietiesProvider` | Same loose match, but **only when there is no form** | Form > Mega > G-Max | Slot flags only |
| Team detail card (`team_detail_screen.dart:967`) | **PokéAPI** `pokemonByNameProvider` | `'${formVariety?.name ?? pokemon.name}-gmax'` | Form sprite, then G-Max/Mega as an artwork override | `gmaxMoveForSpecies` |
| Slot config (`slot_config_screen.dart:696`) | **PokéAPI** `pokemonByNameProvider` | Same as the team detail card | Same as the team detail card | `gmaxMoveForSpecies` + format mechanics |

When `formName` is null, the loose match becomes `contains("null")` and falls through to "the first `isGmax` variety". That is correct for Urshifu and Toxtricity only because of the order the backend lists them in.

---

## 2. Research Findings

### 2.1 The backend already has every G-Max variety, with artwork

Checked `GET /pokemon/varieties/{id}` on prod for all 32 G-Max species in `lib/features/teams/data/dynamax_data.dart`:

- **34 G-Max varieties.** Urshifu and Toxtricity have two each.
- **Every one is complete:** `is_gmax: true`, plus `home`, `home_shiny`, `official_artwork` and `official_artwork_shiny`, all served by the self-hosted sprite service (`/files/pokeapi/<revision>/…`).
- **Names follow `<default variety or form>-gmax`:**

| Species | Default variety | G-Max varieties |
|---|---|---|
| Charizard | `charizard` | `charizard-gmax` |
| Urshifu | `urshifu-single-strike` | `urshifu-single-strike-gmax`, `urshifu-rapid-strike-gmax` |
| Toxtricity | `toxtricity-amped` | `toxtricity-amped-gmax`, `toxtricity-low-key-gmax` |
| Pikachu | `pikachu` | `pikachu-gmax` (cap and cosplay forms have none) |

So the exact name `'<active battle form or default variety>-gmax'` identifies the right G-Max for every species. No guessing is needed.

### 2.2 Offline

`pokemonVarietiesProvider`'s offline fallback (`lib/services/pokemon_resolved/pokemon_resolved_providers.dart:249`):
- builds each variety from PokéAPI, sets `isGmax` from the name, and calls `buildVarietySpriteUrls(...)` (`lib/services/pokemon_resolved/sprite_url_builder.dart:346`);
- that fills `home`, `homeShiny` and `officialArtwork` from PokéAPI's own sprite JSON.

So the existing offline path already supplies G-Max artwork, and the widgets need no fallback of their own.

If a single variety fetch fails, the fallback keeps a slim stub (name and id, no sprites). The card then shows the base sprite, the same as Mega does today.

### 2.3 Other client-built URLs (out of scope)

| Where | What | Tracked in |
|---|---|---|
| `lib/features/teams/presentation/slot_picker_screen.dart:357` | `PokemonListEntry.imageUrl`: PokéAPI list artwork, or a GitHub URL built from the id. The tile already watches `resolvedPokemonProvider`. | New issue |
| `lib/features/locations/presentation/location_detail_screen.dart:367` | Showdown gen 5 sprite URL built from the Pokémon's name | New issue |
| `lib/services/pokeapi/models/evolution_chain.dart:32` | `EvolutionNode.spriteUrl`: unused | New issue |

### 2.4 Client-side URLs that are acceptable

These are used only when the backend gives no URL, or on the PokéAPI offline path. They stay:
- `lib/data/pokemon_data_resolver.dart` (`_spritesBase` fallbacks after the backend URL)
- `lib/features/pokedex/providers/resolved_pokemon_provider.dart` (female form patch when PokéAPI has no sprite)
- `lib/services/pokemon_resolved/sprite_url_builder.dart` (the offline path)
- `lib/services/pokemon_resolved/self_hosted_sprites.dart` (the upstream GitHub copy of a sprite service file, tried when the service is down)

---

## 3. Investigation Questions Answered

**1. Which call sites build HOME (or other) sprite URLs on the client, and what does each one show?**  
The five in §1.1:
- G-Max artwork on the team detail card and in slot config
- the two 40 px thumbnails (box → team dialog, move/copy sheet)
- the instance picker's loading fallback

Two more screens, the slot picker and location detail, build URLs too (§2.3) and go in a separate issue.

**2. Does the backend `/varieties` response already include the `-gmax` variety with its `sprite_urls`?**  
Yes, all 34, each with `home`, `home_shiny`, `official_artwork` and `official_artwork_shiny` (§2.1). G-Max can use `varietiesData` exactly as Mega does, and `pokemonByNameProvider` is no longer needed for G-Max.

**3. Is there a case where the backend has no artwork for a G-Max form, so the client fallback is still needed?**  
- **Online:** no.
- **Offline:** the varieties provider's existing fallback already builds G-Max artwork from PokéAPI's sprite JSON (§2.2).
- **A failed per-variety fetch:** falls back to the base sprite, like Mega.

**4. Can `pokemonHomeUrl` / `pokemonHomeShinyUrl` be deleted entirely, or do they belong in the offline fallback?**  
Deleted. After Tasks 1 and 2 nothing calls them, and the offline HOME fallback already lives in `sprite_url_builder.dart` (`buildVarietySpriteUrls`). The instance picker shows `PokemonSprite`'s placeholder while data loads, instead of a client-built URL.

---

## 4. Design

### 4.1 One G-Max lookup

```dart
/// The G-Max variety of [baseName] — the active battle form's variety name,
/// else the default variety's name — or null.
VarietyBackendData? gmaxVarietyFor(
  List<VarietyBackendData>? varieties,
  String baseName,
) =>
    varieties
        ?.where((v) => v.isGmax == true && v.name == '$baseName-gmax')
        .firstOrNull;
```

It lives in `lib/services/pokemon_resolved/` beside the variety models.

All four screens use it:
- the team list (`_SlotSpriteFormAware`)
- the instance picker
- the team detail card (`_FilledSlotCard`)
- slot config

### 4.2 One priority and one gate

- **Active when:** `hasGigantamax && gigantamaxEnabled && gmaxMoveForSpecies(baseName) != null`, plus the screen's existing format check where it has one (team list, slot config).
- **Sprite priority:** G-Max > Mega > variety form > cosmetic form > base.
- **G-Max artwork:** `home` / `homeShiny`, falling back to `officialArtwork` / `officialArtworkShiny`. This is the same shape as the Mega artwork code.
- **Team detail requests:** the #499 gate in `_FilledSlotCard` must request varieties when G-Max is active. Today G-Max reads PokéAPI, so the gate leaves it out.
- **Slot config loading:** the G-Max toggle's "Loading form…" state follows `pokemonVarietiesProvider` instead of `pokemonByNameProvider`.

### 4.3 Thumbnails

`_DemoteSlotSelectionDialog` and `move_copy_slot_sheet.dart`'s `_SlotTile` show `TeamSlotSprite` (`teams_screen.dart:2098`), the team list's own form-aware icon. It's the same image the team list has already cached, so these dialogs make no new image requests.

---

## 5. Risks

| Risk | Mitigation |
|---|---|
| G-Max art shows the base sprite for a moment while varieties load | The same behaviour as Mega today; varieties are cached (stale-while-revalidate, #496) |
| A failed per-variety fetch on the offline path leaves a stub with no sprites | Falls back to the base sprite, like Mega |
| The shared lookup changes the team list and instance picker | Widget tests for Charizard, Urshifu Rapid Strike and Toxtricity Low Key G-Max, shiny, and "factor set but not enabled" |
| The #499 request gate change brings back a varieties request for G-Max slots | Only for slots with G-Max enabled, and it replaces a PokéAPI call |

---

## 6. Implementation Plan

Each task ships on its own branch and PR. Sub-issues inherit `bug` and `pokémon-details` from #493.

| # | Task | Depends on |
|---|---|---|
| 1 | **G-Max from backend varieties, one shared lookup** (§4.1–4.2). Details below the table. | — |
| 2 | **Thumbnails from the team list icon; delete the HOME helpers** (§4.3). Details below the table. | 1 |

**Task 1 details**
- Add `gmaxVarietyFor` and use it in the team list, instance picker, team detail card and slot config.
- Remove `pokemonByNameProvider` for G-Max.
- One priority order everywhere.
- Request varieties for G-Max in `_FilledSlotCard`.
- Tests:
  - G-Max art from varieties for Charizard, Urshifu Rapid Strike and Toxtricity Low Key, shiny included
  - `pokemonByNameProvider` is never called
  - the instance picker shows G-Max for a form slot
  - G-Max factor set but not enabled shows the base form
  - unit tests for the helper
  - update `test/widget/team_detail_slot_fetch_test.dart`
- Update `lib/features/README.md`.

**Task 2 details**
- `TeamSlotSprite` in the box → team dialog and the move/copy sheet.
- No client fallback in the instance picker.
- Delete `pokemonHomeUrl` / `pokemonHomeShinyUrl`.
- A source scan test so `lib/` has no `other/home/` URL literal outside `sprite_url_builder.dart`.
- Widget tests for both dialogs.
- Update `lib/shared/README.md` and `lib/features/README.md`.

### Out of scope (new issue)

Client-built sprite URLs in the slot picker (`slot_picker_screen.dart:357`) and location detail (`location_detail_screen.dart:367`), plus the unused `EvolutionNode.spriteUrl` (`evolution_chain.dart:32`). Labels: `bug`, `pokémon-details`.
