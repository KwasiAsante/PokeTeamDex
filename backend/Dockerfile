FROM python:3.12-slim

WORKDIR /app

# Postgres 18 client tools (pg_dump, pg_restore, psql): a database switch
# copies the data first (#560). They must be Neon's major version (18) or
# newer; Debian's own are older, so they come from the PostgreSQL apt
# repository (PGDG), set up by Debian's postgresql-common.
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-common ca-certificates \
 && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
 && apt-get install -y --no-install-recommends postgresql-client-18 \
 && apt-get purge -y --auto-remove postgresql-common \
 && rm -rf /var/lib/apt/lists/*

# Install dependencies first for better layer caching.
# Build context is the project root (see docker-compose.yml).
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy shared data (PS learnsets, pokedex, moves, etc. + pokemon_registry.json).
COPY shared/ /app/shared/
# Point the app at it: the code defaults (../shared) miss /app/shared, which
# left a server without Showdown, TM or registry data unless .env set these.
ENV SHARED_DIR=/app/shared \
    PS_DATA_DIR=/app/shared/ps_data

# Copy the backend application.
COPY backend/ /app/

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
