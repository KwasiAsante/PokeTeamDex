# Deploy and update

## How images are published

| Image | Built by | When |
|---|---|---|
| `ghcr.io/kwasiasante/poketeamdex-backend:latest` | `deploy-backend.yml` | Push to `main` touching `backend/**` |
| `ghcr.io/kwasiasante/poketeamdex-sprites:latest` | `deploy-sprites.yml` (after its tests) | Push to `main` touching `sprites/**` or the `shared/` files it copies |
| `ghcr.io/kwasiasante/poketeamdex-backup:latest` | `deploy-backup.yml` | Push to `main` touching `backend/backup/**` |

The workflows only publish; your server pulls.

## Update

```bash
cd <your-dir>
docker compose pull && docker compose down && docker compose up -d
docker compose logs -f --tail=50
```

| Command | What it does |
|---|---|
| `docker compose pull` | Downloads the newest images |
| `docker compose down` | Stops and removes the containers (data in the database and `SPRITES_DATA_DIR` is untouched) |
| `docker compose up -d` | Starts fresh containers in the background; the API runs `alembic upgrade head` first |
| `docker compose logs -f --tail=50` | Follows the last 50 log lines |

Update one service only: `docker compose pull sprites && docker compose up -d sprites`.

Database migrations never need running by hand: every API start applies them.

## Check it's healthy

```bash
curl -s https://<api-host>/health          # {"status":"ok"}
curl -s https://<sprites-host>/health      # {"status":"ok","files_dir":true}
```

`files_dir: false` means the sprite service can't see its data folder: check
`SPRITES_DATA_DIR` with `docker compose config | grep -A1 'source:'`.

## After changing PUBLIC_BASE_URL

The `/pokemon` navigation links are stored in the 7-day `/resolved` cache, so
after first setting or changing `PUBLIC_BASE_URL`,
[flush that cache](caches.md#pokemon-data) once.

## Test a branch build

The sprite service and backup runner images are also built on pushes to other
branches, tagged with the branch name (`/` → `-`). The API image is built from
`main` only.

- Sprite service: set `SPRITES_IMAGE_TAG=<branch-with-dashes>` in `.env`, then
  `docker compose pull sprites && docker compose up -d sprites`. Remove it to
  go back to `latest`.
- Backup runner: `BACKUP_IMAGE_TAG` in the backup stack's `.env` (see
  [Backups](backups.md)).

!!! example "The owner's setup"
    `<your-dir>` is `~/docker/services/poketeamdex`; the env file there is
    `.env` (the repo's examples call it `.env.prod`; same contents).
