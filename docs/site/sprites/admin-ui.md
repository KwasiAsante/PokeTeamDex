# Admin UI

`https://<sprites-host>/admin` is a web UI for choosing which images the app
shows. Changes show in the app on its next request.

## Turn it on

In the `.env` next to the compose file:

| Variable | Value |
|---|---|
| `SPRITES_ADMIN_EMAILS` | Your PokeTeamDex account's email (comma-separate several). Empty = UI off |
| `SPRITES_SESSION_SECRET` | `openssl rand -hex 32`, so a restart doesn't sign you out |
| `SPRITES_BACKEND_URL` | Only if the API isn't at `http://api:8000` (sign-in goes through the API) |

Then `docker compose up -d sprites` and sign in with that account's email and
password. The service checks them with the API and keeps neither; the session
lasts 7 days, and removing an email signs that account out on its next
request.

## Pages

| Page | What you do there |
|---|---|
| **Pokémon** (`/admin/pokemon`) | Every Pokémon in dex order, with the app's Pokédex filters (generation, game, type) and search |
| **Pokémon page** | Pick the Pokédex (no gen) or a gen; for each of the 16 image fields see the chosen file, why, and every file that could fill it. Click a file to **pin** it (every gen, or the gen shown); **Unpin** removes it; **Upload your own…** adds custom art |
| **Items** / **Misc** | The same for item icons and misc art (ribbons, marks, type icons…), with a **No image** filter |
| **Pins** (`/admin/pins`) | Every pin in one place, with Unpin |
| **Preferences** | Five tabs: **Defaults** (pick the source and style each field uses for every Pokémon, per gen tab), **Pokémon overrides**, **Custom art**, **Advanced rules** (edit, reorder and reset full rule lists) and **YAML** (everything as one document). Every save previews first: a dialog lists each Pokémon, item or entry whose image would change, before → after |
| **Unmatched** (`/admin/unmatched`) | Files the index found no Pokémon/item/entry for. Assign them or ignore them; both survive re-imports. Expected extras (CAP, eggs…) have their own tab |
| **Imports** (`/admin/imports`) | Each source's current and previous revision and what changed; import or force-import one source or all and follow the log |

Every change also flushes the API's caches where needed; the reply says whether
the flush worked, and a failed flush never undoes the change.
