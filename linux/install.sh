#!/bin/bash
# Registers PokeTeamDex (the tar.gz bundle) in the desktop launcher.
#
#   ./install.sh              set up this folder (or update an older setup)
#   ./install.sh --uninstall  remove the launcher entry, then offer to delete
#                             the app folder
#
# An existing setup is found through the launcher entry this script writes
# (#551). It records the version, architecture and folder:
#   other architecture set up      → stop
#   same or newer version set up   → stop ("uninstall it first")
#   older version set up elsewhere → offer to update that folder in place
set -e

SELF="$(readlink -f "$0")"
HERE="$(dirname "$SELF")"
APP_ID="io.github.KwasiAsante.PokeTeamDex"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
DESKTOP="$DATA_HOME/applications/$APP_ID.desktop"
ICON="$DATA_HOME/icons/hicolor/256x256/apps/$APP_ID.png"

# ── Helpers ──────────────────────────────────────────────────────────────

# Value of KEY=... in FILE ('' if absent).
read_key() {
  grep -m1 "^$2=" "$1" 2>/dev/null | cut -d= -f2- || true
}

# Prints 1 if version $1 > $2, 0 if equal, -1 if lower.
compare_versions() {
  if [ "$1" = "$2" ]; then echo 0
  elif [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n1)" = "$1" ]; then echo 1
  else echo -1
  fi
}

# Asks a yes/no question; $2 is the answer used when there is no terminal.
ask() {
  local reply
  if [ ! -t 0 ]; then [ "$2" = yes ]; return; fi
  if [ "$2" = yes ]; then read -r -p "$1 [Y/n] " reply; [[ ! "$reply" =~ ^[Nn] ]]
  else read -r -p "$1 [y/N] " reply; [[ "$reply" =~ ^[Yy] ]]
  fi
}

refresh_caches() {
  gtk-update-icon-cache "$DATA_HOME/icons/hicolor" 2>/dev/null || true
  update-desktop-database "$DATA_HOME/applications" 2>/dev/null || true
}

# Folder of the current setup: X-PokeTeamDex-Dir, or for setups made before
# #551 the folder of the Exec= binary.
installed_dir() {
  local dir exec
  dir="$(read_key "$DESKTOP" X-PokeTeamDex-Dir)"
  if [ -z "$dir" ]; then
    exec="$(read_key "$DESKTOP" Exec)"
    exec="${exec%\"}"; exec="${exec#\"}"
    [ -n "$exec" ] && dir="$(dirname "$exec")"
  fi
  printf '%s' "$dir"
}

# ── Uninstall ────────────────────────────────────────────────────────────

if [ "$1" = "--uninstall" ]; then
  if [ ! -f "$DESKTOP" ]; then
    echo "PokeTeamDex isn't set up in your launcher; nothing to uninstall."
    exit 0
  fi
  DIR="$(installed_dir)"
  rm -f "$DESKTOP" "$ICON"
  refresh_caches
  echo "Removed PokeTeamDex from your launcher."
  if [ -n "$DIR" ] && [ -x "$DIR/poke_team_dex" ]; then
    if ask "Also delete the app folder $DIR?" no; then
      rm -rf "$DIR"
      echo "Deleted $DIR."
    else
      echo "The app files are still in $DIR; delete that folder to remove them."
    fi
  fi
  echo "Your teams and settings are kept; this only removes the app itself."
  exit 0
fi

if [ -n "$1" ]; then
  echo "Usage: $0 [--uninstall]" >&2
  exit 2
fi

# ── Install ──────────────────────────────────────────────────────────────

NEW_VERSION="$(read_key "$HERE/release-info" VERSION)"
NEW_ARCH="$(read_key "$HERE/release-info" ARCH)"
TARGET="$HERE"

if [ -f "$DESKTOP" ]; then
  OLD_DIR="$(installed_dir)"
  OLD_VERSION="$(read_key "$DESKTOP" X-PokeTeamDex-Version)"
  OLD_ARCH="$(read_key "$DESKTOP" X-PokeTeamDex-Arch)"
  OLD_ARCH="${OLD_ARCH:-x86_64}" # setups before #551 were all x86_64

  if [ -n "$OLD_DIR" ] && [ "$OLD_DIR" != "$HERE" ] && [ -x "$OLD_DIR/poke_team_dex" ]; then
    if [ -n "$NEW_ARCH" ] && [ "$OLD_ARCH" != "$NEW_ARCH" ]; then
      echo "PokeTeamDex ${OLD_VERSION:-(older version)} ($OLD_ARCH) is set up at $OLD_DIR." >&2
      echo "This is PokeTeamDex $NEW_VERSION ($NEW_ARCH)." >&2
      echo >&2
      echo "Download a build for $OLD_ARCH newer than ${OLD_VERSION:-the installed one}, or uninstall it first" >&2
      echo "($OLD_DIR/install.sh --uninstall) and make sure the version you want is compatible with your system." >&2
      exit 1
    fi

    # Setups before #551 record no version; they are all older.
    CMP=-1
    if [ -n "$OLD_VERSION" ] && [ -n "$NEW_VERSION" ]; then
      CMP="$(compare_versions "$OLD_VERSION" "$NEW_VERSION")"
    fi

    if [ "$CMP" = 0 ]; then
      echo "PokeTeamDex $OLD_VERSION is already set up at $OLD_DIR." >&2
      echo "To reinstall, uninstall it first: $OLD_DIR/install.sh --uninstall" >&2
      exit 1
    elif [ "$CMP" = 1 ]; then
      echo "PokeTeamDex $OLD_VERSION is already set up at $OLD_DIR, which is newer than this one ($NEW_VERSION)." >&2
      echo "To set up $NEW_VERSION, uninstall the existing version first: $OLD_DIR/install.sh --uninstall" >&2
      exit 1
    fi

    # Older version elsewhere: offer to update it in its own folder.
    case "$HERE/" in "$OLD_DIR/"*) NESTED=1 ;; *) NESTED=0 ;; esac
    case "$OLD_DIR/" in "$HERE/"*) NESTED=1 ;; esac
    if [ "$NESTED" = 1 ]; then
      echo "This folder is inside $OLD_DIR (or the other way round), so it can't be updated in place." >&2
      echo "Extract the new version somewhere else and run install.sh from there." >&2
      exit 1
    fi
    if ask "PokeTeamDex ${OLD_VERSION:-(older version)} is set up at $OLD_DIR. Update it to ${NEW_VERSION:-this version} there?" yes; then
      BACKUP="$OLD_DIR.old-$$"
      if ! mv "$OLD_DIR" "$BACKUP" 2>/dev/null; then
        echo "Can't write to $OLD_DIR. Re-run and answer 'n' to set up this folder instead," >&2
        echo "or move the new files there yourself." >&2
        exit 1
      fi
      if cp -a "$HERE/." "$OLD_DIR/"; then
        rm -rf "$BACKUP"
      else
        rm -rf "$OLD_DIR"
        mv "$BACKUP" "$OLD_DIR"
        echo "Copying the new files failed; $OLD_DIR is unchanged." >&2
        exit 1
      fi
      TARGET="$OLD_DIR"
      echo "Updated $OLD_DIR to ${NEW_VERSION:-this version}."
    fi
  fi
fi

# ── Register TARGET in the launcher ──────────────────────────────────────

mkdir -p "$(dirname "$ICON")" "$(dirname "$DESKTOP")"
cp "$TARGET/$APP_ID.png" "$ICON"

{
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      Exec=*) printf 'Exec="%s/poke_team_dex"\n' "$TARGET" ;;
      *) printf '%s\n' "$line" ;;
    esac
  done < "$TARGET/$APP_ID.desktop"
  printf 'X-PokeTeamDex-Dir=%s\n' "$TARGET"
  if [ -n "$NEW_VERSION" ]; then printf 'X-PokeTeamDex-Version=%s\n' "$NEW_VERSION"; fi
  if [ -n "$NEW_ARCH" ]; then printf 'X-PokeTeamDex-Arch=%s\n' "$NEW_ARCH"; fi
} > "$DESKTOP"

refresh_caches

printf 'Installed! Launch PokeTeamDex from your app menu, or run:\n  %s/poke_team_dex\n' "$TARGET"
