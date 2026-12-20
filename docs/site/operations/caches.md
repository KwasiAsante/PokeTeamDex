# Caches

The API caches PokéAPI-derived data in PostgreSQL for 7 days. Flush a cache
when a change should show before then. All flushes need the admin secret:

```bash
A=https://<api-host>
H="X-Admin-Secret: $NOTIFY_UPDATE_SECRET"     # export it from your .env first
```

## Pokémon data

`/pokemon/{id}/resolved` and its sub-resources (`pokemon_resolved` table).

```bash
curl -X DELETE -H "$H" "$A/admin/cache/pokemon?all=true"        # everything
curl -X DELETE -H "$H" "$A/admin/cache/pokemon?ids=6&ids=10034"  # specific Pokémon or variety ids
```

The API also keeps the 32 most recently used rows in memory, so one detail
screen's requests read the row once. A flush drops them too; after editing
the table by hand (SQL), restart the API instead.

Flush after: changing `PUBLIC_BASE_URL`, changing the icon map or a pinned
icon SHA, fixing a registry override, or deploying a change to how
`/resolved` builds its data. Sprite service changes need **no** flush: the API
asks the sprite service on every response.

## Catalogs (moves, items, abilities)

`catalog_cache` table. A background reload starts right after the flush; list
endpoints answer `503` until it finishes.

```bash
curl -X DELETE -H "$H" "$A/admin/cache/catalog?kinds=move&kinds=item"   # move / item / ability
curl -X DELETE -H "$H" "$A/admin/cache/catalog?all=true"
```

Flush after updating Showdown data ([Game data updates](game-data.md)) or
fixing catalog logic. A change to what the catalog stores (`CATALOG_VERSION`)
rebuilds it on start without a flush.

## Misc art

`/misc` (ribbons, marks, type icons…) keeps a 5-minute memory copy:

```bash
curl -X DELETE -H "$H" "$A/admin/cache/misc"
```

The sprite service calls this itself after a misc change.

Every endpoint's parameters are in the [Backend API reference](../reference/backend.md).
