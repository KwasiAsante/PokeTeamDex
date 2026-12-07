# PokeTeamDex Docs Site — Design (#403)

## Intent

Today the information on how to use, run and deploy PokeTeamDex exists, but it is
scattered: server commands live in `backend/SETUP.md`, sprite admin in
`sprites/README.md`, app and deploy steps inside a 1,235-line root `README.md`, and
the endpoint lists already disagree (47 backend routes in code; the root README's
API section lists 38 and misses `/misc`, `GET /auth/me`, `DELETE /instances/{id}`,
`DELETE /admin/cache/misc` and the per-slot routes). You can only find things if you
already know where they are.

The goal is **one shareable link** where the owner, contributors, and friends or
family the project is shared with can find what they need without knowing the repo
layout.

**Readers:** mostly the owner and contributors; it must also be followable by a
friend or family member. Two paths, both first-class:

1. **Use the owner's instance** — the app, the hosted API and the sprite service.
2. **Run your own** — server, sprite service, database, deploy.

## Goals

- A static docs site at **https://kwasiasante.github.io/PokeTeamDex/** with sidebar
  navigation, search, and light/dark mode.
- Task-oriented pages built from the existing docs, checked against the code as
  they are moved. Stale content is fixed, not copied.
- New content that doesn't exist today: "use the hosted instance" and a single
  start-to-finish "run your own" path.
- An **API reference** for the backend and the sprite service, **generated from each
  service's OpenAPI schema at build time**, so it always matches the code.
- One home for how-to material. Existing READMEs stop duplicating it.

## Non-goals

- A custom domain (can be pointed at Pages later without other changes).
- Versioned docs (per release).
- Publishing PRDs, investigation docs or `docs/superpowers/` specs.
- Enabling the backend's live `/docs` in production (possible follow-up; the sprite
  service already serves one).
- Translations.
- Moving the README's internals/architecture content into the site (follow-up
  issue).
- Inviting third-party script traffic to the hosted API.

## Anti-goals (failure even if it technically works)

- **Two copies of the same instructions** that drift apart again.
- **Secrets on a public site**: no env values, tokens, webhook URLs, IPs, or
  anything from `.env`/`.env.prod`. Variable *names* and what they do are fine, and
  so is the owner's folder layout / network names as a worked example (already
  public in the repo; owner's decision).
- **The build depending on the prod server being up** (the reference must come
  from the code, not from fetching a live `/openapi.json`).
- A hand-maintained endpoint list anywhere on the site.

## Constraints

- Repo is public; GitHub Pages is already enabled with `build_type: workflow` and
  nothing deployed (URL currently 404).
- Backend `Settings` requires `DATABASE_URL` and `SECRET_KEY` to import; its
  `docs_url`/`openapi_url` are `None` unless `debug`. `app.openapi()` still builds
  the schema, so export with dummy env values.
- Sprite service exposes `create_app(settings)`; rich OpenAPI metadata already
  exists (`sprites/app/openapi.py`, #405). Backend routes all have `summary=` and
  tags. Importing `sprites/app/main.py` builds `Settings()` and creates `/data`, so
  the export sets `DATA_DIR` to a temp dir.
- Both services are Python packages named `app`: export each schema in its own
  process (and its own virtualenv / requirements install).
- The app takes its API base URL at runtime (Settings → API Base URL), and both
  GHCR images (`poketeamdex-backend`, `poketeamdex-sprites`) pull without login,
  so "Run your own" needs no custom app build and can use
  `docker-compose.prod.yml` as is.
- Project conventions (CLAUDE.md): branch + one PR; README-per-directory rule; CI
  documented in `.github/workflows/README.md` and CLAUDE.md; TODO.md ↔ issue sync
  (TODO already has the #403 entry).

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Markdown in the repo, built by a static-site generator, deployed to GitHub Pages by a workflow; API reference generated from OpenAPI in CI | One new tool + one workflow; the only option that keeps the API reference accurate automatically and gives a real shareable site; reviewed in PRs |
| B | GitHub Wiki | No tooling, but separate repo with no PR review/CI; API reference hand-written or just links to live `/docs` → the drift problem returns |
| C | Turn on backend `/docs` in prod + an index page in `docs/` linking the READMEs | Cheapest, but doesn't fix the scattering; reference only works while the server is up |

The owner picked **A** with the GitHub Pages URL.

### Tool choice (builder's note, decided here)

**Zensical**, not Material for MkDocs. Material for MkDocs is in maintenance mode
and reaches end of life **2027-05-05**; Zensical is its successor from the same team,
reads `mkdocs.yml`-style config, and is actively released (0.1.5 on 2026-12-02).
To stay inside what Zensical supports today: **no third-party MkDocs plugins**.
Pin the Zensical version. If Zensical blocks something essential, the same config
builds with Material for MkDocs as a fallback.

## Design

### Layout in the repo

- Site sources: `docs/site/` (keeps PRDs, investigations and specs out of the
  build).
- Config at repo root (`mkdocs.yml`, or `zensical.toml` if that's what Zensical
  recommends), `docs_dir: docs/site`, `site_url` set to the Pages URL.
- Build tooling pinned in `docs/site/requirements.txt` (or equivalent).
- `docs/site/README.md`: how to preview locally (`zensical serve`) and how pages
  map to the nav, per the README-per-directory rule.

### Information architecture

```
Home                 What PokeTeamDex is, the two paths, links: web app, releases, API
Using the app        Install (web / Android / Windows / Linux), accounts & sync,
                     teams/folders/slots, formats & validation, settings
Use the hosted instance
                     For app users: the URLs (poketeamdex.web.app,
                     poketeamdex.duckdns.org, sprites.poketeamdex.duckdns.org),
                     creating an account in the app, what syncs. States plainly
                     that the hosted API is for the app; to call the API from
                     your own scripts, run your own (link)
Run your own         One guided path: prerequisites → env file → docker compose
                     (API + sprites) → database (Neon or local Postgres) →
                     point the app at your server → verify
Server operations    General guide with placeholders (<your-dir>, <your-network>),
                     the owner's setup shown as the worked example. Every
                     command from SETUP.md with what it does: deploy/update,
                     logs, migrations (automatic via start.sh), backups &
                     restore (postgres:18 image), PS data updates, cache flushes,
                     notify-update. One-off rollout steps (#420, #522) dropped.
Sprite service       Admin UI, preferences/rules, pins, imports, CLI
Database             Neon (direct endpoint, asyncpg vs CLI URL rules), local
                     Postgres, Alembic, the app's local Drift DB & migrations
Developing           Local setup, project structure, tests per layer, scripts,
                     CI workflows, releases & tagging, conventions (links CLAUDE.md)
API reference        Backend API · Sprite service API (generated)
```

Page granularity within each section is the builder's call; prefer short task
pages ("Restore a backup") over long chapters.

### API reference

- In CI, a small script exports each schema without a running server or DB:
  backend via `from app.main import app; app.openapi()` with dummy
  `DATABASE_URL`/`SECRET_KEY`; sprite service via `create_app(...)` with minimal
  settings. Output `openapi/backend.json` and `openapi/sprites.json` into the
  built site. **Not committed.**
- Each service gets a reference page rendering its schema with **Redoc** (standalone
  bundle, exact pinned version from an allowed CDN, or vendored). No MkDocs plugin.
  The page also links the raw JSON. **It does not point at the hosted servers as a
  "try it" target** (no `servers` entry for the hosted URLs, no link to the hosted
  sprite `/docs`): the hosted instance is for app users (owner's decision). It
  explains that a self-hosted copy serves its own `/docs`.
- The script lives in `scripts/` (with a test in `scripts/tests/` per the existing
  `scripts-check.yml` pattern) so it can also be run locally.
- Backend endpoint prose currently in `backend/README.md` (e.g. the `/misc`
  description) is richer than route summaries. Move that prose into the routes'
  docstrings/`description=` so it shows up in the generated reference, then trim
  the README section to a link. Docstring/metadata changes only, no behaviour
  change.

### Deployment

New workflow `.github/workflows/deploy-docs.yml`:

- **On pull requests** touching docs or schema sources: build the site in strict
  mode (broken links/nav fail) and run the export script. No deploy.
- **On push to `main`** (same paths) and `workflow_dispatch`: build and deploy with
  `actions/upload-pages-artifact` + `actions/deploy-pages` (permissions
  `pages: write`, `id-token: write`; `github-pages` environment).
- Paths: `docs/site/**`, the site config, `backend/app/**`, `sprites/app/**`,
  `shared/**`, the export script, the workflow itself.

### What happens to existing docs

- **Folder READMEs** (`lib/`, `backend/`, `sprites/`, `scripts/`, …) stay as code
  maps (file tables, purpose). Any how-to content in them moves to the site and is
  replaced by a link.
- **`backend/SETUP.md`**: content moves to "Run your own", "Server operations" and
  "Database"; the file shrinks to a short summary + links.
- **Root `README.md`**: gains a prominent link to the docs site at the top. Its
  **how-to** sections (local setup, environment variables, deploying
  backend/frontend incl. Linux packaging, Alembic/PS data updates, testing) move
  to the site and become short pointers; the hand-written **API Endpoints**
  section is replaced by a link to the generated reference. Its **internals**
  sections (architecture, navigation/state, Drift schema, feature modules,
  services, format engine, DB models, auth, sync system, data-flow diagrams) **stay
  in the README for now**, linked from the site's Developing section (owner's
  decision). A follow-up issue (with a matching TODO.md entry) covers moving them
  into an Architecture section later.
- `docs/architecture/data-flow.md` may be linked from or included in "Developing"
  (builder's call).

### Discoverability

- Docs link at the top of the root README and in the repo's GitHub "About"
  homepage field (manual step for the owner, noted in the PR).
- A **"Documentation" entry in the app's Settings screen** opening the site
  (`url_launcher` is already a dependency; `settings_screen.dart`). Small Flutter
  change in the same PR, with a widget test.

### Project bookkeeping

- **CLAUDE.md is exempt from "one home".** It is instructions for agents working in
  the repo, not reader docs, and agents rely on its inline context (Neon URL
  rules, migration checklist, release steps). It stays as is apart from the
  additions below. *(Designer's call.)*
- **`.github/workflows/README.md` stays** as the code map for that folder; the
  site's CI page gives a short overview per workflow and links to it.
  *(Designer's call.)*
- CLAUDE.md: add `deploy-docs.yml` to the CI list; add a "Docs site" rule — when
  behaviour, commands, env vars or deploy steps change, update the matching
  `docs/site/` page in the same PR; API reference is generated, so route
  docstrings are its source.
- `.github/workflows/README.md`: document the new workflow.
- On merge: mark the TODO.md #403 entry done and close #403.

## Left to the builder

- Exact page split and titles within each section; nav ordering inside sections.
- Theme palette/logo (reuse app assets where convenient).
- Config file format (`mkdocs.yml` vs `zensical.toml`) and exact pinned versions.
- Redoc via CDN vs vendored.
- How the export script is invoked (single script with a `--service` flag or two).
