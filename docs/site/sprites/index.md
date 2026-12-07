# Sprite service

PokeTeamDex hosts its own Pokémon images: the **sprite service** imports them
from public sources, indexes every file by Pokémon, and tells the API which
file fills each image field. If it's down, the API falls back to upstream URLs,
so the app keeps working.

| Part | Path | Who uses it |
|---|---|---|
| Files | `/files/<source>/<revision>/<path>` | Anyone: the images, cached forever (a revision never changes) |
| Lookup API | `/v1/...` | The API: which file fills each image field |
| Admin API | `/v1/admin/...` | Scripts, with `X-Admin-Secret` |
| Admin UI | `/admin` | You, signed in with a PokeTeamDex account |

## How a file is chosen

Each image is one of 16 fields: a slot (`official_artwork`, `home`,
`game_front`, `icon`) plus optional `_female` and `_shiny`, e.g.
`home_female_shiny`. For each field:

1. a **pin** for that Pokémon (an exact file, for every gen or one) wins;
2. otherwise the field's **rules**: ordered candidate lists (source, style,
   gen…). The Pokémon's own list beats the global one, a field beats its slot,
   and a gen beats "every gen".

Items and misc art (ribbons, marks, type icons…) work the same way with one
field, `sprite`.

## Pages

- [Imports](imports.md): getting and updating the images
- [Admin UI](admin-ui.md): browsing, pinning, defaults, unmatched files
- [Preferences and pins](preferences.md): the same from scripts and the CLI
- [Index and checks](index-and-checks.md): what the index knows, coverage, snapshots
- Setup: [Run your own](../self-host/index.md), [Running the sprite service](../operations/sprite-service.md), [Configuration](../self-host/configuration.md#sprite-service)
- API: [Sprite service API reference](../reference/sprites.md)
