# CI workflows

GitHub Actions in `.github/workflows/`. Triggers, steps and pinned versions in
detail: [`.github/workflows/README.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/.github/workflows/README.md).

| Workflow | Runs on | What it does |
|---|---|---|
| `pr-check.yml` | Every PR to `main` | `flutter analyze` (fails on infos too) and `flutter test` on the pinned Flutter |
| `backend-check.yml` | PRs and pushes touching `backend/` or `shared/` | Backend pytest with a `postgres:18` service |
| `scripts-check.yml` | PRs and pushes touching `scripts/` | Scripts pytest |
| `deploy-docs.yml` | PRs and pushes touching the docs, the services' app code or `shared/` | Exports the API schemas, builds this site (strict), checks it; deploys to GitHub Pages from `main` |
| `deploy-web.yml` | Push to `main`, version tags | Builds the web app and deploys it to Firebase Hosting |
| `deploy-backend.yml` | Push to `main` touching `backend/` | Builds and pushes the API image to GHCR |
| `deploy-sprites.yml` | Push touching `sprites/` or the `shared/` files it copies | Sprite service tests, then its image (`latest` from `main`, branch tags otherwise) |
| `deploy-backup.yml` | Push touching `backend/backup/` | The backup runner image |
| `release.yml` | Version tags (`v*.*.*`) | Android APK, Windows MSI/EXE, Linux tar.gz/AppImage/Flatpak, a GitHub release, then notifies the API |
| `clean_stale_branches.yml` | Daily | Stale branch cleanup (currently a dry run) |

The image workflows only publish; servers pull ([Deploy and update](../operations/deploy.md)).

Flutter is pinned (3.50.1) in `deploy-web.yml`, `release.yml` and
`pr-check.yml`; change all three together.
