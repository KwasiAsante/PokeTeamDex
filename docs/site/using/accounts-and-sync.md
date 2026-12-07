# Accounts and sync

You don't need an account: teams, folders and tags are saved on your device
and work offline. An account adds **sync**, so the same teams show up on every
device you sign in on.

## Create an account or sign in

1. Open **Settings → Account** and tap **Sign In**.
2. New here? Choose **Create Account**, enter an email and password.
3. Once signed in, Settings shows **Signed in — your teams sync to the cloud**.

The app talks to the server set in **Settings → App Configuration → API Base
URL**. It defaults to the hosted server (`https://poketeamdex.duckdns.org`); to
use your own, see [Run your own](../self-host/index.md#point-the-app-at-your-server).

## How sync works

Every change is written to your device first and queued. The queue is sent to
the server, then the app pulls everything that changed elsewhere:

- when your connection comes back,
- every 15 minutes while the app is open,
- about once an hour in the background on Android,
- when the app comes back to the foreground,
- when you tap **Sync now** in **Settings → Sync**.

**Settings → Sync** shows the sync status, with buttons for **Sync now** and
the **Sync monitor** (queued changes and errors). Deleting something on one device deletes it on the
others at their next sync.

## Signing out

**Settings → Account → Sign Out** stops syncing. Your teams stay on the device.
