# Index and checks

After any import that changes something, the service rebuilds
`<SPRITES_DATA_DIR>/index.sqlite`: every image mapped to its PokéAPI Pokémon or
form name, item key or misc key. It needs the `pokeapi-data` source (included
in `import --all`); until that's imported, imports warn and skip the index, and
the lookup API answers 503.

```bash
docker exec poketeamdex_sprites python -m app.index build          # rebuild by hand
docker exec poketeamdex_sprites python -m app.index unmatched      # files with no key (should be 0); exits 1 if any
docker exec poketeamdex_sprites python -m app.index unmatched --known   # plus expected extras, by reason
docker exec poketeamdex_sprites python -m app.index coverage       # species missing an icon/front/HOME/artwork
docker exec poketeamdex_sprites python -m app.index show garchomp-mega-z   # every file for one key
```

`--domain item` (or `pokemon`, `misc`) narrows `unmatched`; `coverage --items
--misc` adds item and misc keys with no file.

If `unmatched` lists files after an upstream update (a new form, a renamed
file), assign them in the [admin UI](admin-ui.md) or add the spelling to the
alias tables in `sprites/app/index/matchers.py`.

The index also stores your preferences and hand-made matches, so back up
`SPRITES_DATA_DIR`; everything else in it can be rebuilt from the imported
files.

## Snapshot checks

```bash
docker compose exec sprites python -m app.lookup snapshot          # vs the backend's captured URLs; exit 0 = no differences
docker compose exec sprites python -m app.lookup snapshot --items  # what item icons change to; exits 1 if any item loses its icon
```

Add `-v` to list each difference. How the snapshots were captured and what
each outcome means: `sprites/README.md` (Snapshot check, Item change report).
