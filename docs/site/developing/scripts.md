# Scripts

Maintenance scripts in `scripts/`, run by hand (not part of any build). Their
tests run in CI (`scripts-check.yml`). Full details, options and outputs for
each: [`scripts/README.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/scripts/README.md).

```bash
pip install -r scripts/requirements.txt
```

| Script | What it does | When to run it |
|---|---|---|
| `sync_ps_data.py` | Downloads and trims Pokémon Showdown data into `shared/ps_data/` (learnsets, pokedex, formats, moves, items, abilities) | When Showdown updates formats or data ([Game data updates](../operations/game-data.md)) |
| `sync_machines.py` | Builds `shared/machines.json` (every TM/HM/TR's move and type per game) from PokéAPI's CSVs; `--check` fails if stale | When PokéAPI adds games or machines |
| `build_icon_map.py` | Builds `shared/pokesprite_icons.json` (Pokémon name → box icon); `--check` fails if stale | After bumping a pinned icon repo |
| `capture_sprite_snapshot.py` | Records the backend's sprite URLs for a fixed set of Pokémon, for the sprite service's snapshot check | Against a **local** backend, when the snapshot fixture needs refreshing |
| `capture_item_sprite_snapshot.py` | Records every catalog item's sprite, for the item change report | Against a **local** backend with the sprite overlay off |
| `export_openapi.py` | Exports the backend's or sprite service's OpenAPI schema for the [API reference](../reference/index.md) | CI runs it; locally to preview the reference |
| `check_docs_site.py` | Checks this site for absolute links, possible secrets and a broken reference | CI runs it after every docs build |

The snapshot scripts empty caches: never point them at production.
