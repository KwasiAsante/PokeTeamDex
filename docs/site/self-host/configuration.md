# Configuration

All settings are environment variables in the `.env` file next to the compose
file. Names only here; never paste real values into docs, issues or chats.

## API

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | *(required)* | PostgreSQL in asyncpg form: `postgresql+asyncpg://…?ssl=require`. See [Neon](../database/neon.md#connection-string). |
| `SECRET_KEY` | *(required)* | Signs login tokens (JWT). `openssl rand -hex 32`. Changing it signs everyone out. |
| `ALGORITHM` | `HS256` | JWT algorithm. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `43200` | Login lifetime (30 days). |
| `PUBLIC_BASE_URL` | empty | `https://<api-host>`. Prefix of the `/pokemon` navigation URLs; set it behind a TLS-terminating proxy or they come out as `http://`. Empty = taken from the request (fine locally). Changing it needs a [`/resolved` cache flush](../operations/caches.md). |
| `NOTIFY_UPDATE_SECRET` | empty | Secret for the `/admin` endpoints (`X-Admin-Secret`, `X-Notify-Secret`; `GET /admin/version` is public). Empty = those endpoints refuse every request. The sprite service uses it to flush the API's caches. |
| `SPRITE_SERVICE_URL` | `http://sprites:8010` in the compose file | Where the API asks for sprite URLs. Empty (`SPRITE_SERVICE_URL=`) = upstream URLs only. |
| `SPRITE_SERVICE_TIMEOUT` | `2` | Seconds to wait for the sprite service; after a failure it is skipped for 30 s. |
| `DEBUG` | `false` | `true` serves interactive API docs at `/docs`, `/redoc`, `/openapi.json`. Keep it off on a public server. |
| `APP_VERSION` | `1.0.0` | Version `GET /admin/version` reports until the first release notification after a restart. |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | `{}` | Firebase service account for release push notifications. `{}` = no push. |
| `LOKI_URL` | `http://loki:3100` | Loki push URL for logs. Logs also go to stdout and `LOG_DIR`. See [Logs](../operations/logs.md). |
| `LOG_DIR` | `./logs` | Folder for the rotating log file. |
| `SHARED_DIR` | `/app/shared` in the image | Game data folder (Showdown data, form registry, TM data, ribbons). The image sets it; leave it unless you run the API outside Docker (code default `../shared`). |
| `PS_DATA_DIR` | `/app/shared/ps_data` in the image | Showdown data folder. The image sets it; outside Docker the code default is `../shared/ps_data`. |
| `NEON_API_KEY` | empty | Neon API key for [usage alerts](../database/neon.md#usage-alerts); a key scoped to the project. Empty = monitor off. |
| `NEON_PROJECT_ID` | empty | The Neon project to watch (Project settings). Empty = monitor off. |
| `NEON_CHECK_INTERVAL_S` | `900` | Seconds between usage checks. |
| `NEON_ALERT_PCT` / `NEON_SWITCH_PCT` | `50` / `90` | Usage percentages that alert, once each per billing period. At `NEON_SWITCH_PCT` the API also [switches to the local copy](../database/neon.md#automatic-switching) (`DB_AUTO_SWITCH`). |
| `NEON_TRANSFER_LIMIT_BYTES` | `5000000000` | Monthly data-transfer limit (free plan: 5 GB). |
| `NEON_COMPUTE_LIMIT_SECONDS` | `360000` | Monthly compute limit, in the unit of Neon's `compute_time_seconds`. `0` = don't check compute. |
| `NEON_API_URL` | `https://console.neon.tech/api/v2` | Neon API base URL. |
| `DISCORD_WEBHOOK_URL` | empty | Discord webhook for the API's alerts. May be the sprite service's webhook. Empty = alerts are only logged. |
| `DB_STATE_PATH` | `/state/database.json` | What the API remembers across restarts: which database is active, whether the local copy is stale, alerts sent this period. Mount a volume at `/state`, or a recreated container goes back to `DATABASE_URL` and repeats alerts. |
| `LOCAL_DATABASE_URL` | empty | The local backup copy (`backup-db`), asyncpg form, that the API can [switch to](../operations/backups.md#option-2-emergency-switch-the-api-to-the-local-copy). Empty = switching off. |
| `DB_AUTO_SWITCH` | `true` | With `LOCAL_DATABASE_URL` set, the API [switches by itself](../database/neon.md#automatic-switching): to the local copy at `NEON_SWITCH_PCT` or when Neon refuses connections over its quota, and back after the reset. `false` = only `POST /admin/database/switch`. |
| `BACKUP_DIR` | empty | The backup runner's dump folder, mounted read-only (for example at `/backups`). Tells how old the local copy is when the API moves to it without copying. Empty = "unknown". |

## Sprite service

Compose fills these into the sprite container, so they must be in the `.env`
**in the same folder as the compose file that defines the sprite service**
(not `env_file:`; the container never reads them directly).

| Variable | Default | Purpose |
|---|---|---|
| `SPRITES_PUBLIC_BASE_URL` | the owner's sprites host | `https://<sprites-host>`. Every file URL is built from it. |
| `SPRITES_DATA_DIR` | `./sprites-data` | Host folder with the images (mounted at `/data`). Use an absolute path. |
| `SPRITES_IMAGE_TAG` | `latest` | A branch name (`/` → `-`) to test a branch build. |
| `SPRITES_ADMIN_SECRET` | empty | Secret for the admin API (`X-Admin-Secret`). Empty = admin API answers 403. `openssl rand -hex 32`. |
| `SPRITES_ADMIN_EMAILS` | empty | PokeTeamDex accounts allowed into the admin UI, comma-separated. Empty = UI off. |
| `SPRITES_SESSION_SECRET` | empty | Signs the admin UI session cookie. Empty = a new key per start (signs everyone out). |
| `SPRITES_BACKEND_URL` | `http://api:8000` | The API, for admin sign-in and cache flushes. Change it when the services are in different compose projects. |
| `SPRITES_BACKEND_ADMIN_SECRET` | `NOTIFY_UPDATE_SECRET` | The API's admin secret, if this `.env` doesn't have `NOTIFY_UPDATE_SECRET`. |
| `SPRITES_DISCORD_WEBHOOK_URL` | empty | Discord webhook that imports report to (started, errors, finished). |
| `SPRITES_LOKI_URL` | the API's `LOKI_URL` | Loki push URL for the sprite service's logs; empty = off. |

Inside the container these become `PUBLIC_BASE_URL`, `DATA_DIR`,
`ADMIN_SECRET`, `ADMIN_EMAILS`, `SESSION_SECRET`, `BACKEND_URL`,
`BACKEND_ADMIN_SECRET`, `DISCORD_WEBHOOK_URL` and `LOKI_URL`; `SHARED_DIR` and
`LOG_DIR` (default `<DATA_DIR>/logs`) only matter outside Docker.

Check what Compose resolved, e.g. the data folder:

```bash
docker compose config | grep -A1 'source:'
```
