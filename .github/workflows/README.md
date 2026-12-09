# .github/workflows/

GitHub Actions CI/CD. These workflows cover all automated build, deploy, and release tasks.

**Flutter version:** `deploy-web.yml`, `release.yml` and `pr-check.yml` pin Flutter **3.50.1** (`FLUTTER_VERSION` in `release.yml` and `pr-check.yml`) instead of following `stable`, so a new Flutter release can't break a tagged build (it did for v1.2.0, #426). Change the pin in all three files together, after a local release APK build on the new version passes. `pubspec.lock` is resolved with the pinned version, so local machines should use it too.

**Linux runner:** `build-linux` runs on `ubuntu-24.04`, not `ubuntu-latest`, on purpose: the tar.gz and AppImage link against the build machine's glibc, so building on an older Ubuntu lets them run on more distros. (The pin was added in #427 because `tray_manager` 0.5.x didn't compile on 26.04; since #429, `tray_manager` 0.9 no longer uses libayatana, so moving up is possible but would raise the minimum glibc.)

---

## pr-check.yml — Pull request check

**Trigger:** pull request targeting `main`; also manually dispatchable via `workflow_dispatch`

Runs `flutter pub get`, `flutter analyze` and `flutter test` on the pinned Flutter version (#455). It is the only workflow that compiles a PR's Dart code before it merges. `flutter analyze` fails on any issue, infos included. A new push to the PR cancels the previous run.

---

## backend-check.yml — Backend tests

**Trigger:** pull request targeting `main` or push to `main`, when any file under `backend/` (except `backend/backup/`), `shared/` or this workflow changes; also manually dispatchable via `workflow_dispatch`

Installs `backend/requirements.txt` on Python 3.12 (the Dockerfile's version) and runs `pytest` in `backend/` (#477). A `postgres:18` service container (prod's major version) backs `TEST_DATABASE_URL`, so `tests/test_sync_tags.py` runs instead of skipping. Needs no secrets: `tests/conftest.py` sets a dummy `DATABASE_URL` and `SECRET_KEY`, and the sprite service and PokéAPI are mocked. A new push cancels the previous run.

---

## scripts-check.yml — Scripts tests

**Trigger:** pull request targeting `main` or push to `main`, when any file under `scripts/` (or this workflow) changes; also manually dispatchable via `workflow_dispatch`

Installs `scripts/requirements.txt` and runs `pytest` in `scripts/` (`scripts/tests/`, e.g. the `sync_ps_data.py` transforms). See `scripts/README.md`.

---

## deploy-web.yml — Web deploy

**Trigger:** push to `main` or any `v*.*.*` tag

Builds the Flutter web target and deploys to Firebase Hosting at **https://poketeamdex.web.app**. Uses a `concurrency` group so a fast follow-up push cancels the in-progress run rather than queuing behind it.

> Builds with `--web-content-hash` (#449): `main.dart.<hash>.js` and every file in `assets/` get content-hashed names, which `firebase.json` caches as `immutable`; everything else (`index.html`, which inlines the bootstrap, `flutter.js`, `drift_worker.dart.js`, `sqlite3.wasm`, ...) is `no-cache`, so a reload always picks up the latest deploy. In `firebase.json`, when several `headers` rules set the same header the **later** rule wins, so the specific immutable rules must stay after the catch-all `no-cache` one. The SPA rewrite to `index.html` skips `/assets/**` (`"source": "!/assets/**"`, #457), so a missing asset is a 404 instead of `index.html` served under the asset URL with the `immutable` header. The app uses Flutter's default hash URLs (`/#/pokedex`), so app routes never need a path under `/assets/`.

> Runs `actions/setup-node@v4` pinned to Node 20 before the deploy step. `action-hosting-deploy@v0` shells out to `npx firebase-tools@latest deploy`, which resolves `node`/`npx` from the runner's system default (Node 24 since 2026-06-16), not from whatever Node version the Actions runtime itself used to execute the action's entrypoint — so `ACTIONS_ALLOW_USE_UNSECURE_NODE_VERSION` does *not* fix this; the PATH itself must be changed. Node 24 has a node-fetch/`http.Agent` regression ([nodejs/node#63989](https://github.com/nodejs/node/issues/63989)) that throws a false-positive "Premature close" on keep-alive socket reuse; firebase-tools retries on that error, but the retried "create release" call is non-idempotent, so it fails with `FAILED_PRECONDITION` ("... is the current active version") even though the original call already succeeded and the site was actually deployed. Remove the `setup-node` step once `action-hosting-deploy`/firebase-tools tolerate Node 24.

**Secrets required:** `FIREBASE_SERVICE_ACCOUNT_JSON`

---

## deploy-docs.yml — Docs site

**Trigger:** pull request targeting `main` or push to `main`, when `docs/site/`, `mkdocs.yml`, the backend or sprite service app code or requirements, `shared/`, `scripts/export_openapi.py`, `scripts/check_docs_site.py` or this workflow changes; also manually dispatchable via `workflow_dispatch`

Builds the docs site (#403) and deploys it to GitHub Pages at **https://kwasiasante.github.io/PokeTeamDex/**. Steps: export both services' OpenAPI schemas with `scripts/export_openapi.py` (each from its own virtualenv, no server or database), `zensical build --strict` (broken links fail), then `scripts/check_docs_site.py` (absolute links, possible secrets, the built API reference). PRs and manual runs on other branches stop there; pushes to (and manual runs on) `main` upload the site and deploy it with `actions/deploy-pages` (`pages: write`, `id-token: write`, `github-pages` environment). Deploys never cancel each other. Needs no secrets. See `docs/site/README.md`.

---

## deploy-backend.yml — Backend Docker image

**Trigger:** push to `main` when any file under `backend/` (except `backend/backup/`) or `shared/` changes; also manually dispatchable via `workflow_dispatch`

Builds the FastAPI Docker image and pushes it to GHCR as `ghcr.io/kwasiasante/poketeamdex-backend:latest`.

> This workflow publishes the image only — it does **not** deploy to the server. Pull and restart manually on the server:
> ```bash
> docker compose -f docker-compose.prod.yml down && docker compose -f docker-compose.prod.yml up -d
> ```

---

## deploy-backup.yml — Backup runner Docker image

**Trigger:** push to any branch when any file under `backend/backup/` (or this workflow) changes (`deploy-backend.yml` ignores that folder); tag pushes don't trigger it; also manually dispatchable via `workflow_dispatch`

Builds the Neon → local Postgres backup runner (#323) and pushes it to GHCR as `ghcr.io/kwasiasante/poketeamdex-backup:latest`. A push on any other branch tags the image with the branch name instead (e.g. `feat-neon-local-backup`) for testing before merge.

> Publishes only. On the server: `cd ~/docker/services/poketeamdex-backup && docker compose pull && docker compose up -d`. See [Backups](https://kwasiasante.github.io/PokeTeamDex/operations/backups/).

---

## deploy-sprites.yml — Sprite service Docker image

**Trigger:** push to any branch when any file under `sprites/`, one of the `shared/` files copied into the image (`pokemon_registry.json` #390, `ps_data/items.json` #416, `machines.json` #523) or this workflow changes; tag pushes don't trigger it; also manually dispatchable via `workflow_dispatch`

Runs the sprite service's pytest suite, then builds the self-hosted sprite service (#244) and pushes it to GHCR as `ghcr.io/kwasiasante/poketeamdex-sprites:latest`. A push on any other branch tags the image with the branch name instead (e.g. `feat-sprite-service-skeleton`) for testing before merge. The image isn't pushed if the tests fail.

> Publishes only. On the server: `docker compose pull sprites && docker compose up -d sprites`. See [Running the sprite service](https://kwasiasante.github.io/PokeTeamDex/operations/sprite-service/).

---

## release.yml — Release builds

**Trigger:** push of any `v*.*.*` tag

Creates a GitHub Release, then runs 4 build jobs in parallel, followed by a notify job:

| Job | Output | Notes |
|-----|--------|-------|
| `build-android` | `PokeTeamDex-vX.Y.Z.apk` | Signed with release keystore from Secrets |
| `build-windows` | `PokeTeamDex-vX.Y.Z-Setup.msi` + `PokeTeamDex-vX.Y.Z-Setup.exe` | WiX v4.0.5 (MSI) + Inno Setup (EXE) |
| `build-linux` | `PokeTeamDex-vX.Y.Z-linux-x64.tar.gz` + `PokeTeamDex-vX.Y.Z-x86_64.AppImage` + `PokeTeamDex-vX.Y.Z.flatpak` | `tray_manager` 0.9 compiles its native code (nativeapi) during `flutter build linux` against GTK 3/X11/Xi, so nothing extra is bundled; the Flatpak only packages the bundle and grants the tray's D-Bus names. The tar.gz carries `install.sh` and a `release-info` file (version, architecture) that it checks against an existing setup (#551). Manual build steps: [Building apps → Linux](https://kwasiasante.github.io/PokeTeamDex/developing/building/#linux-targz-appimage-flatpak) in the docs site |
| `build-backend-docker` | GHCR image tagged `vX.Y.Z` + `latest` | Same Dockerfile as `deploy-backend.yml` but version-tagged |
| `notify-backend` | — | Runs after all 4 build jobs; POSTs to `/admin/notify-update` so the backend can surface the new version for in-app update checks |

All build artifacts are uploaded directly to the GitHub Release via `gh release upload`.

**Secrets required:** `KEYSTORE_BASE64`, `KEY_STORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`, `NOTIFY_UPDATE_SECRET`  
**Variables required:** `BACKEND_URL`

> **Why `notify-backend` is in `release.yml` and not a separate workflow:** GitHub Actions blocks cross-workflow triggers fired by `GITHUB_TOKEN`. The notify step must run in the same workflow as the release creation to avoid the permission restriction.

---

## clean_stale_branches.yml — Stale branch cleanup

**Trigger:** schedule, daily at 00:00 UTC

Runs [`fpicalausa/remove-stale-branches`](https://github.com/fpicalausa/remove-stale-branches) v2.4.0 with `dry-run: true`, so it only lists the branches it would delete in the job log. Check that output before setting `dry-run: false`.
