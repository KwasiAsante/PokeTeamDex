# Releases

Versions are `vX.Y.Z` tags; the app's version is `version:` in `pubspec.yaml`
(`X.Y.Z+build`).

## Cut a release

1. Bump `version:` in `pubspec.yaml`, add a `## [X.Y.Z] — <date>` entry to
   `CHANGELOG.md`, and update any docs that mention the version. These can go
   straight to `main`.
2. Tag the latest `main`:

    ```bash
    git pull origin main
    git tag vX.Y.Z && git push origin vX.Y.Z
    ```

3. `release.yml` builds Android, Windows and Linux, publishes the GitHub
   release with every artifact, and notifies the API
   ([App releases](../operations/app-releases.md)); `deploy-web.yml` deploys
   the web app for the tag.

## Retag

To move a tag (e.g. after fixing a failed build):

```bash
git tag -d vX.Y.Z && git push origin :vX.Y.Z
git pull origin main
git tag vX.Y.Z && git push origin vX.Y.Z
```

## Release secrets

`release.yml` and `deploy-web.yml` use the repo's secrets
(`KEYSTORE_BASE64`, `KEY_STORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`,
`FIREBASE_SERVICE_ACCOUNT_JSON`, `NOTIFY_UPDATE_SECRET`) and the `BACKEND_URL`
variable. Names only; never commit values.
