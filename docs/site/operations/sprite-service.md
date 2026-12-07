# Running the sprite service

The sprite service serves Pokémon images itself and tells the API which file
fills each image field. Its admin UI, imports and preferences are under
[Sprite service](../sprites/index.md); this page is about where it runs.

## Layouts

| Layout | How | Updating |
|---|---|---|
| **Same compose file as the API** (default) | `docker-compose.prod.yml` as is: `api` and `sprites` in one file | One `pull` + `up -d` updates both |
| **Separate compose file** | The `sprites` service in its own folder and `.env` | `pull` + `up -d` in each folder; sprites can be updated or stopped alone |
| **Separate file, included** | As above, plus `include: [<path>/docker-compose.yml]` at the top of the main compose file (Compose v2.20+) | One `pull` + `up -d` from the main folder updates both |

**Where `SPRITES_*` settings go.** Compose fills them into the compose file,
so they must be in the shell or the `.env` **in the same folder as the compose
file that defines the sprite service**. `env_file:` doesn't work for them, and
relative paths resolve from that folder. If Compose can't find
`SPRITES_DATA_DIR` it silently uses `./sprites-data`, which shows up as a new
empty folder. Check: `docker compose config | grep -A1 'source:'`.

**Included file:** run `docker compose` from the main folder only. Running it
inside the sprites folder while the include is in place starts a second
project that fights over the `poketeamdex_sprites` container name.

## Networking

The API calls the sprite service, so they must share a Docker network.

- **Same compose file:** nothing to do; the API reaches it at
  `http://sprites:8010`.
- **Separate or included file:** create a shared network once
  (`docker network create poketeamdex`) and attach both services to it by
  name. In the API's service list `default` too: a service that lists networks
  no longer joins the default one. Don't make the shared network the sprites
  file's `default:`; in an included file that replaces every service's default
  network.

```yaml
# sprites compose file
services:
  sprites:
    # …image, ports, environment and volume as in docker-compose.prod.yml…
    networks: [poketeamdex]
networks:
  poketeamdex:
    external: true

# API compose file, api service:
    networks: [default, poketeamdex]
# …and at the top level:
networks:
  poketeamdex:
    external: true
```

Then set `SPRITE_SERVICE_URL=http://<sprites-service-name>:8010` in the API's
`.env`, and `SPRITES_BACKEND_URL` for the other direction. Check from the API
container:

```bash
docker exec poketeamdex_api python -c "import urllib.request; print(urllib.request.urlopen('http://sprites:8010/health').status)"   # 200
```

## How the API uses it

With `SPRITE_SERVICE_URL` set, `/pokemon/{id}/resolved`, `/varieties`, `/forms`
and `/items` take their image URLs from the sprite service on every response.
The API's caches keep the upstream URLs it builds itself, so:

- preference changes, pins and imports show on the next request, no cache
  flush;
- if the sprite service is stopped, unreachable or has no index yet,
  responses carry upstream (GitHub / Showdown / PokéAPI) URLs. The API logs one
  warning, skips the service for 30 s, then tries again, waiting at most
  `SPRITE_SERVICE_TIMEOUT` seconds each time.

Set `SPRITE_SERVICE_URL=` (empty) to turn it off. Check it's working:

```bash
docker compose logs api | grep -i "sprite service"    # nothing, or "unavailable" / "is back"
curl -s "https://<api-host>/pokemon/25/resolved" | grep -o '"home":"[^"]*"'
# → "home":"https://<sprites-host>/files/pokeapi/…/other/home/25.png"
```

## Reverse proxy

Forward `<sprites-host>` to port 8010 with TLS; the service sends its own CORS
and cache headers, so nothing else is needed. With Caddy:

```caddyfile
<sprites-host> {
    reverse_proxy <docker-host>:8010
}
```

Check: `https://<sprites-host>/health` returns `{"status":"ok",…}`.
