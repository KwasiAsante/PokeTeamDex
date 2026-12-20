# Backups

A hosted database's own restore window can be short (Neon's free plan keeps 6
hours), so `backend/backup/` runs a daily off-site copy on your server. It is a
**backup target only**: the API never reads from or writes to it.

| Container | What it does |
|---|---|
| `poketeamdex_backup_db` | `postgres:18` holding the latest restored copy; no published port |
| `poketeamdex_backup_runner` | At start, then daily at `BACKUP_HOUR_UTC`: `pg_dump` from your database → restore into `backup-db` → exact per-table row-count check → keep the newest `KEEP_DUMPS` dump files in `./dumps`. Retries once after 60 s. |

The [cache tables](caches.md) `pokemon_resolved` and `catalog_cache` are
copied as **schema only**: the API rebuilds their rows from PokéAPI, Showdown
and the sprite service, and they're most of the database, so copying them
would use up a hosted plan's data-transfer allowance (Neon free: 5 GB a month).
The row-count check skips them.

## Install

The runner image is `ghcr.io/kwasiasante/poketeamdex-backup:latest`. The
server needs two files from `backend/backup/`: `docker-compose.yml` and
`.env.example`.

```bash
mkdir -p <backup-dir> && cd <backup-dir>
# copy backend/backup/docker-compose.yml and backend/backup/.env.example here
cp .env.example .env && chmod 600 .env
docker compose pull && docker compose up -d
docker compose logs -f backup-runner     # expect "backup succeeded … tables=[…]"
```

| `.env` variable | Purpose |
|---|---|
| `SOURCE_URL` | The database to back up, in **CLI form**: `postgresql://…?sslmode=require` (not the API's asyncpg form) |
| `BACKUP_DB_PASSWORD` | Password for the local `backup-db` |
| `BACKUP_HOUR_UTC` | Hour (UTC) of the daily run; default `8` |
| `KEEP_DUMPS` | How many dump files to keep; default `14` |
| `BACKUP_IMAGE_TAG` | A branch name (`/` → `-`) to test a branch build |
| `LOKI_URL` | Optional, see [Logs](logs.md) |

**Update** (after a `backup.sh` change is released): `docker compose pull &&
docker compose up -d`. Re-copy `docker-compose.yml` only if it changed.

## Check it

```bash
docker ps --filter name=poketeamdex_backup_runner   # "(unhealthy)" = no success in 26 h
ls -lh dumps/
docker exec poketeamdex_backup_db psql -U backup poketeamdex -c 'SELECT count(*) FROM teams;'
```

## Restore

**Stop the runner first** so a scheduled run can't overwrite the copy:
`docker compose stop backup-runner`.

A restored database starts with **empty caches**. The API refills them as
it's used: the first look at each Pokémon is slower, and the moves, items and
abilities lists answer `503` until the catalog reload that runs at start
finishes.

### Option 1: into a new database (preferred)

Create a new database (for Neon: a new project, Postgres 18), then restore the
newest dump into it:

```bash
cd <backup-dir>
NEW='postgresql://<user>:<password>@<new-host>/<db>?sslmode=require'
docker run --rm -v "$PWD/dumps":/dump postgres:18 \
  pg_restore -v --no-owner --no-acl -d "$NEW" /dump/$(ls -t dumps | grep '\.dump$' | head -1)
```

Then set the API's `DATABASE_URL` to the new database (asyncpg form,
[see Neon](../database/neon.md#connection-string)), run `docker compose up -d` in
`<your-dir>`, and update `SOURCE_URL` before restarting the runner.

### Option 2: emergency, point the API at the local copy

Only if the database is down and you can't wait. Data is as of the last
successful backup, and writes made in this mode exist only locally.

```bash
cd <your-dir>
cp .env .env.db.bak
# In .env (no SSL inside Docker):
# DATABASE_URL=postgresql+asyncpg://backup:<backup-db-password>@backup-db:5432/poketeamdex
docker compose up -d                                          # recreates the API container
docker network connect poketeamdex-backup_default poketeamdex_api   # join the backup stack's network
docker restart poketeamdex_api
docker logs -f --tail=50 poketeamdex_api
```

The backup stack's compose file fixes its project name (`poketeamdex-backup`),
so its network is always `poketeamdex-backup_default`, whatever its folder. To
go back, dump `backup-db` from inside its network and restore
it into your real database (wipe its `public` schema first), then restore
`.env.db.bak` and `docker compose up -d`:

```bash
cd <backup-dir>
docker run --rm --network poketeamdex-backup_default -v "$PWD/dumps":/dump postgres:18 \
  pg_dump -Fc -n public --no-owner --no-acl \
  -d "postgresql://backup:<backup-db-password>@backup-db:5432/poketeamdex" -f /dump/failback.dump
```

!!! example "The owner's setup"
    `<backup-dir>` is `~/docker/services/poketeamdex-backup`.
