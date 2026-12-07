# App releases

When a version tag is pushed, `release.yml` builds the apps, publishes a GitHub
release, then calls the API:

```bash
curl -X POST https://<api-host>/admin/notify-update \
  -H "X-Notify-Secret: $NOTIFY_UPDATE_SECRET" -H "Content-Type: application/json" \
  -d '{"version": "v1.3.0", "release_url": "https://github.com/KwasiAsante/PokeTeamDex/releases/tag/v1.3.0"}'
```

The API then:

- remembers the version for `GET /admin/version` (until the next restart,
  when it falls back to `APP_VERSION`);
- sends a push notification to the `app-updates` topic if
  `FIREBASE_SERVICE_ACCOUNT_JSON` is set (Android, iOS and macOS apps).

The app itself checks GitHub Releases for updates, so a self-hosted server
needs none of this; CI only notifies the URL in the repo's `BACKEND_URL`
variable (the owner's server).
