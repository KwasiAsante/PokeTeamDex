# Neon

[Neon](https://neon.com) is hosted PostgreSQL with a free plan. Any PostgreSQL
works; these are the rules that trip people up with Neon.

!!! example "The owner's setup"
    Postgres 18, AWS `us-east-1`, free plan (migrated from Supabase in #311).

## Connection string

In the Neon dashboard: **Connect** → turn **Connection pooling off** (the
**direct** endpoint, no `-pooler` in the host). Use it for the API, migrations
and `pg_dump`/`pg_restore`. Neon gives:

```
postgresql://<user>:<password>@<endpoint>.neon.tech/neondb?sslmode=require&channel_binding=require
```

The **API** needs two edits:

```
postgresql+asyncpg://<user>:<password>@<endpoint>.neon.tech/neondb?ssl=require
```

| Edit | Why |
|---|---|
| `postgresql://` → `postgresql+asyncpg://` | Otherwise SQLAlchemy loads psycopg2 (not installed): `No module named 'psycopg2'` |
| `?sslmode=…&channel_binding=…` → `?ssl=require` | asyncpg only accepts `ssl`: `connect() got an unexpected keyword argument 'sslmode'` |

Convert one automatically:

```bash
echo "$NEON" | sed -E 's#^postgresql://#postgresql+asyncpg://#; s#\?.*#?ssl=require#'
```

!!! warning "Postgres CLI tools need the opposite"
    `psql`, `pg_dump` and `pg_restore` need plain `postgresql://…?sslmode=require`
    and reject `?ssl=require` (`invalid URI query parameter: "ssl"`). The
    [backup runner](../operations/backups.md)'s `SOURCE_URL` is a CLI string too.

## Idle suspend

Neon suspends compute after 5 minutes idle. The API's engine uses
`pool_pre_ping`, so the first request after a suspend doesn't fail on a dead
connection; it just takes a little longer while compute resumes.

## Usage alerts

Going over a [free plan limit](#free-plan-limits) stops the database until the
next billing period. The API can watch the project's usage and post to Discord
before that happens:

1. In the Neon console, create an API key scoped to the project
   (**Organization settings → API keys → Project-scoped**), and copy the
   project ID (**Project settings**).
2. In the API's `.env`, set `NEON_API_KEY`, `NEON_PROJECT_ID` and
   `DISCORD_WEBHOOK_URL` ([Configuration](../self-host/configuration.md#api)).
3. Mount a volume at `/state` on the API container (the prod compose file
   mounts `./state`), so the alerts already sent survive a restart.
4. Recreate the API: `docker compose up -d`.

Every 15 minutes the API reads the project's usage from Neon's API. That's
Neon's control plane: it doesn't wake the database or count as data transfer.
It posts once per billing period when data transfer or compute reaches 50%,
and again at 90%; when usage falls back at the start of a new period it posts
that the quota has reset. Three failed checks in a row post a warning.

Check it any time:

```bash
curl -H "X-Admin-Secret: $NOTIFY_UPDATE_SECRET" "https://<api-host>/admin/database?refresh=true"
```

`usage.raw` shows Neon's usage fields exactly as sent. Neon documents them
only by example and calls them approximate, which is why alerts start well
below 100%.

## Automatic switching

With `LOCAL_DATABASE_URL` set, the API acts on what the monitor reads. At 90%
it copies Neon to the local backup database and switches to it, and after the
reset it copies the data back. If Neon refuses connections over its quota, it
moves to the local copy as it is. See [Database failover](../operations/database-failover.md).

## Check the database from a laptop

Alembic loads the API's settings, which require `SECRET_KEY` even though
migrations don't use it:

```bash
cd backend
SECRET_KEY=dummy DATABASE_URL='<asyncpg direct string>' alembic current   # the database's revision
alembic heads                                                              # the repo's latest revision
```

## Free plan limits

1 GB storage per project, 100 CU-hours a month, 5 GB of data transfer out a
month, scale-to-zero after 5 minutes (can't be disabled), 6 hours of
point-in-time restore history (hence the
[daily backups](../operations/backups.md)).

Going over a monthly limit suspends the project until the next billing month:
every connection fails with `Your account or project has exceeded the quota`,
so the API can't start. Neon's console shows each limit's use under the
project's usage page, and the API can [alert](#usage-alerts) before a limit is reached. Data transfer is the one to watch: the API keeps recent
Pokémon cache rows in memory and reads only the JSON keys an endpoint needs,
and the backup copies the cache tables as schema only, to stay under it. If
the project is suspended, the [backups page](../operations/backups.md#restore)
covers pointing the API at the local copy. Source:
[Neon plans](https://neon.com/docs/introduction/plans).
