FROM python:3.12-slim

WORKDIR /app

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
