# Local setup

## Prerequisites

- Flutter **3.50.1** (the version CI pins; `pubspec.lock` is resolved with it)
- Docker + Docker Compose
- Python 3.12+ (scripts, and running the backend or sprite service without Docker)

## 1. Clone and fetch packages

```bash
git clone https://github.com/KwasiAsante/PokeTeamDex.git
cd PokeTeamDex
flutter pub get
```

## 2. Start the backend

```bash
cd backend
cp .env.example .env          # set SECRET_KEY to any random string for dev
docker compose up -d          # Postgres :5432, API :8009, sprite service :8010
curl http://localhost:8009/health
open http://localhost:8009/docs   # interactive docs (the local compose file sets DEBUG=true)
```

| Command | What it does |
|---|---|
| `docker compose up -d` | Starts Postgres, the API and the sprite service; the API runs migrations first |
| `docker compose down` | Stops them |
| `docker compose down -v` | Stops them and wipes the local database |

In `/docs`, **Authorize** takes the `access_token` from `POST /auth/login`
(*HTTPBearer*) or `NOTIFY_UPDATE_SECRET` for the admin endpoints.

The local sprite service starts empty; the API falls back to upstream image
URLs, so the app works without importing anything. To try imports locally, see
[Sprite service → Imports](../sprites/imports.md).

## 3. Run the app

```bash
flutter run                   # the connected device or emulator
flutter run -d chrome         # web
flutter run -d macos          # macOS desktop
```

Point the app at your local API: **Settings → API Base URL** →
`http://localhost:8009` (from the Android emulator: `http://10.0.2.2:8009`).

## Without Docker

```bash
# Sprite service
cd sprites && python -m venv .venv && .venv/bin/pip install -r requirements.txt
DATA_DIR=./data .venv/bin/uvicorn app.main:app --port 8010 --reload

# Backend (needs a reachable Postgres)
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt
DATABASE_URL=postgresql+asyncpg://dev:dev@localhost:5432/poketeamdex SECRET_KEY=dev DEBUG=true \
  .venv/bin/uvicorn app.main:app --port 8000 --reload
```

## After changing the app's database schema

```bash
dart run build_runner build --delete-conflicting-outputs
```

See [App database](../database/app-database.md) for the full checklist.
