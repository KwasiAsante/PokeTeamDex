# Project structure

| Path | What's there | Map |
|---|---|---|
| `lib/` | The Flutter app: `features/` (screens per area), `services/` (API, sync, catalog, format engine…), `database/` (Drift), `shared/`, `router/` | [`lib/README.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/lib/README.md) |
| `backend/` | FastAPI app (`app/routers`, `models`, `schemas`, `services`), Alembic migrations, compose files, the backup stack | [`backend/README.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/backend/README.md) |
| `sprites/` | Sprite service: importers, index, lookup, admin API and UI | [`sprites/README.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/sprites/README.md) |
| `shared/` | `ps_data/` (Showdown data), `pokemon_registry.json` (forms and labels), `pokesprite_icons.json`, `machines.json`, `ribbons.json`: one copy for the app and the backend | |
| `scripts/` | Data generators and checks | [Scripts](scripts.md) |
| `test/` | Flutter tests | [`test/README.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/test/README.md) |
| `docs/` | This site's sources (`site/`), architecture notes, investigations, design specs | |
| `.github/workflows/` | CI | [CI workflows](ci.md) |

Every source folder has a README with a file-by-file map.

## Architecture

How the pieces fit together lives in the repository for now (moving it here is
[#546](https://github.com/KwasiAsante/PokeTeamDex/issues/546)):

- The root [README](https://github.com/KwasiAsante/PokeTeamDex/blob/main/README.md):
  architecture overview, navigation and state management, the Drift schema,
  feature modules, the services layer, the format engine, database models,
  authentication, the sync system and data-flow diagrams.
- [`docs/architecture/data-flow.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/docs/architecture/data-flow.md):
  how data moves through the app, what each screen fetches, and how forms
  work.
- [`docs/investigation/`](https://github.com/KwasiAsante/PokeTeamDex/tree/main/docs/investigation):
  the research and plans behind larger features.
