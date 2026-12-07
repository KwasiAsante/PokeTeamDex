# Developing

PokeTeamDex is a monorepo:

| Folder | What | Stack |
|---|---|---|
| `lib/` | The app | Flutter, Riverpod, Drift, GoRouter |
| `backend/` | The API | FastAPI, SQLAlchemy (async), Alembic, PostgreSQL |
| `sprites/` | The sprite service | FastAPI, SQLite index, Jinja2 + htmx admin UI |
| `shared/` | Game data both sides read | JSON (Showdown data, registry, icon map, TMs) |
| `scripts/` | Data generators and checks | Python |
| `docs/site/` | This site | Zensical |

- [Local setup](local-setup.md): run everything on your machine
- [Project structure](project-structure.md): where things live, architecture notes
- [Testing](testing.md): every test suite and how to run it
- [Scripts](scripts.md): data sync and maintenance scripts
- [CI workflows](ci.md): what runs on PRs, merges and tags
- [Building apps](building.md): building each platform from source
- [Releases](releases.md): versioning and tagging
- [Conventions](conventions.md): branches, commits, PRs, data contracts
