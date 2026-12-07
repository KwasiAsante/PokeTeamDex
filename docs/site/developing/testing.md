# Testing

| Suite | Where | Run | CI |
|---|---|---|---|
| Flutter | `test/` | `flutter test` | `pr-check.yml` on every PR (with `flutter analyze`) |
| Backend | `backend/tests/` | `cd backend && python -m pytest -q` | `backend-check.yml` |
| Sprite service | `sprites/tests/` | `cd sprites && python -m pytest -q` | `deploy-sprites.yml` (before the image build) |
| Scripts | `scripts/tests/` | `cd scripts && python -m pytest -q` | `scripts-check.yml` |
| Docs site | `docs/site/` | see [below](#docs-site) | `deploy-docs.yml` |

## Flutter

```bash
flutter analyze                       # CI fails on any issue, infos included
flutter test                          # everything
flutter test test/unit/               # pure Dart logic
flutter test test/widget/             # widgets with an in-memory Drift DB
flutter test test/integration/        # multi-layer, real Drift DB (CRUD, sync, migrations)
flutter test --coverage && genhtml coverage/lcov.info -o coverage/html
```

`test/helpers/` has `pumpTestApp()` (ProviderScope + router) and
`openTestDatabase()` (in-memory Drift). Per-file breakdown:
[`test/README.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/test/README.md).

## Backend

```bash
cd backend && python -m pytest -q
```

No secrets needed: `tests/conftest.py` sets dummy settings, and PokéAPI and the
sprite service are mocked. Tag sync and migration tests need a real Postgres
and are skipped unless `TEST_DATABASE_URL` is set. They drop every table, so
only point it at the local dev database:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://dev:dev@localhost:5432/poketeamdex python -m pytest tests/test_sync_tags.py
```

Then sign up again in the app before testing sync locally. Never point it at
production.

## Sprite service and scripts

```bash
cd sprites && python -m pytest -q
cd scripts && pip install -r requirements.txt && python -m pytest -q
```

`SPRITES_SNAPSHOT_DATA_DIR` (a data folder with a built index) turns on the
sprite service's real-data snapshot tests.

## Docs site

```bash
python scripts/export_openapi.py --service backend --out docs/site/reference/backend.json --python backend/.venv/bin/python
python scripts/export_openapi.py --service sprites --out docs/site/reference/sprites.json --python sprites/.venv/bin/python
zensical build -f mkdocs.yml --clean --strict     # broken links fail
python scripts/check_docs_site.py                 # absolute links, secrets, the built reference
```

The backend and sprite service tests also check that every route is in the
API reference with an explicit `summary=`.
