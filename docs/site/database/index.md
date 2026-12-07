# Database

PokeTeamDex has two databases:

| Database | Where | What's in it |
|---|---|---|
| **Server** (PostgreSQL) | Your server's `DATABASE_URL` | Accounts, synced teams/folders/slots/tags, and 7-day caches of Pokémon and catalog data |
| **App** (SQLite via Drift) | On each device | Everything the user builds, offline; synced to the server when signed in |

- [Neon](neon.md): the hosted Postgres the owner uses, and its connection-string rules
- [Local PostgreSQL](local-postgres.md): the development database, or running your own
- [Dump and restore](dump-restore.md): moving data between databases
- [Server migrations](migrations.md): Alembic
- [App database](app-database.md): Drift schema changes and migrations
- [Backups](../operations/backups.md): daily off-site copies
