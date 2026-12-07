# docs/site — PokeTeamDex docs site

Sources for the docs site at <https://kwasiasante.github.io/PokeTeamDex/> (#403).
Built by [Zensical](https://zensical.org) from the root `mkdocs.yml` and deployed
to GitHub Pages by `.github/workflows/deploy-docs.yml`. This README and
`requirements.txt` are excluded from the build.

## Preview locally

```bash
python3 -m venv .venv-docs
.venv-docs/bin/pip install -r docs/site/requirements.txt
.venv-docs/bin/zensical serve -f mkdocs.yml      # http://localhost:8000
.venv-docs/bin/zensical build -f mkdocs.yml --clean --strict   # what CI runs
```

The API reference pages need the generated schemas first; see
`scripts/export_openapi.py`.

## Layout

| Folder | Nav section |
|---|---|
| `index.md` | Home |
| `using/` | Using the app |
| `hosted/` | Use the hosted instance |
| `self-host/` | Run your own |
| `operations/` | Server operations |
| `sprites/` | Sprite service |
| `database/` | Database |
| `developing/` | Developing |
| `reference/` | API reference (`backend.json`, `sprites.json` are generated, gitignored) |

New pages must be added to `nav` in `mkdocs.yml`. Keep links relative (the site
is served under `/PokeTeamDex/`) and never put env values or secrets on a page.
