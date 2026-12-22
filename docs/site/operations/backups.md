# Backups

A hosted database's own restore window can be short (Neon's free plan keeps 6
hours), so `backend/backup/` runs a daily off-site copy on your server. The
API uses that copy only when it [switches to it](database-failover.md)
while the hosted database is unavailable.

| Container | What it does |
|---|---|
| `poketeamdex_backup_db` | `postgres:18` holding the latest restored copy; no published port |
| `poketeamdex_backup_runner` | At start, then daily at `BACKUP_HOUR_UTC`: `pg_dump` from your database → restore into `backup-db` → exact per-table row-count check → keep the newest `KEEP_DUMPS` dump files in `./dumps`. Retries once after 60 s. While the API runs on `backup-db`, it only dumps `backup-db` instead (see below). |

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
| `API_STATE_DIR` | The API's state folder (the host folder mounted at the API's `/state`); default `../state`. Mounted read-only so the runner follows the API's database. |

**While the API runs on `backup-db`** (the state file says `"active": "local"`),
each run dumps `backup-db` with the same flags into `./dumps`, checks the dump
reads back, and rotates as usual. It doesn't restore (that would replace the
live data) and doesn't connect to your hosted database. Log lines say
`mode=local` or `mode=neon`; the health check is the same in both. If the API
switches during a run, the run keeps its dump and skips the restore. A state
file that exists but can't be read fails the run. Without `API_STATE_DIR`
pointing at the right folder the runner always restores, so set it before
relying on a switch.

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

### Option 2: switch the API to the local copy

The API can run on `backup-db` itself, with no restore: it
[switches by itself](database-failover.md) when Neon's quota runs out, or with
`POST /admin/database/switch`. While it does, the runner only dumps `backup-db`
(see [Install](#install)). Setup, the switch calls and reconciling afterwards
are on [Database failover](database-failover.md).

!!! example "The owner's setup"
    `<backup-dir>` is `~/docker/services/poketeamdex/backup`, beside the API's `state/` folder, so the default `API_STATE_DIR` fits.
