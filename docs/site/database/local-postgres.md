# Local PostgreSQL

## Development

`backend/docker-compose.yml` runs a `postgres:16` container next to the API
and the sprite service, so local development needs no external database:

```bash
cd backend
docker compose up -d          # Postgres :5432, API :8009, sprite service :8010
docker compose down           # stop
docker compose down -v        # stop and wipe the database
```

The API container connects to it as `postgresql+asyncpg://dev:dev@db:5432/poketeamdex`.

## Your own server

Any PostgreSQL the API container can reach works: set `DATABASE_URL` to its
asyncpg form (`postgresql+asyncpg://<user>:<password>@<host>:5432/<db>`; add
`?ssl=require` when it's over the internet). Migrations create the tables on
the first start. Match the major version the project tests against (18) when
you can.
