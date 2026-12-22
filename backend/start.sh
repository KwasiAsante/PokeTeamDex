#!/bin/sh
set -e

# Neon over its quota refuses every connection: move to the local copy first,
# so the migrations below don't fail and crash-loop the container (#561).
python -m app.services.failover || true

echo "Running migrations..."
alembic upgrade head

echo "Starting server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 "$@"
