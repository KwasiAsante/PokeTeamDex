# Run your own

Your own PokeTeamDex server is two Docker containers, the **API** and the
**sprite service**, plus a PostgreSQL database. The app works with any copy:
you only change one setting.

| From | To | How |
|---|---|---|
| The app | Reverse proxy (TLS) | `https://<api-host>`, `https://<sprites-host>` |
| Reverse proxy | API container | port 8000 |
| Reverse proxy | Sprite service container | port 8010 |
| API container | Sprite service container | `http://sprites:8010` on the compose network |
| API container | PostgreSQL | `DATABASE_URL` |

Throughout these pages, `<your-dir>` is the folder on your server that holds
the compose file, `<api-host>` and `<sprites-host>` are the public hostnames
you give the two services.

!!! example "The owner's setup"
    `<your-dir>` = `~/docker/services/poketeamdex`, `<api-host>` =
    `poketeamdex.duckdns.org`, `<sprites-host>` = `sprites.poketeamdex.duckdns.org`
    (DuckDNS resolves both to the same IP), Caddy as the reverse proxy, and a
    free [Neon](https://neon.com) database.

## Prerequisites

- A machine with Docker and Docker Compose v2.
- A PostgreSQL database: a hosted one such as Neon (Postgres 18), or your own.
  See [Database](../database/index.md).
- Two hostnames pointing at the machine, and a reverse proxy that terminates
  TLS (Caddy, nginx, Traefik…).
- About 20 GB of disk for sprites: the first full import downloads ~6 GB, and the git sources keep roughly 3× their size on disk.

## 1. Get the compose file

Both images are public on GitHub Container Registry, no login needed:
`ghcr.io/kwasiasante/poketeamdex-backend` and
`ghcr.io/kwasiasante/poketeamdex-sprites`.

```bash
mkdir -p <your-dir> && cd <your-dir>
curl -fsSLO https://raw.githubusercontent.com/KwasiAsante/PokeTeamDex/main/backend/docker-compose.prod.yml
mv docker-compose.prod.yml docker-compose.yml
```

The file runs both containers in one project: the API on port 8000, the sprite
service on 8010, and the API reaches the sprite service at `http://sprites:8010`.

## 2. Create the env file

Create `.env` next to the compose file. Docker Compose reads it for the
`${…}` values in the compose file (the sprite service's settings), and the API
container loads it too once its `env_file:` line (`.env.prod` in the repo's
copy) points at it:

```bash
sed -i 's/env_file: .env.prod/env_file: .env/' docker-compose.yml
touch .env && chmod 600 .env      # keep it private; never commit it
```

Minimum:

| Variable | Value |
|---|---|
| `DATABASE_URL` | Your database in asyncpg form: `postgresql+asyncpg://<user>:<password>@<host>/<db>?ssl=require` ([details](../database/neon.md#connection-string)) |
| `SECRET_KEY` | Signs login tokens: `openssl rand -hex 32` |
| `PUBLIC_BASE_URL` | `https://<api-host>` |
| `NOTIFY_UPDATE_SECRET` | Admin secret for cache flushes: `openssl rand -hex 32` |
| `SPRITES_PUBLIC_BASE_URL` | `https://<sprites-host>` |
| `SPRITES_DATA_DIR` | Absolute path for the images, e.g. `/srv/poketeamdex-sprites` |
| `SHARED_DIR` | `/app/shared` (the game data baked into the image) |
| `PS_DATA_DIR` | `/app/shared/ps_data` |

!!! warning "Don't skip `SHARED_DIR` and `PS_DATA_DIR`"
    The image doesn't set them, and without them the API still starts and
    answers `/health` but runs without Showdown learnsets, moves, items, TM data
    or the form registry. If you started without them, add them, restart, then
    [flush the catalogs and Pokémon cache](../operations/caches.md).

Every other setting is optional; see [Configuration](configuration.md).

## 3. Start it

```bash
cd <your-dir>
docker compose pull && docker compose up -d
docker compose logs -f --tail=50          # the API runs its database migrations on start
curl -s http://localhost:8000/health      # {"status":"ok"}
curl -s http://localhost:8010/health      # {"status":"ok","files_dir":true}
```

Migrations run automatically on every API start (`start.sh` runs
`alembic upgrade head`), so a new database is set up for you.

## 4. Reverse proxy

Forward `<api-host>` to port 8000 and `<sprites-host>` to port 8010, both over
TLS. Both services are proxy-agnostic: they build their public URLs from
`PUBLIC_BASE_URL` / `SPRITES_PUBLIC_BASE_URL`, and the sprite service sends its
own CORS and cache headers. With Caddy:

```caddyfile
<api-host> {
    reverse_proxy <docker-host>:8000
}
<sprites-host> {
    reverse_proxy <docker-host>:8010
}
```

## 5. Import sprites

The sprite service starts empty. Run the first full import (about an hour,
~6 GB; it resumes if interrupted):

```bash
docker exec poketeamdex_sprites python -m app.importers import --all
```

Until it finishes, the API falls back to upstream image URLs, so the app
already works. More in [Sprite service → Imports](../sprites/imports.md).

## Point the app at your server

In the app: **Settings → App Configuration → API Base URL** →
`https://<api-host>` → **Save**. Then create an account on your server
(**Settings → Account → Sign In → Create Account**). Accounts don't carry over
between servers.

## Verify

```bash
curl -s https://<api-host>/health                       # {"status":"ok"}
curl -s https://<sprites-host>/health                   # {"status":"ok","files_dir":true}
curl -s -o /dev/null -w '%{http_code}\n' https://<api-host>/ps-data/version   # 200; 404 = SHARED_DIR / PS_DATA_DIR not set
curl -s https://<api-host>/pokemon/25/resolved | grep -o '"home":"[^"]*"'
# → "home":"https://<sprites-host>/files/pokeapi/…/other/home/25.png" once sprites are imported
```

Next: [keeping it running](../operations/index.md) (updates, backups, caches).
