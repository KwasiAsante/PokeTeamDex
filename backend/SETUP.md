# Backend Setup Guide

Setup, deployment and operations now live in the docs site (#403):
**<https://kwasiasante.github.io/PokeTeamDex/>**. Source pages are in
[`docs/site/`](../docs/site/); edit them there.

| Environment | API host | Database |
|---|---|---|
| Local dev | Docker Compose (API `localhost:8009`, sprite service `localhost:8010`) | `postgres:16` container (`docker-compose.yml`) |
| Production | Self-hosted server, Docker Compose (`https://poketeamdex.duckdns.org`) | [Neon](https://neon.com) (Postgres 18, AWS `us-east-1`, free plan) |

| Topic | Page |
|---|---|
| Set up a server from scratch | [Run your own](https://kwasiasante.github.io/PokeTeamDex/self-host/) |
| Every env variable (API and sprite service) | [Configuration](https://kwasiasante.github.io/PokeTeamDex/self-host/configuration/) |
| Deploying, updating, branch builds | [Deploy and update](https://kwasiasante.github.io/PokeTeamDex/operations/deploy/) |
| Logs and Loki | [Logs](https://kwasiasante.github.io/PokeTeamDex/operations/logs/) |
| Cache flushes | [Caches](https://kwasiasante.github.io/PokeTeamDex/operations/caches/) |
| Showdown and TM/HM data updates | [Game data updates](https://kwasiasante.github.io/PokeTeamDex/operations/game-data/) |
| Release notifications | [App releases](https://kwasiasante.github.io/PokeTeamDex/operations/app-releases/) |
| Daily backups and restoring | [Backups](https://kwasiasante.github.io/PokeTeamDex/operations/backups/) |
| Sprite service layouts, networking, reverse proxy | [Running the sprite service](https://kwasiasante.github.io/PokeTeamDex/operations/sprite-service/) |
| Sprite imports, index, admin UI and API | [Sprite service](https://kwasiasante.github.io/PokeTeamDex/sprites/) |
| Neon connection strings (asyncpg vs CLI) | [Neon](https://kwasiasante.github.io/PokeTeamDex/database/neon/) |
| Dump / restore | [Dump and restore](https://kwasiasante.github.io/PokeTeamDex/database/dump-restore/) |
| Alembic migrations | [Server migrations](https://kwasiasante.github.io/PokeTeamDex/database/migrations/) |

Why Neon: [`docs/investigation/311-supabase-vs-alternatives-vs-local.md`](../docs/investigation/311-supabase-vs-alternatives-vs-local.md).
