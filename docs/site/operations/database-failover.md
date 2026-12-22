# Database failover

The API can run on either of two databases and move between them without a
restart:

- **`neon`**: the hosted database, `DATABASE_URL`;
- **`local`**: the [backup stack](backups.md)'s `backup-db`, `LOCAL_DATABASE_URL`.

It watches Neon's [free-plan usage](../database/neon.md#usage-alerts) and
moves to the local database before Neon cuts it off. After the quota resets,
it moves back to Neon. Every move is posted to Discord.

| Part | What it does |
|---|---|
| Usage monitor | Every `NEON_CHECK_INTERVAL_S` (15 min), reads the project's usage from Neon's API, without waking the database. Alerts at `NEON_ALERT_PCT` (50%) and `NEON_SWITCH_PCT` (90%) and spots the reset. |
| Switch | Pauses writes, copies the data to the other database (exact row-count check), migrates it, moves every new session there, and records it. Anything failing leaves the API where it was. |
| State file | `DB_STATE_PATH` (`/state/database.json`): the active database, whether the local data is stale, and alerts already sent. A restart stays on the active database. |
| Backup runner | Reads the same state file. While the API is on `backup-db` it only dumps it, so it never restores Neon over live data. |

## Set up

1. **Backup stack.** [Install it](backups.md#install) and let one backup
   succeed, so `backup-db` holds a copy. Set `API_STATE_DIR` in its `.env`
   to the API's state folder (default `../state`).
2. **API `.env`** ([Configuration](../self-host/configuration.md#api)). No SSL
   inside Docker:

    ```bash
    LOCAL_DATABASE_URL=postgresql+asyncpg://backup:<backup-db-password>@backup-db:5432/poketeamdex
    NEON_API_KEY=<project-scoped key>
    NEON_PROJECT_ID=<project id>
    DISCORD_WEBHOOK_URL=<webhook>
    BACKUP_DIR=/backups          # optional, with the dumps mount below
    ```

3. **API compose service.** Put it on the backup stack's network, and give it a
   state folder. The backup stack's compose file fixes its project name
   (`poketeamdex-backup`), so its network is always `poketeamdex-backup_default`:

    ```yaml
    services:
      <api-service>:
        networks:
          - <its existing networks>
          - poketeamdex-backup_default
        volumes:
          - ./state:/state                     # DB_STATE_PATH
          - <backup-dir>/dumps:/backups:ro     # optional: how old the local copy is

    networks:
      poketeamdex-backup_default:
        external: true
    ```

4. Start the backup stack first, because it creates the network. Then
   `docker compose up -d` the API.
5. Check it: `GET /admin/database` ([below](#check-and-switch-by-hand)) should
   show `local_configured: true`, `auto_switch: true`, and a `usage` block.

Without `NEON_API_KEY` the monitor is off. The API still moves to the local
copy when Neon refuses connections, and the switch endpoint works.
`DB_AUTO_SWITCH=false` turns all automatic moves off and leaves only the
endpoint.

## What happens when

| When | What the API does |
|---|---|
| Usage reaches 50% | Alert. |
| Usage reaches 90% while on Neon | Alert, then copies Neon to `backup-db` and switches to it. On failure it stays on Neon, alerts once, and retries at every check. |
| The quota resets while on a copied local database | Copies the local data back to Neon and switches back. It retries at every check until Neon accepts connections. |
| Neon refuses a connection over its quota | **Emergency switch**: moves to `backup-db` as it is, because Neon can't be read. Happens at startup (before migrations) or on the first failed request. The local data dates from the last backup, so it's marked **stale**. |
| The quota resets while on a stale copy | Only a red alert. See [Reconcile after an emergency switch](#reconcile-after-an-emergency-switch). |

The emergency switch only happens if the 90% switch was missed: Neon's figures
are approximate, a spike can land between two checks, or the monitor is off.

## What users see

- **Reads keep working** throughout.
- **Writes pause during a switch.** Saving, syncing and signing up get `503`
  with `Retry-After` for as long as the copy takes, usually seconds. The app
  keeps its changes queued, shows "Some changes failed to sync and will retry
  automatically.", and sends them at the next sync. Sign-in isn't paused.
- **Nothing is lost on a switch with a copy**, because writes are paused while
  it copies.
- **After an emergency switch**, the server's data goes back to the last
  backup. Changes synced to Neon after that stay on the devices that made
  them, but the server no longer has them. See below.

## Check and switch by hand

Both endpoints need the `X-Admin-Secret` header (`NOTIFY_UPDATE_SECRET`).
They're described in full in the [API reference](../reference/backend.md).

```bash
A=https://<api-host>
H="X-Admin-Secret: $NOTIFY_UPDATE_SECRET"     # export it from your .env first
curl -H "$H" "$A/admin/database?refresh=true"
```

| Field | Meaning |
|---|---|
| `active` | `neon` or `local` |
| `auto_switch` | Whether the API switches by itself |
| `stale_since` | Set after an emergency switch: when the local data dates from (the last backup), or `unknown` without `BACKUP_DIR` |
| `sync_back_pending` | The quota has reset; the API is switching back at each check |
| `usage`, `alerts_sent`, `monitor` | The monitor's last reading, this period's alerts, and its health |

`POST /admin/database/switch`:

| Call | Use |
|---|---|
| `?to=local` | Planned switch with a copy, while Neon still works |
| `?to=neon` | Back to Neon with a copy of the local data |
| `?to=local&copy=false&force=true` | Emergency, for an outage other than the quota: the local copy as it is (marked stale) |
| `?to=neon&force=true` | Back to Neon from a stale copy, **replacing** Neon's data. Only after reconciling. |

If the API can't start at all (its migrations fail because Neon refuses
connections for some reason other than the quota), write the state file by
hand and restart it:

```bash
echo '{"active": "local"}' > <your-dir>/state/database.json
docker restart <api-container>
```

## Reconcile after an emergency switch

After an emergency switch, Neon may hold changes made between the last backup
(`stale_since`, **T** below) and the moment it refused connections. A plain
switch back would overwrite them, which is why it needs `force=true`. After
the reset, before switching back:

**1. Save a copy of Neon.** Run in `<backup-dir>`. The runner's container already has
`SOURCE_URL` and the right `pg_dump`. The file name doesn't match the runner's
rotation, so it's kept:

```bash
docker compose run --rm -T --no-deps --entrypoint sh backup-runner -c \
  'pg_dump -Fc -n public --no-owner --no-acl --exclude-table-data=public.pokemon_resolved --exclude-table-data=public.catalog_cache -d "$SOURCE_URL" -f /backups/neon-before-reconcile.dump'
```

**2. Load it beside the live data**, as a schema named `neon` in `backup-db`.
The API ignores it, and the runner and the switch copy only `public`:

```bash
docker compose exec -T backup-db sh -c 'createdb -U backup neon_snapshot && psql -qU backup neon_snapshot -c "DROP SCHEMA public CASCADE" && pg_restore -U backup --no-owner --no-acl -d neon_snapshot' < dumps/neon-before-reconcile.dump
docker compose exec -T backup-db sh -c 'psql -qU backup neon_snapshot -c "ALTER SCHEMA public RENAME TO neon" && pg_dump -U backup -n neon neon_snapshot | psql -qU backup -v ON_ERROR_STOP=1 poketeamdex > /dev/null'
```

**3. List what changed after T**, by account. Save this as `changed-since.sql`:

```sql
SELECT u.email, c.what, count(*) AS rows
FROM (
  SELECT id AS user_id, 'new account' AS what FROM neon.users WHERE created_at > :'T'
  UNION ALL SELECT user_id, 'tags' FROM neon.tags WHERE updated_at > :'T'
  UNION ALL SELECT user_id, 'folders' FROM neon.team_folders WHERE updated_at > :'T'
  UNION ALL SELECT user_id, 'teams' FROM neon.teams WHERE updated_at > :'T'
  UNION ALL SELECT user_id, 'pokemon' FROM neon.pokemon_instances WHERE updated_at > :'T'
  UNION ALL SELECT t.user_id, 'team slots' FROM neon.team_slots s JOIN neon.teams t ON t.id = s.team_id
            WHERE s.updated_at > :'T'
) c
JOIN neon.users u ON u.id = c.user_id
GROUP BY u.email, c.what
ORDER BY u.email, c.what;
```

Then run it with T set to `stale_since`. If that's `unknown`, use the time in
the name of the newest `poketeamdex-*.dump` made before `switched_at`:

```bash
docker compose exec -T backup-db psql -U backup poketeamdex -v T='<stale_since>' < changed-since.sql
```

Every synced change, deletes included, updates `updated_at`, so an empty
result means Neon holds nothing the local copy lacks.

**4. Clean up**, then decide:

```bash
docker compose exec -T backup-db sh -c 'psql -qU backup poketeamdex -c "DROP SCHEMA neon CASCADE" && dropdb -U backup neon_snapshot'
```

- **Empty result**: switch back with `POST /admin/database/switch?to=neon&force=true`.
  Nothing is lost.
- **Rows listed**: those accounts' changes after T will be lost when you switch
  back. Tell them, so they can re-enter the changes after the switch. Their
  devices may still hold rows the server no longer has, which they can't
  repair yet: a merge tool and a full device resync are tracked in
  [#569](https://github.com/KwasiAsante/PokeTeamDex/issues/569). Then switch
  back with `force=true`. `neon-before-reconcile.dump` keeps Neon's version.

!!! example "The owner's setup"
    `<backup-dir>` is `~/docker/services/poketeamdex/backup`, and the API's
    state folder is `~/docker/services/poketeamdex/state`.
