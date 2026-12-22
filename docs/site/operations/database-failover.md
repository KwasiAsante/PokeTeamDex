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
| The quota resets while on a stale copy | Only a red alert: merge Neon's changes first. See [Reconcile after an emergency switch](#reconcile-after-an-emergency-switch). |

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
  backup until Neon's changes are [merged back](#reconcile-after-an-emergency-switch).
  Devices keep what they synced to Neon meanwhile, and they get the merged
  rows at their next sync after the merge.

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
| `stale_since` | Set after an emergency switch: when the local data dates from (the start of the last backup), or `unknown` without `BACKUP_DIR` |
| `id_gap_opened` | The stale copy's ids were moved ahead, so Neon's changes can be merged |
| `sync_back_pending` | The quota has reset; the API is switching back at each check |
| `usage`, `alerts_sent`, `monitor` | The monitor's last reading, this period's alerts, and its health |

`POST /admin/database/switch`:

| Call | Use |
|---|---|
| `?to=local` | Planned switch with a copy, while Neon still works |
| `?to=neon` | Back to Neon with a copy of the local data |
| `?to=local&copy=false&force=true` | Emergency, for an outage other than the quota: the local copy as it is (marked stale) |
| `?to=neon&force=true` | Back to Neon from a stale copy without merging: **drops** Neon's changes made after T. To keep them, [merge first](#reconcile-after-an-emergency-switch). |

If the API can't start at all (its migrations fail because Neon refuses
connections for some reason other than the quota), write the state file by
hand and restart it:

```bash
echo '{"active": "local"}' > <your-dir>/state/database.json
docker restart <api-container>
```

## Reconcile after an emergency switch

After an emergency switch, Neon may hold changes made between the last backup
(`stale_since`, **T**) and the moment it refused connections. The API keeps
them recoverable:

- **The emergency switch opens an id gap.** It moves the local database's id
  sequences 1,000,000 ahead (`id_gap_opened` in `GET /admin/database`), so rows
  created on the stale copy can't take an id Neon used after T.
- **A merge brings Neon's changes back** under their own ids, so the ids the
  app's devices hold stay valid. The merged rows are marked as just changed,
  so every device pulls them at its next sync.

Once Neon's quota has reset and it accepts connections again:

**1. Save a copy of Neon** (optional, recommended). Run in `<backup-dir>`. The
runner's container already has `SOURCE_URL` and the right `pg_dump`, and the
file name keeps it out of the runner's rotation:

```bash
docker compose run --rm -T --no-deps --entrypoint sh backup-runner -c \
  'pg_dump -Fc -n public --no-owner --no-acl --exclude-table-data=public.pokemon_resolved --exclude-table-data=public.catalog_cache -d "$SOURCE_URL" -f /backups/neon-before-reconcile.dump'
```

**2. Preview the merge.** This changes nothing:

```bash
curl -X POST -H "$H" "$A/admin/database/reconcile"
```

It counts, per table, the rows changed on Neon after T and what the merge
would do with each. `notes` lists rows it would skip or adjust, by id:

| Count | Meaning |
|---|---|
| `inserted` | The local data doesn't have the row (new on Neon). |
| `updated` | Both sides have it and Neon's version is newer. |
| `kept_local` | Both sides edited it after T; the later, local edit wins. |
| `unchanged` | Already the same on both sides. |
| `skipped` | Not merged. A new account whose email was also registered on the local copy is skipped, with its rows. A row whose team is missing is skipped too. |

A new tag whose name the user also created on the local copy is replaced by
the local tag. A missing folder or Pokémon reference becomes empty. If
`stale_since` is `unknown`, pass `since=<time of the last backup>` (the
`.last_copy_started` time in `<backup-dir>/dumps`).

**3. Merge, then switch back.** Writes pause for the merge, as for a switch.
The local data is then no longer stale, so a normal switch copies everything
back to Neon:

```bash
curl -X POST -H "$H" "$A/admin/database/reconcile?apply=true"
curl -X POST -H "$H" "$A/admin/database/switch?to=neon"
```

One case the merge can't repair: an edit a device pushed **during** the stale
period to a row that only Neon had (created after T). The server skipped it,
because the row didn't exist yet. The device keeps showing its edit until the
row changes again. Making the same edit again on that device fixes it.

To drop Neon's changes instead of merging them, switch back with
`POST /admin/database/switch?to=neon&force=true`. That copy replaces Neon's
data.

!!! example "The owner's setup"
    `<backup-dir>` is `~/docker/services/poketeamdex/backup`, and the API's
    state folder is `~/docker/services/poketeamdex/state`.
