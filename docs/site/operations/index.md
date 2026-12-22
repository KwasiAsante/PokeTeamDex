# Server operations

Day-to-day running of a PokeTeamDex server. Commands use the placeholders from
[Run your own](../self-host/index.md): `<your-dir>`, `<api-host>`,
`<sprites-host>`; containers are `poketeamdex_api` and `poketeamdex_sprites`.

| Task | Page |
|---|---|
| Update to a new version, test a branch build | [Deploy and update](deploy.md) |
| Read logs, send them to Loki | [Logs](logs.md) |
| Flush caches after a data or config change | [Caches](caches.md) |
| Refresh Showdown data, TM/HM data | [Game data updates](game-data.md) |
| Release notifications to the app | [App releases](app-releases.md) |
| Daily off-site database backups, restoring | [Backups](backups.md) |
| Neon quota failover to the local copy, switching by hand, reconciling | [Database failover](database-failover.md) |
| Sprite service layouts, networking, the API link | [Running the sprite service](sprite-service.md) |
