# Preferences and pins

Everything the [admin UI](admin-ui.md) does is also available to scripts
through the admin API, and from the command line inside the container.

## Admin API

Set `SPRITES_ADMIN_SECRET` (`openssl rand -hex 32`) in the `.env` and
`docker compose up -d sprites`; without it every admin route answers 403.

```bash
S=https://<sprites-host>; H="X-Admin-Secret: $SPRITES_ADMIN_SECRET"
curl -H "$H" $S/v1/admin/preferences/export > preferences.yaml                   # back up / review
curl -H "$H" -X PUT --data-binary @preferences.yaml $S/v1/admin/preferences/export   # replace all
curl -H "$H" -X PUT -H "Content-Type: application/json" \
     -d '{"source": "pokeapi", "path": "sprites/pokemon/other/home/716-active.png"}' \
     $S/v1/admin/pokemon/xerneas/pins/home                                        # pin one file
curl -H "$H" -X POST "$S/v1/admin/import/all"                                     # import in the background
curl -H "$H" $S/v1/admin/import                                                   # its status and log
curl -H "$H" $S/v1/admin/unmatched
```

Every route, with request bodies: [Sprite service API reference](../reference/sprites.md).
A change flushes the API's `/resolved` cache using `NOTIFY_UPDATE_SECRET` from
the same `.env` (or `SPRITES_BACKEND_ADMIN_SECRET`).

## Command line

```bash
docker compose exec sprites python -m app.lookup resolve xerneas --gen 6 --explain     # chosen files and why
docker compose exec sprites python -m app.lookup resolve --item leftovers --explain
docker compose exec sprites python -m app.lookup resolve --misc ribbon/champion-ribbon --explain
docker compose exec sprites python -m app.lookup prefs export > preferences.yaml         # database → YAML
docker compose exec sprites python -m app.lookup prefs load [FILE]                       # YAML → database
```

`prefs load` with no file loads the image's seed `preferences.yaml`,
**replacing** your stored preferences. To pick up new seed pins after an
update, apply them through the admin UI or API instead.

## The seed

`sprites/preferences.yaml` in the repo seeds a database that has never had
preferences, and is the reviewable copy of the defaults. Once anything is
saved, it is never re-seeded automatically.
