# Conventions

The full rules, including the ones written for coding agents, are in
[`CLAUDE.md`](https://github.com/KwasiAsante/PokeTeamDex/blob/main/CLAUDE.md).
The essentials:

## Branches and pull requests

- Never commit straight to `main`. Pull `main`, branch as
  `<type>/<short-description>` (`feat/box-size-setting`,
  `fix/gen1-stat-preview`), push, open a PR to `main`.
- Exceptions: version bumps, `TODO.md` and `CLAUDE.md` updates, and one-line
  fixes unblocking a CI run.
- Trace a bug or feature through every layer first, then ship **one PR** with
  every layer's change; don't open a chain of partial PRs.
- Commit messages follow conventional commits: `feat:`, `fix:`, `chore:`,
  `refactor:`, `docs:`.

## Issues and TODO.md

`TODO.md` and GitHub issues mirror each other: a new issue gets a `- [ ]`
entry and the reverse. Close an issue (and check its entry) only once its PR
is **merged**. Issues labelled `investigation` get a research document and an
investigation PR before any code.

## Docs

When behaviour, commands, env vars or deploy steps change, update the matching
page in `docs/site/` in the same PR. The API reference is generated: document
endpoints in their route docstrings and `summary=`. Every source folder keeps
its README up to date.

## Synced fields: change every layer

A field on a synced entity (team, folder, slot, Pokémon instance, tag) must be
changed in all of these, never just some:

| Layer | File |
|---|---|
| Server model | `backend/app/models/team.py` |
| Server migration | `backend/alembic/versions/<next>.py` |
| Push schema (what the server accepts) | `backend/app/schemas/team.py` (the op schemas) |
| Push handler | `backend/app/routers/sync.py` |
| Pull schema (what the server returns) | `backend/app/schemas/team.py` (the response schemas) |
| App push | `lib/services/sync/sync_service.dart` (`_buildOp`) |
| App pull | `lib/services/sync/sync_service.dart` (`_mergeX`) |
| App table | `lib/database/tables/*.dart` (plus a [schema migration](../database/app-database.md)) |

A field missing from the op schema is silently ignored on push; one missing
from the response schema never reaches the app; one not read in `_mergeX` is
dropped.

## App code

- Import `package:material_ui/material_ui.dart`, never
  `package:flutter/material.dart`.
- Stateful list items get `key: ValueKey(<id>)`.
- The Pokémon detail screen is the reference for displaying Pokémon data;
  image URLs come from the backend, never built in the app.
