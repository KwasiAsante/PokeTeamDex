# Use the hosted instance

The project owner runs a copy of PokeTeamDex's server that anyone using the
app can sync with. You don't need to set anything up.

## Addresses

| What | Address |
|---|---|
| Web app | <https://poketeamdex.web.app> |
| Backend API (the app's default server) | `https://poketeamdex.duckdns.org` |
| Sprite service (Pokémon images) | `https://sprites.poketeamdex.duckdns.org` |

## Get started

1. [Install the app](../using/install.md) or open the web app.
2. Leave **Settings → App Configuration → API Base URL** at its default,
   `https://poketeamdex.duckdns.org`.
3. **Settings → Account → Sign In → Create Account** with an email and a
   password.

Your teams, boxes, folders and tags then [sync](../using/accounts-and-sync.md)
across every device you sign in on. Pokédex and reference data load without an
account.

## What the hosted instance is for

The hosted server is there for people **using the app**. It runs on the
owner's home server with a free-plan database, so it has no capacity to spare
for other traffic.

- **Calling the API from your own scripts, bots or tools?** Please
  [run your own copy](../self-host/index.md). It's a couple of Docker
  containers, and your copy serves its own interactive API docs.
- The [API reference](../reference/index.md) documents every endpoint for
  your own copy.
- Your data lives on the owner's server. If you'd rather keep it on yours,
  self-host and point the app at it.
