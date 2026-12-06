FROM python:3.12-slim

WORKDIR /app

# git: the importers (#354) keep sparse, shallow clones of the sprite repos.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Build context is the project root (same as backend/Dockerfile), so the
# image can carry shared/ name data.
COPY sprites/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY sprites/ /app/
# The Pokémon whose PokéAPI forms aren't real (noCosmeticFormsPokemon, #390),
# shared with the app and backend.
COPY shared/pokemon_registry.json /app/shared/pokemon_registry.json
# Showdown's items: the item names PokéAPI doesn't have (#416), as the
# backend catalog names them.
COPY shared/ps_data/items.json /app/shared/ps_data/items.json
# Each game's TM/HM/TR, its move and type (#521): each game's machine is an
# item key with the disc of its type (#523).
COPY shared/machines.json /app/shared/machines.json

# Images and (later) the index live here; bind-mount SPRITES_DATA_DIR over it.
ENV DATA_DIR=/data
VOLUME /data

EXPOSE 8010

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/health', timeout=4)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010"]
