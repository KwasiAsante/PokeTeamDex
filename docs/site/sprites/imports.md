# Imports

Imports download images from upstream into `SPRITES_DATA_DIR`. They aren't
scheduled: run them when you want upstream changes. Commands use the container
name (`poketeamdex_sprites` in the default compose file).

```bash
docker exec poketeamdex_sprites python -m app.importers import --all    # every source, then rebuild the index
docker exec poketeamdex_sprites python -m app.importers import showdown  # one source
docker exec poketeamdex_sprites python -m app.importers status           # revision and file count per source
docker exec poketeamdex_sprites python -m app.importers prune            # clean up by hand (imports already do)
```

| Option | What it does |
|---|---|
| `--force` | Rebuild a source even if up to date; for Showdown, also accept a folder that lost more than 10% of its files |
| `--no-prune` | Keep old revisions this time |
| `--no-index` | Don't rebuild the index afterwards |
| `prune --dry-run` | Show what cleanup would delete |
| `convert-webp` | Make WebP copies of animated PNGs in already-imported revisions, then reindex |

You can also start imports from the [admin UI](admin-ui.md) (**Imports**) or
the admin API (`POST /v1/admin/import/all`).

## Sources

| Source | From | What |
|---|---|---|
| `pokeapi` | PokeAPI/sprites | Pokémon sprites, artwork, HOME renders, item icons (~5.4 GB) |
| `pokesprite` | msikma/pokesprite (pinned) | Box icons, item icons, ribbons, marks, type icons |
| `bamq` | bamq/pokemon-sprites (pinned) | Gen 9 box icons |
| `koenig` | koenigderluegner/pokemon-sprites | Menu icons |
| `pokeapi-data` | PokeAPI/pokeapi | Name, type, dex and item tables the index matches files to (no images) |
| `showdown` | play.pokemonshowdown.com/sprites | Battle sprites and animations (~540 MB) |
| `custom` | `<SPRITES_DATA_DIR>/custom/` | Your own art (below) |

## First import and updates

The first `--all` downloads about 6 GB. Showdown is fetched one file at a
time, 5 requests a second, so its first import takes about an hour; an
interrupted import resumes where it stopped. Afterwards a source with no
upstream change is skipped in seconds, and a changed one downloads only what
changed.

If Showdown changes its listing page, or a folder suddenly loses more than 10%
of its files, the Showdown import fails and the current revision keeps
serving. Check upstream, then pass `--force`.

## Disk and cleanup

Expect roughly 3× the imported size on disk for the git sources (published
files, the git clone, a mostly hard-linked previous revision) and about 1× for
Showdown. After an import that changes a source, older revisions are deleted
automatically. Deleting `<SPRITES_DATA_DIR>/git/<source>` is safe (the next
update re-clones it); deleting `<SPRITES_DATA_DIR>/mirror/showdown` makes the
next Showdown import download everything again.

## Changing sources without a rebuild

`<SPRITES_DATA_DIR>/sources.toml` overrides sources:

```toml
[pokeapi]
ref = "<commit-sha>"                         # pin instead of tracking master
exclude_extra = ["sprites/pokemon/other/dream-world/"]

[koenig]
enabled = false                              # skipped by `import --all`

[showdown]
folders_extra = ["itemicons", "types"]       # mirror more folders
request_interval = 0.5                       # seconds between requests
```

Git sources take `ref`, `repo`, `enabled`, `include`/`exclude`,
`include_extra`/`exclude_extra`, `exclude_names`; Showdown takes `base_url`,
`enabled`, `folders`, `folders_extra`, `request_interval`, `user_agent`.
Unknown keys are an error.

## Your own art

The `custom` source is art no other source has, from
`<SPRITES_DATA_DIR>/custom/`, named for what it fills:

| File | Fills |
|---|---|
| `unown/artwork.png` | `official_artwork` (`artwork-shiny`, `-female`, `-female-shiny` for the others) |
| `unown/home.png` | `home` and its variants |
| `pikachu/battle_front-gen5.gif` | The gen 5 battle sprite (no `-genN` = the Pokédex's) |
| `meowstic/icon-female-shiny.webp` | `icon_female_shiny` |
| `unown/artwork--fanart.png` | `--<label>` sets a style, to keep versions apart |
| `items/leftovers/sprite.png`, `misc/ribbon/champion-ribbon/sprite.png` | Item and misc art |

PNG, GIF or WebP, lower case; `credits.yaml` records the artist, link and
note. Custom art is never a default: only a pin or rule uses it. Upload it from
the admin UI (**Upload your own…** on any field) or drop files in and run
`python -m app.importers import custom`. Back up `custom/`: nothing else has
these files.

## Discord notifications

Set `SPRITES_DISCORD_WEBHOOK_URL` (Discord channel → Edit Channel →
Integrations → Webhooks) and `docker compose up -d sprites`. Every import then
posts when it starts, for each failing source, and when it finishes. A failed
notification never fails the import.
