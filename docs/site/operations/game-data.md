# Game data updates

The API and the app read game data committed to the repo under `shared/`:
Pokémon Showdown data in `shared/ps_data/` and TM/HM/TR data in
`shared/machines.json`. Both images copy it in, so new data reaches a server
by **releasing new images**, not by editing files on the server.

## Showdown data (formats, learnsets, moves, items, abilities)

When Showdown publishes format or data updates:

```bash
pip install -r scripts/requirements.txt
python scripts/sync_ps_data.py           # rewrites shared/ps_data/
git add shared/ps_data/ && git commit -m "chore: update PS data"
```

Merging to `main` publishes a new API image; [update the server](deploy.md),
then [flush the catalogs](caches.md#catalogs-moves-items-abilities) so moves,
items and abilities pick up the new data. The app's bundled copy (its offline
fallback) updates with the next app release.

## TM/HM/TR data

```bash
python scripts/sync_machines.py          # rewrites shared/machines.json
```

The API refreshes machine fields from the file on every start; the sprite
service needs an index rebuild for new machine discs:

```bash
docker exec poketeamdex_sprites python -m app.index build
```

Learnsets cached before a machine-data change keep the old TM numbers until
you [flush the Pokémon cache](caches.md#pokemon-data).

Script details: [Scripts](../developing/scripts.md).
