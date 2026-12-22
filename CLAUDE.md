# PokeTeamDex — Claude Instructions

## README Maintenance

When making significant code changes, keep READMEs accurate:

- **New file or service added** → update the README for that directory (or create one if it doesn't exist and other sibling directories have READMEs).
- **Existing behaviour changed** (new endpoint, schema migration, new widget, config option, etc.) → update the relevant README to reflect the change.
- **Directory has no README but should** → create one when you first touch that directory significantly. Use the existing READMEs as style reference (tables for file lists, brief purpose descriptions, no multi-paragraph prose).

Directories that always have READMEs in this project: `lib/`, `lib/features/`, `lib/services/`, `lib/database/`, `lib/shared/`, `backend/`, `sprites/`, `test/`, `scripts/`, `assets/`, `.github/workflows/`, `docs/site/`.

---

## Docs Site

The docs site (#403) is the one home for how-to material: using the app, self-hosting, server operations, the database, the sprite service, developing, and the API reference. Published at `https://kwasiasante.github.io/PokeTeamDex/`.

- **Sources:** `docs/site/` (Markdown), config `mkdocs.yml` at the repo root, built by Zensical (pinned in `docs/site/requirements.txt`), deployed by `deploy-docs.yml`. Every new page goes in `nav`.
- **Keep it current:** when behaviour, commands, env vars, ports or deploy steps change, update the matching `docs/site/` page **in the same PR**. Folder READMEs stay code maps (file tables, internals); don't copy how-to into them, link to the site.
- **API reference is generated** from each service's `app.openapi()` (`scripts/export_openapi.py`). Route docstrings and `summary=` are its source: document endpoint behaviour there, not in a README. `backend/tests/test_openapi_schema.py` and `sprites/tests/test_openapi_schema.py` fail on a route without `summary=`.
- **Public site:** never put env values, tokens, webhook URLs, IPs or anything from `.env`/`.env.prod` on a page; variable names are fine. `scripts/check_docs_site.py` (run in CI) flags absolute links (the site lives under `/PokeTeamDex/`) and secret-looking strings.
- **Preview:** `docs/site/README.md`. CI build: `zensical build -f mkdocs.yml --clean --strict` (broken links fail).

---

## TODO.md ↔ GitHub Issues Sync

`TODO.md` and GitHub issues are the single source of truth for planned and deferred work. Keep them in sync at all times.

### Adding work
- **Creating a GitHub issue** → add a matching `- [ ]` entry to the relevant section of `TODO.md` (or update an existing one to reference the issue).
- **Adding a `- [ ]` item to `TODO.md`** → open a corresponding GitHub issue with appropriate labels.

### Completing work
- **Closing a GitHub issue** → mark the matching `TODO.md` entry as `- [x]`.
- **Checking off a `TODO.md` item** → close the corresponding GitHub issue.

**Important:** Only close a GitHub issue after its PR has been **merged into main**. Do not close issues when a PR is merely opened — nothing has been tested or shipped yet.

### Labels to use (existing labels)
`enhancement`, `bug`, `ui/ux`, `sync`, `pokémon-details`, `investigation`, `mobile`, `web`, `windows`, `documentation`

---

## Investigation Issues

When a GitHub issue is labeled `investigation`, follow this workflow. **No implementation code is written until the investigation PR is merged.**

Plan mode is active by default during the investigation and research phases. Exit plan mode only when writing the investigation document.

### Steps

1. **Deep research phase**
   - Do a full end-to-end investigation of the codebase covering all relevant files, providers, services, and data flows.
   - Search outside the codebase: relevant repos, pub.dev packages, GitHub issues, and web searches to find answers or inform the implementation approach.
   - Ask the user clarifying questions whenever their vision or preferences for the implementation are unclear — do not guess.

2. **Formulate the implementation plan**
   - After research is complete, produce a concrete implementation plan.
   - For larger plans, split the work into discrete, independently-shippable tasks.

3. **Write the investigation document**
   - Create a markdown file at `docs/investigation/<issue-number>-<issue-slug>.md`.
   - The document must contain: research findings, answered investigation questions, and the full implementation plan (with individual tasks if applicable).

4. **Open an investigation PR**
   - Branch name: `investigation/<issue-slug>` (following the existing naming convention).
   - Commit only the investigation document — **absolutely no implementation code**.
   - PR description must include a summary of the research results and the implementation plan.

5. **After the PR is merged**
   - Do **not** close the investigation issue.
   - Create a native GitHub sub-issue for each task in the implementation plan, attached to the parent investigation issue.
   - Sub-issues inherit the parent issue's labels, minus `investigation`.
   - The investigation issue is only closed once **all sub-issues are closed**.

---

## Git Workflow

**Always use branches and PRs. Never commit directly to `main` unless explicitly told to.**

### For every task (feature, fix, refactor):
1. Pull latest main: `git pull origin main`
2. Create a branch: `git checkout -b <type>/<short-description>`
   - Examples: `feat/box-size-setting`, `fix/gen1-stat-preview`, `chore/update-deps`
3. Make changes, commit on the branch
4. Push: `git push origin <branch>`
5. Open a PR targeting `main`

### Exceptions (direct-to-main is OK):
- Single-line compile/build hotfixes that are blocking an in-flight CI run
- `CLAUDE.md` updates
- Chores like updating `TODO.md` — no separate branch/PR needed
- Version bumps — the version number update, changelog entry, and related docs updates can be committed directly to `main` without a separate PR

### PR discipline — investigate first, then open one PR

Before opening any PR for a bug or feature:
1. **Trace the full path end-to-end first.** For a sync field: Flutter local table → `_buildOp` → backend push schema → backend push handler → backend model/migration → backend pull schema → Flutter `_mergeX`. For a UI bug: read all affected widgets and their data sources. Do this before writing any code.
2. **Identify every layer that needs to change.** Write down the list before touching any file.
3. **Commit all related changes to one branch and one PR.** Do not open incremental PRs as each layer of the problem is revealed — that produces a chain of dependent, half-finished PRs.
4. **Only open a separate PR** for a genuinely unrelated issue discovered during investigation (a bug in a completely different subsystem). If it is the same root cause or required for the same feature to work, it belongs in the same PR.

### Commit messages
Follow conventional commits: `feat:`, `fix:`, `chore:`, `refactor:`, `docs:`

### Releases
- Tags are version-based: `v1.0.0`, `v1.0.1`, etc.
- Before tagging: `git pull origin main` first so the tag points to the latest commit
- Tag command: `git tag vX.Y.Z && git push origin vX.Y.Z`
- To retag: `git tag -d vX.Y.Z && git push origin :vX.Y.Z` then re-tag

---

## Project Structure

- **Frontend**: Flutter app (`lib/`)
- **Backend**: FastAPI + PostgreSQL (`backend/`)
- **Sprite service**: FastAPI (`sprites/`), self-hosted Pokémon images (#244). Separate container in the same compose project as the API; serves its own files and builds URLs from `PUBLIC_BASE_URL`, so it stays reverse-proxy-agnostic. See `sprites/README.md`.
- **Database**: Drift ORM, schema version tracked in `lib/database/app_database.dart`
- **CI/CD**: GitHub Actions (`.github/workflows/`)
  - `pr-check.yml` — runs `flutter analyze` and `flutter test` on every PR to `main`
  - `deploy-web.yml` — deploys web to Firebase Hosting on push to `main` or tag
  - `deploy-sprites.yml` — tests and builds the sprite service image on push touching `sprites/**`
  - `deploy-docs.yml` — builds the docs site (`docs/site/`, generated API reference) on PRs; deploys it to GitHub Pages (`https://kwasiasante.github.io/PokeTeamDex/`) on push to `main`
  - `backend-check.yml` — runs `backend/tests/` (pytest, with a Postgres service) on PRs and pushes to `main` touching `backend/**` or `shared/**`
  - `scripts-check.yml` — runs `scripts/tests/` (pytest) on PRs and pushes to `main` touching `scripts/**`
  - `release.yml` — builds APK, Windows MSI/EXE, Linux tar.gz/AppImage/Flatpak, Docker image, and notifies backend on tag
  - `deploy-backend.yml` / `deploy-backup.yml` — build and push the API and Neon backup runner images to GHCR (publish only; pull on the server)
  - `clean_stale_branches.yml` — daily stale-branch cleanup, currently `dry-run: true`
- **Web hosting**: Firebase Hosting → `https://poketeamdex.web.app`
- **Backend hosting**: Self-hosted server via Docker Compose, `https://poketeamdex.duckdns.org`
  - **Deploying**: `docker compose down && docker compose up -d` is all that's needed — `start.sh` runs `alembic upgrade head` automatically on every container start, so migrations never need to be run by hand.
  - **Local vs prod DB**: local `docker-compose.yml` spins up a `postgres:16` container alongside the API. `docker-compose.prod.yml` runs the API and sprite service containers; the API connects to an external PostgreSQL via `DATABASE_URL` in `.env.prod` (no Postgres container in prod).
  - **Prod DB is Neon** (Postgres 18, AWS `us-east-1`, free plan; migrated from Supabase in #311). Use the **direct** (non-`-pooler`) endpoint. The app URL must be `postgresql+asyncpg://…?ssl=require`. asyncpg rejects `sslmode`/`channel_binding`. Postgres CLI tools (`psql`, `pg_dump`) need the opposite: `postgresql://…?sslmode=require`. Use the `postgres:18` Docker image for dump/restore. Full details in `docs/site/database/neon.md` and `docs/site/database/dump-restore.md` (`backend/SETUP.md` now only links to the docs site).
  - **Database failover** (#556): the API runs on Neon (`DATABASE_URL`) or the backup stack's `backup-db` (`LOCAL_DATABASE_URL`), picked by the state file `DB_STATE_PATH` (`./state/database.json`, also mounted read-only by the backup runner, which only dumps `backup-db` while it's live). It switches by itself at 90% of Neon's quota (copy first), back after the reset, and to the stale local copy on Neon's quota error. Never edit `DATABASE_URL` to switch; use `POST /admin/database/switch`. A stale copy (`stale_since`, its ids moved 1,000,000 ahead) gets Neon's later changes back with `POST /admin/database/reconcile?apply=true` (same ids, so devices stay valid), then a normal `switch?to=neon`; `force=true` drops them. Runbook: `docs/site/operations/database-failover.md`.
  - **Server env file**: on the server it's `~/docker/services/poketeamdex/.env` (the repo names it `.env.prod`; contents are the same).

---

## Database Migrations (SQLite / Drift)

### Checklist for every schema change
1. Add/change the column in the table class (`lib/database/tables/`)
2. Bump `schemaVersion` in `lib/database/app_database.dart` (increment by 1)
3. Add a migration step in the `onUpgrade` handler — one `if (from < N)` block per version
4. Wrap **every** migration statement in `try/catch` (see pattern below)
5. Run `dart run build_runner build --delete-conflicting-outputs` to regenerate `app_database.g.dart`
6. Commit the generated `.g.dart` alongside the hand-written migration

### onUpgrade pattern

```dart
MigrationStrategy(
  onCreate: (m, details) async {
    await m.createAll();
  },
  onUpgrade: (m, from, to) async {
    // Step through each version in order.
    // Never skip a version or merge two steps into one block.
    if (from < 2) {
      try {
        await m.addColumn(teams, teams.formatLabel);
      } catch (_) {
        // Column may already exist on dev builds that were ahead of this migration.
      }
    }
    if (from < 3) {
      try {
        await m.addColumn(teamSlots, teamSlots.isAlpha);
      } catch (_) {}
    }
    // … add a new `if (from < N)` block for every future version
  },
)
```

### Rules
- **Always step through versions sequentially.** A user upgrading from v2 to v4 will hit `from < 3` and `from < 4` in order. Never merge two steps.
- **Wrap every statement in `try/catch`.** Dev builds often apply migrations manually before the version number is bumped, leaving the column already present. A bare `addColumn` will crash on those builds. Catch silently — the column already existing is the desired end state.
- **Only catch `Exception` / `_` — never swallow logic errors silently in non-migration code.**
- **`BoolColumn` cannot be passed to `m.addColumn()`.** Use `customStatement('ALTER TABLE … ADD COLUMN … INTEGER NOT NULL DEFAULT 0')` for boolean columns.
- **`schemaVersion` must be a single monotonically increasing integer.** Never reset or reuse a version number.
- **Test both paths:** fresh install (onCreate) and upgrade from the previous version (onUpgrade).

---

## Android Build Notes

- **AGP**: 9.3.1 | **Gradle**: 9.5.0 | **Kotlin**: AGP built-in (`android.builtInKotlin=true`, no KGP plugin) | **minSdk**: 24 | **Java**: 17 target, JDK 21 in CI (AGP 9.3 lint crashes on JDK 17) | **Flutter**: 3.50.1 (pinned in CI)
- **Built-in Kotlin**: every Android plugin must support it. A plugin that always applies KGP breaks the build; Flutter also warns (sometimes falsely, it matches text) about plugins that mention `kotlin-android` in their build file.
- Keystore at `android/release.jks` (gitignored)
- Signing config in `android/key.properties` (gitignored)
- If Gradle fails to find the APK: check `android/build.gradle` has the `rootProject.buildDir = "../build"` redirect

---

## Secrets & Environment

- GitHub Secrets: `KEYSTORE_BASE64`, `KEY_STORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`, `FIREBASE_SERVICE_ACCOUNT_JSON`, `NOTIFY_UPDATE_SECRET`
- GitHub Variables: `BACKEND_URL=https://poketeamdex.duckdns.org`
- Backend env: `backend/.env` (local), `backend/.env.prod` (server) — both gitignored
- Never commit `.env`, `.env.prod`, `*.jks`, `key.properties`, or `*firebase-adminsdk*.json`

---

## Research & Documentation

When stuck on a build error, unfamiliar API, or tool behaviour, search online before guessing.
Prefer in this order:

1. **Official docs** — Flutter/Dart (docs.flutter.dev, api.dart.dev), WiX (wixtoolset.org/docs), Firebase (firebase.google.com/docs), GitHub Actions (docs.github.com)
2. **Package pub.dev pages** — README, changelog, and example tabs for any Dart/Flutter package
3. **GitHub issues & source** — the package or tool's own repo; search closed issues for the exact error message
4. **Community** — Stack Overflow, Reddit r/FlutterDev, WiX mailing list / Discussions

Apply this whenever:
- A CI build fails with an error that isn't immediately obvious from the code
- A package API doesn't behave as expected
- A tool flag or syntax seems off (e.g. WiX 3 vs WiX 4 differences)
- The fix would benefit from knowing the canonical/recommended approach

---

## Frontend ↔ Backend Data Contract

**Any change to a synced field must be updated in ALL of the following places. Never update one without the others.**

### Adding or changing a field on a synced entity (Team, TeamFolder, TeamSlot, PokemonInstance):

| Layer | File | What to update |
|---|---|---|
| Backend DB model | `backend/app/models/team.py` | Add/change the column |
| Backend migration | `backend/alembic/versions/<next>.py` | `op.add_column` / `op.alter_column` |
| Backend push schema | `backend/app/schemas/team.py` | Add field to the Op schema (CreateOp / UpdateOp) |
| Backend push handler | `backend/app/routers/sync.py` | Read the field from `op.*` and write it to the model |
| Backend pull schema | `backend/app/schemas/team.py` | Add field to the Response schema |
| Flutter push (_buildOp) | `lib/services/sync/sync_service.dart` | Include the field in the op map |
| Flutter pull (_mergeX) | `lib/services/sync/sync_service.dart` | Read the field from the response map and write it to the local DB |
| Flutter local table | `lib/database/tables/*.dart` | Add/change the Drift column (then bump schema version + migration) |

### Rules
- The backend **Op schemas** define what the server accepts on push. If a field isn't there, the server silently ignores it.
- The backend **Response schemas** define what the server returns on pull. If a field isn't there, Flutter never receives it.
- The Flutter **_mergeX** functions define what Flutter actually writes locally from pull data. A field in the Response schema that isn't read here is silently discarded.
- Use `update_<field>: bool = False` flag pattern (like `update_folder`) when a field can be legitimately absent from an update op (to distinguish "not changing this field" from "setting it to null").
- After any backend schema or model change, run the Alembic migration before testing.
- After any Flutter table change, bump `schemaVersion`, add a migration, and run `dart run build_runner build --delete-conflicting-outputs`.

---

## Pokémon Detail Screen as the Source of Truth

`pokemon_detail_screen.dart` is the canonical implementation for all Pokémon data display. **Before writing any new display code** (list cards, grid cards, team slots, etc.), read the relevant section of the detail screen and replicate its logic exactly. Do not invent your own approach.

### Mandatory pre-implementation audit

When a new widget needs to display Pokémon form data, run this checklist before writing a single line:

1. **Read the detail screen's image handling** — every image URL comes from the backend's `SpriteUrlsFull` (the sprite service's choice, admin pins included). Cosmetic form artwork goes through `PokemonDataResolver.cosmeticFormArtworkUrl()`; base artwork is the base Pokémon's `official_artwork`. Never build or override a sprite URL on the client (#360): a wrong image is fixed with a pin in the sprite admin, not in the app.
2. **Check the label maps** — `baseFormNameOverrides`, `cosmeticFormLabels` (in `shared/pokemon_registry.json`). If the detail screen uses them, the new widget must too.
3. **Understand the two cosmetic form sources** — `cosmeticFormsProvider` (form-entry cosmetics: Shellos, Cherrim, Frillish, Vivillon, etc.) AND `kCosmeticVarietyNames` (variety-based cosmetics: Wormadam, Mimikyu, etc.). Both must be included; scoping out one produces visible missing chips.

### Female forms

A female form's artwork is the base Pokémon's backend `home_female` / `home_female_shiny`. `resolvedPokemonProvider` puts it on the female `PokemonFormEntry` (`officialArtworkUrl`), so widgets read it from the entry like any other form. Never build `home/female/{id}.png` yourself.

### Navigation from list cards

Only pass `?form=` in navigation for **battle-meaningful variety forms** (`battleForms` list). Cosmetic variety forms (in `kCosmeticVarietyNames`) and form-entry cosmetics (from `cosmeticFormsProvider`) must navigate to the base detail screen without a form param — the detail screen's `initialFormName` mechanism only handles battle-meaningful forms. Passing a cosmetic form name as `initialFormName` suppresses the cosmetic chip row and breaks the header image.

---

## Material imports

Import `package:material_ui/material_ui.dart`, never `package:flutter/material.dart` (deprecated since Flutter 3.47; migrated in #431). The two libraries define **distinct types** with the same names, so a `ThemeData`/`ColorScheme` from one can't be passed where the other is expected. Before adding or upgrading a UI package, check whether it is built on `material_ui`; one still on `package:flutter/material.dart` that reads `Theme.of` etc. in widgets we use would need `MaterialUiCompatibilityBridge` (not needed today: `fl_chart`'s lookups are in widgets the app doesn't use, and `window_manager` 0.7's widgets use only `package:flutter/widgets.dart`).

---

## Flutter List Widget Rules

### Stateful list items must have identity keys

Any `ConsumerStatefulWidget` rendered inside a `ListView.builder` or `GridView.builder` **must** receive `key: ValueKey(pokemon.id)` (or equivalent unique identifier) at the call site. Without a key, Flutter reuses widget state across position changes — a form selection on item 0 leaks into a different Pokémon when the list reorders or filters. This is not optional.

### Scrollable bottom sheets for variable-length content

When a `showModalBottomSheet` may display a variable number of items (form pickers, option lists), always use `isScrollControlled: true` and wrap the sheet content in a height-capped `SingleChildScrollView` or `DraggableScrollableSheet`. A fixed-height sheet with many items (e.g. Vivillon's 20 forms, Unown's 28 letters) will overflow.

---

## PokéAPI Data Patterns

### Totem form names are not always suffix-based

PokéAPI names some Totem forms with `-totem-` as an **infix**, not a suffix. For example, Raticate's Alolan Totem form is `raticate-totem-alola`, not `raticate-alola-totem`. Any filter that excludes Totem forms must use `.contains('-totem')`, not `.endsWith('-totem')`.

### `speciesName` vs `name` for form suffix stripping

When deriving a form label suffix from a variety name (e.g. extracting `"sandy"` from `"wormadam-sandy"`), always strip the **species name** prefix, not the pokemon name. For default varieties that include a form infix (e.g. `wormadam-plant`), `pokemon.name = "wormadam-plant"` but `pokemon.speciesName = "wormadam"`. Stripping the wrong prefix produces labels like "Wormadam Sandy" instead of "Sandy". Always use `basePokemon.speciesName ?? basePokemon.name` as the prefix.

### Base form labels for form-based cosmetic species

`computeBaseFormLabel` returns `'Normal'` when `battleForms` is empty and no override exists. Form-based cosmetic species (Shellos, Arceus, Deerling, Vivillon, etc.) whose default form is **not** Normal must have an explicit entry in `kBaseFormNameOverrides`. Before shipping any form chip implementation, check every species that reaches `cosmeticFormsProvider` and verify its base label is correct. Never rely on the `'Normal'` fallback without confirming it is actually accurate for that species.

### Variety names — always verify before coding

PokéAPI variety names are often **shorter than the colloquial form name** and must be verified before adding them to `_kBattleMeaningfulNames`, `kBaseFormNameOverrides`, or `kCosmeticVarietyNames`. Never guess based on the form's display name.

```bash
curl -s "https://pokeapi.co/api/v2/pokemon-species/{id}" | python3 -c \
  "import sys,json; [print(v['pokemon']['name'], '| default:', v['is_default']) for v in json.load(sys.stdin)['varieties']]"
```

Known traps:
- `necrozma-dusk` (not `necrozma-dusk-mane`), `necrozma-dawn` (not `necrozma-dawn-wings`)
- `ogerpon` (not `ogerpon-teal-mask`) — default variety has no mask suffix even though all forms are mask-based

The key used in `kBaseFormNameOverrides` must be the exact default variety name returned by this endpoint.

### Battle-meaningful vs cosmetic — classification rules

**Battle-meaningful** (`_kBattleMeaningfulNames` in `form_filter.dart`) — the form switcher badge; switches Stats, Abilities, Moves, and Locations tabs:
- Different base stats
- Different type(s)
- Different ability (not just ability slot order)

**Cosmetic** (`kCosmeticVarietyNames` / `cosmeticFormsProvider`) — header sprite chip only; tabs do not change:
- Identical stats, type, and ability
- Visual/sprite difference only, or a move requirement that doesn't change the Pokémon's data

When in doubt: look up both forms on Bulbapedia and compare the stat totals and type lines. If they match, it's cosmetic.

### Test coverage for form display widgets

When writing tests for form picker or form display widgets, **tests must cover both form types**:
1. **Variety forms** (e.g. Giratina-Origin) — have a `/pokemon` resource; `pokemonByNameProvider` works.
2. **Form-entry cosmetics** (e.g. Shellos-East-Sea) — have no `/pokemon` resource; `pokemonByNameProvider` will fail. These forms must receive a pre-resolved sprite override so no provider call is made.

A test suite that only covers variety forms provides false confidence. Always include at least one test that verifies `pokemonByNameProvider` is **not** called for a form-entry cosmetic tile.

---

## Windows Installer

- **UI customisations go inside `<Package>`** (#96): a `<Fragment>` holding only an anonymous `<UI>`/`<Publish>` has no referenced symbol, so the linker silently drops it (build still passes). Verify a dialog change landed by querying the built MSI's `ControlEvent` table.
- **Existing-install checks** (#551): MSI, EXE and Linux `install.sh` block a same/newer/other-architecture install and reuse the older install's folder. The MSI reads its own install record (`HKLM\Software\Asante\PokeTeamDex\MSI`: Version, Architecture, InstallDir, written by `InstallInfoComp`) from both registry views; the EXE reads its `_is1` uninstall key; `install.sh` reads `X-PokeTeamDex-*` keys in the launcher entry and the tarball's `release-info`. MSI and EXE deliberately don't detect each other. Behaviour table: `docs/site/using/install.md`.
- WiX Toolset v4.0.5 (pinned — do not upgrade to v5+ without testing)
- `wix harvest` does not exist in v4.0.5 — components are generated via PowerShell in CI
- `Condition` in `<Custom>` elements uses attribute syntax, not inner text
- `BoolColumn` cannot be passed to `m.addColumn()` — use `customStatement` for boolean columns
