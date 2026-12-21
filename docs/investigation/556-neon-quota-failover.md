# Investigation: Handling Neon's Free-Plan Quota

**Issue:** [#556](https://github.com/KwasiAsante/PokeTeamDex/issues/556)
**Branch:** `investigation/neon-quota-failover`
**Status:** Investigation complete. Ready for sub-issues.

---

## 0. Background

On 2026-12-20 the prod Neon project went over a free-plan monthly limit. It was most likely
the 5 GB of public network transfer: storage was 44 MB, and API traffic had been close to zero
for over a week. From 19:55 UTC Neon refused every connection with
`InsufficientResourcesError: Your account or project has exceeded the quota`. The API failed its
`alembic upgrade` on start and crash-looped.

Recovery was manual, following `docs/site/operations/backups.md` (Option 2):

1. Edit `DATABASE_URL` to point at the local `backup-db`.
2. Recreate the API.
3. `docker network connect poketeamdex-backup_default poketeamdex_api`.
4. Stop the backup runner so it couldn't overwrite the now-live copy.

That copy was the last successful backup, **2 days old**, because the 2026-12-20 backup had
also been refused.

PR #555 cut the transfer at its source:

- **API (#553):** an in-memory copy of recently used `pokemon_resolved` rows, and key-only JSON reads.
- **Backup (#554):** cache tables dumped as schema only, so a dump fell from 17 MB to 120 KB.

This investigation is about what happens the next time a limit is reached anyway.

---

## 1. Research Findings

### 1.1 What Neon reports, and to whom

- **Usage on the Free plan.** The consumption-history API is for paid plans only. On Free, the
  **project details** endpoint, `GET /api/v2/projects/{project_id}`, carries the current
  billing period's running totals:
  - `data_transfer_bytes`;
  - `compute_time_seconds` (CU-seconds);
  - `active_time_seconds`;
  - storage (`synthetic_storage_size`);
  - `consumption_period_start` / `consumption_period_end`.

  Neon describes these as **approximate, for monitoring, not billing**. The exact field names
  on the Free plan must be checked against a live response before relying on them (Task 1).
- **Calling the API is free.** It's Neon's control plane, so it doesn't wake the compute and
  isn't database traffic. The limit is 700 requests/min per account (bursts of 40/s per route).
  A key can be **scoped to one project**, which is the right key to give the API.
- **What counts as transfer.** Only data **out of** Neon over the public internet counts toward
  the 5 GB; data going in doesn't. Copying the local database **into** Neon (sync back) is
  therefore free in transfer terms. It still uses a little compute.
- **Free-plan limits:**
  - 100 CU-hours of compute (360,000 CU-seconds; about 400 h at the 0.25 CU minimum);
  - 5 GB of public network transfer a month;
  - 0.5–1 GB storage (sources differ; the current docs say 1 GB).
- **Hitting a limit.** Reaching the compute or transfer limit suspends the compute **until the
  next billing period**, and new connections get the quota error. Totals reset at the start of
  the period, so **a change in `consumption_period_start` means the quota has reset**. No test
  connection is needed.

### 1.2 Why failover was rejected before, and why it's safe now

The #311 addendum (Option C) rejected automatic failover because "async SQLAlchemy has no
built-in failover; split-brain write risk on a multi-device sync app". Both points are real,
but both can be handled:

- **Split-brain** happens only if both databases take writes. The API is the **only** writer,
  it uses one database at a time, and writes are **paused while data is copied**. So the
  database being switched away from is frozen before the copy is taken. Nothing is written to
  it afterwards, and the copy has everything.
- **No built-in failover.** It isn't needed, because the switch is planned rather than
  reactive. One case is reactive: Neon refuses before the planned switch (§3.4). It's handled
  separately, with its own safety rule.

### 1.3 How the codebase supports a switch

| Concern | Finding |
|---|---|
| Sessions | Every session comes from `AsyncSessionLocal` in `backend/app/database.py`. `main.py`, `catalog_service.py` and `misc_service.py` import the **same object**, and `get_db` uses it. `AsyncSessionLocal.configure(bind=new_engine)` followed by `await old_engine.dispose()` swaps the database for every caller, with no restart. |
| Migrations | `start.sh` runs `alembic upgrade head`. `alembic/env.py` reads `settings.database_url`. Today a restart always targets `DATABASE_URL`, so the database in use must come from saved state. Otherwise a restart while on local goes back to a suspended Neon, crashes, and loops. |
| Writes | User data is written only by POST/PUT/PATCH/DELETE routes: `sync/push`, teams, folders, instances, `auth/register`. No GET route writes user data. `POST /logs/device` goes to Loki, not the database, and `POST /auth/login` only reads. |
| Clients during a pause | `lib/services/sync/sync_service.dart` keeps failed pushes queued and retries them. A `503` shows "Some changes failed to sync and will retry automatically." and loses nothing. |
| Sync timestamps | `updated_at` is set from the API's clock (`datetime.now(timezone.utc)` in `routers/sync.py`). Clients pull with `since=`. Switching databases doesn't change the clock, and `pg_dump` keeps the timestamps, so pulls carry on correctly across a switch. |
| IDs, auth | `pg_dump` copies sequences, so new IDs continue. JWTs are signed with `SECRET_KEY` and don't depend on the database. |
| Copy tooling | `backend/backup/backup.sh` already has the right dump: `-Fc -n public --no-owner --no-acl`, with `--exclude-table-data` for `pokemon_resolved` and `catalog_cache`. It also has the exact per-table row-count check, skipping the cache tables. The API image (`python:3.12-slim`) has **no** `pg_dump`. It needs `postgresql-client-18` from the PGDG apt repository, because the client must be the same major version as Neon (Postgres 18) or newer. `backend/tests/test_dockerfile.py` checks the Dockerfile. |
| Caches after a switch | The target database starts with empty cache tables. `pokemon_resolved` refills as it's used. The catalog is still in the API's memory, so lists keep working, but its table is empty until `catalog_service.preload_and_persist()` runs, so it runs after every switch. |
| Notifications | `sprites/app/notify.py` is a tested Discord webhook notifier (embeds, rate-limit handling, never fails the caller, never logs the URL). The API gets the same, with its own `DISCORD_WEBHOOK_URL`. |
| Networking | The API reaches `backup-db` only because it was connected by hand. `docker compose up -d` drops that connection when it recreates the container. |

---

## 2. Answered Investigation Questions

**Which usage figures does Neon give on Free, and do the calls cost anything?**
The project-details endpoint gives the current period's transfer, compute, storage and
period dates (§1.1). The calls are control-plane only, so they don't wake the compute or count
as transfer. Use a project-scoped key.

**Where should the logic run: the API, the backup runner, or a db-manager sidecar?**
**In the API.** The write pause has to live in the API, and so does the engine swap. A sidecar
would have to pause writes, wait for in-flight requests and switch the engine through admin
calls to the API. That splits one sequence across two processes and needs an internal endpoint
to secure. The cost of doing it in the API is adding `postgresql-client-18` to its image, a
few tens of MB.

**What makes the switch lossless?**
Switching at about 90%, while Neon still accepts connections, with writes paused (§3.3). The
pause is a middleware:

- non-GET requests get `503 Retry-After: 30`;
- `/logs/device`, `/auth/login` and `/admin/*` are exempt;
- a counter of in-flight writes lets the switch wait until they finish.

If they don't finish within 30 s, the switch is abandoned and writes resume on the current
database.

**Swap while running, or restart?**
Swap while running (§1.3). The choice of database is saved in a small state file on a mounted
volume. Startup reads it, for both Alembic and the app, so a restart stays on the current
database.

**How does the backup runner avoid overwriting a live local database?**
It reads the same state file (mounted read-only). While `local` is active, it dumps the local
database to `./dumps` as files only. It doesn't restore and doesn't connect to Neon. You still
get daily dump files, and the live database is never touched.

**Networking?**
The API joins `poketeamdex-backup_default` permanently in compose. The backup stack fixes its
project name, so that network name never changes. No more `docker network connect`.

**Sync back: merge or replace?**
Replace. Neon takes no writes while local is active, so local is the complete truth.

1. Pause writes.
2. Dump local.
3. Drop and restore Neon's `public` schema.
4. Check row counts.
5. Switch, then resume writes.

Data going into Neon isn't counted as transfer (§1.1). If anything fails, the API stays on
local and alerts. The one exception is the stale case (§3.4), where a replace would lose data.

**Alerts: Discord, Uptime Kuma or healthchecks?**
Discord (your decision), the same way the sprite service does it.

**Security of the switch endpoint?**
Automation runs inside the API, so no internal endpoint exists for another container to call.
The manual override is an ordinary admin route behind `X-Admin-Secret` (`NOTIFY_UPDATE_SECRET`),
like `/admin/cache/*`. Switching to a stale copy needs an extra explicit `force=true`.

**Alternatives weighed:**

| Option | Verdict |
|---|---|
| Alerts only + manual scripts | Least code, but it depends on someone reacting in time. Rejected in favour of automation (your decision). The alert part is Task 1 anyway. |
| Local Postgres as primary, Neon as off-site backup | No quota at all, but it brings back the self-hosting burden #311 avoided, and makes the server a single point of failure. Not chosen. |
| Paid Neon plan | No code, but an ongoing cost for a low-traffic app whose transfer #555 already cut. Still the simplest fallback if this proves fragile. |

---

## 3. Design

### 3.1 Configuration (API `.env`)

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | Neon (asyncpg form), as today | required |
| `LOCAL_DATABASE_URL` | The local `backup-db` (asyncpg form). Unset = failover off | unset |
| `NEON_API_KEY`, `NEON_PROJECT_ID` | Usage checks, with a key scoped to this project. Unset = monitor off | unset |
| `DISCORD_WEBHOOK_URL` | Alerts. Unset = alerts are logged only | unset |
| `DB_STATE_PATH` | State file on a mounted volume | `/state/database.json` |
| `NEON_ALERT_PCT` / `NEON_SWITCH_PCT` | Alert and switch thresholds | `50` / `90` |
| `NEON_TRANSFER_LIMIT_BYTES` / `NEON_COMPUTE_LIMIT_CU_SECONDS` | Plan limits | 5 GB / 360,000 |
| `NEON_CHECK_INTERVAL_S` | Monitor interval | `900` |

The `pg_dump`/`psql` URLs are derived from the asyncpg URLs: drop `+asyncpg` and change
`ssl=require` to `sslmode=require`. This conversion is documented in `docs/site/database/neon.md`.

### 3.2 State file

```json
{
  "active": "neon",                      // or "local"
  "period_start": "2026-12-01T00:00:00Z",
  "alerts_sent": ["transfer:50"],        // once per threshold per period
  "stale_since": null,                   // set by the emergency path (§3.4)
  "switched_at": "…", "last_error": null
}
```

Written atomically: a temporary file, then a rename. If the file is missing, the API starts on
Neon, as today.

### 3.3 Monitor and planned switches

Every `NEON_CHECK_INTERVAL_S`, a background task does the following:

1. Fetch the project's usage. On a fetch error, log it and alert after several failures in a row.
2. For each limit, alert once at ≥50% and once at ≥90%.
3. **≥90% while on Neon** → switch to local:
   1. Pause writes and wait for in-flight writes to finish.
   2. `pg_dump` Neon (cache tables schema only).
   3. Drop `public` on local and `pg_restore`.
   4. Check per-table row counts, skipping the cache tables.
   5. Swap the engine and save `active=local`.
   6. Resume writes, start a catalog reload, and alert.

   On any failure: stay on Neon, resume, alert, and try again at the next check.
4. **New `period_start` while on local, and no `stale_since`** → sync back:
   1. Do the same steps in reverse.
   2. Save `active=neon` and clear `alerts_sent`.
   3. Alert.

   If Neon isn't reachable yet, try again at the next check.

### 3.4 Emergency path (missed 90%)

The switch threshold can be missed: the figures are approximate, there can be a spike between
checks, or the monitor may be unconfigured. A quota error from Neon then triggers the
emergency path, either at startup (the migration step) or from a request.

- Switch to the **existing** local copy without copying.
- Save `active=local` and `stale_since=<time of the last successful backup>`.
- Send a loud alert: "running on data from <time>; changes made after that are in Neon".

At the reset, **no automatic sync back**. A replace would overwrite Neon's changes made after
`stale_since`. Instead, alert that the two must be reconciled by hand. Once that's done,
`POST /admin/database/switch?to=neon&force=true` copies local → Neon and clears the flag. The
manual steps go on the new failover docs page (Task 6).

Startup needs a small change for this. Today `start.sh` runs `alembic upgrade head` under
`set -e`, so a refused connection kills the container before the app can react. Startup will
choose the database first, with a quota-error check, and then migrate that database.

### 3.5 Admin endpoints

Both require `X-Admin-Secret`.

| Endpoint | Does |
|---|---|
| `GET /admin/database` | Shows the active database, the current usage figures and percentages, and the state file's contents |
| `POST /admin/database/switch?to=local\|neon` | The planned switch (§3.3) in either direction. `copy=false` swaps without copying (today's manual recovery). Switching to a stale copy, or clearing `stale_since`, needs `force=true` |

### 3.6 Compose and the backup runner

- **API.** In `backend/docker-compose.prod.yml` and the docs for the server's own compose file:
  - join the external network `poketeamdex-backup_default`;
  - mount `./state:/state`.
- **Backup runner.** It mounts the same host `state/` folder read-only. When `active=local`,
  it dumps from `backup-db` to `./dumps` without restoring and skips Neon. Otherwise it
  behaves as today.

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| Neon's figures are approximate or delayed | 10% margin (about 500 MB of transfer). The emergency path covers a miss |
| Free-plan field names differ from the docs | Task 1 starts by checking a live response |
| Restoring into Neon: can the project's role drop and recreate `public`? | Check in Task 3. If not, drop the tables instead of the schema |
| A schema migration ships while on local | `start.sh` migrates the active database. The sync-back dump carries the newer schema and `alembic_version` into Neon |
| A switch during a long write | The drain waits up to 30 s, otherwise the switch is abandoned. The client retries any `503` |
| Cache tables empty after a switch | They refill as they're used. A catalog reload runs after each switch |
| The state file is lost | The API starts on `DATABASE_URL` (Neon). If Neon is suspended, the emergency path runs |

---

## 5. Implementation Plan

Each task can ship on its own, in this order.

1. **Usage monitor and Discord alerts.**
   - Neon API client (check the live field names first).
   - 50%/90% alerts, once per period.
   - Reset detection.
   - `GET /admin/database` (usage part).
   - Notifier modelled on `sprites/app/notify.py`.
   - Docs: `database/neon.md` (env vars, alerts).
2. **Switch mechanics.**
   - State file and startup selection: `start.sh`, `alembic/env.py` and settings use the active URL.
   - Runtime engine swap.
   - Write-pause middleware with in-flight drain.
   - `POST /admin/database/switch?copy=false`.
   - Compose network and state volume.

   This alone turns today's manual procedure into one call.
3. **Copy-then-switch.**
   - `postgresql-client-18` in the API image, updating `test_dockerfile.py`.
   - Dump, restore and row-count helpers that share flags with `backup.sh`.
   - Both directions; the switch endpoint copies by default.
4. **Automation.**
   - Switch at 90%.
   - Sync back on reset.
   - Emergency path with `stale_since`, including at startup.
   - Catalog reload after a switch.
5. **Backup runner follows the active database.** Dump local to files while it's active (the
   `backup.sh` change, plus the compose mount).
6. **Docs.**
   - New `docs/site/operations/database-failover.md`, added to `nav`: how it works, alerts,
     manual override, and reconciling after a stale switch.
   - `operations/backups.md`: Option 2 becomes the endpoint.
   - The self-hosting env-var tables.

Tasks 1–5 each update their docs pages in the same PR, per CLAUDE.md. Task 6 covers the new
page and the walkthrough that spans the tasks.

---

## Sources

- [Neon — Configure consumption limits](https://neon.com/docs/guides/consumption-limits)
- [Neon — Usage and cost calculations](https://neon.com/docs/introduction/usage-calculations)
- [Neon — Query consumption metrics (legacy)](https://neon.com/docs/guides/consumption-metrics-legacy)
- [Neon — Network transfer](https://neon.com/docs/introduction/network-transfer)
- [Neon — Plans](https://neon.com/docs/introduction/plans)
- [Neon — Free plan](https://neon.com/docs/introduction/free-plan)
- [Neon — Free plan limits and quotas (FAQ)](https://neon.com/faqs/free-plan-limits-and-quotas)
- [Neon API — Key concepts (rate limits)](https://neon.com/docs/reference/api/key-concepts)
- [Neon API — Rate limiting](https://api-docs.neon.tech/reference/api-rate-limiting)
- [Neon — API keys (project-scoped)](https://neon.com/docs/manage/api-keys)
- [Neon API — Projects](https://neon.com/docs/reference/api/projects)
- Prior decision: [`311-supabase-vs-alternatives-vs-local.md`](311-supabase-vs-alternatives-vs-local.md) (addendum, Option C)
