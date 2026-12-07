# Server migrations

The server schema is managed by [Alembic](https://alembic.sqlalchemy.org)
(`backend/alembic/versions/`).

## They run themselves

The API container's `start.sh` runs `alembic upgrade head` before starting the
server, on every start. Deploying a new image is all a migration needs.

## Commands

From `backend/`, against a running local stack or with `DATABASE_URL` set:

| Command | What it does |
|---|---|
| `alembic upgrade head` | Apply every pending migration |
| `alembic downgrade -1` | Roll back one migration |
| `alembic current` | The database's current revision |
| `alembic heads` | The newest revision in the repo |
| `alembic history` | Every revision, newest first |

Alembic loads the API's settings, so outside Docker it needs `SECRET_KEY` set
(any value).

## Writing one

After changing `backend/app/models/`:

```bash
cd backend
docker compose exec api alembic revision --autogenerate -m "describe your change"
```

Review the generated file in `alembic/versions/` before committing:
autogenerate misses some changes (renames, server defaults, data migrations).
A change to a synced field also touches the sync schemas, `sync.py` and the
Flutter sync service; see
[Conventions](../developing/conventions.md).
