---
hide:
  - navigation
  - toc
---

# Sprite service API

The self-hosted sprite service (#244): image files, the lookup API the backend
uses, and the admin API behind the `/admin` UI.

- **Auth:** files and the lookup API (`/v1/...`) are public. The admin API
  (`/v1/admin/...`) needs `X-Admin-Secret`, set to the service's `ADMIN_SECRET`.
- **Interactive docs:** every copy serves Swagger UI at `/docs` and ReDoc at
  `/redoc`.
- **Raw schema:** [OpenAPI JSON](sprites.json)

<div id="redoc"></div>
<script src="https://cdn.jsdelivr.net/npm/redoc@2.5.4/bundles/redoc.standalone.js"></script>
<script>
  Redoc.init('../sprites.json', { hideHostname: true }, document.getElementById('redoc'));
</script>
