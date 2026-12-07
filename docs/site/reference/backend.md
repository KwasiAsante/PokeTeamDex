---
hide:
  - navigation
  - toc
---

# Backend API

The FastAPI backend: accounts, sync, Pokémon data, catalogs and misc art.

- **Auth:** most data routes need `Authorization: Bearer <token>`. Get a token
  from `POST /auth/register` or `POST /auth/login`. Pokémon, catalog and misc
  routes are public. Admin routes (except `GET /admin/version`) need `X-Admin-Secret` (or
  `X-Notify-Secret` for release notifications), set to the server's
  `NOTIFY_UPDATE_SECRET`.
- **Interactive docs:** a self-hosted copy serves Swagger UI at `/docs` when
  started with `DEBUG=true` (off in production).
- **Raw schema:** [OpenAPI JSON](backend.json)

<div id="redoc"></div>
<script src="https://cdn.jsdelivr.net/npm/redoc@2.5.4/bundles/redoc.standalone.js"></script>
<script>
  Redoc.init('../backend.json', { hideHostname: true }, document.getElementById('redoc'));
</script>
