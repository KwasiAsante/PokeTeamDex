# Logs

## From Docker

```bash
cd <your-dir>
docker compose logs -f --tail=50 api        # the API
docker compose logs -f --tail=50 sprites    # the sprite service
docker compose logs api | grep -i "sprite service"   # API ↔ sprite service: nothing, "unavailable" or "is back"
```

The sprite service also writes log files to `<SPRITES_DATA_DIR>/logs/`; the API
writes a rotating file under `LOG_DIR` inside its container.

## Loki (optional)

Both services push structured logs to Loki when they can reach it:

- API: `LOKI_URL` (default `http://loki:3100`).
- Sprite service: `SPRITES_LOKI_URL` (defaults to the API's `LOKI_URL`; set it
  empty to turn Loki off).

The containers must be on the same Docker network as Loki. Find the API's
networks:

```bash
docker inspect poketeamdex_api --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'
```

To attach a container to Loki's network, add a `docker-compose.override.yml`
next to its compose file (Compose loads it automatically):

```yaml
services:
  sprites:              # or api, or backup-runner
    networks: [default, loki]
networks:
  loki:
    external: true
    name: <loki-network>
```

Labels: `app="poketeamdex_api"`, `app="poketeamdex_sprites"` and
`app="poketeamdex_backup"`, each with `level`. Errors from the backup runner,
for example: `{app="poketeamdex_backup", level="ERROR"}`. The Flutter app's
device logs reach Loki through the API (`POST /logs/device`).
