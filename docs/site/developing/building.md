# Building apps

Web, Android, Windows and Linux builds are automated: `deploy-web.yml` deploys
the web app on every push to `main`, and `release.yml` builds the rest on every
version tag ([Releases](releases.md)). Build by hand only to test or for macOS
and iOS.

| Platform | Distribution | Automated |
|---|---|:---:|
| Web | Firebase Hosting (`poketeamdex.web.app`) | ✓ push to `main` and tags |
| Android | APK on GitHub Releases | ✓ tags |
| Windows | MSI + EXE on GitHub Releases | ✓ tags |
| Linux | tar.gz + AppImage + Flatpak on GitHub Releases | ✓ tags |
| macOS | Manual | — |
| iOS | Manual | — |

## Web

```bash
flutter build web --release      # output: build/web
```

## Android

```bash
flutter build apk --release      # output: build/app/outputs/flutter-apk/app-release.apk
```

Release builds are signed with `android/release.jks` and `android/key.properties`
(both gitignored; CI gets them from GitHub Secrets).

## Windows

`release.yml` builds an MSI (WiX v4.0.5) and an EXE installer (Inno Setup).

## Linux: tar.gz, AppImage, Flatpak

`release.yml` builds and uploads all three on every version tag. To build them by hand:

### Prerequisites

```bash
sudo apt-get install -y \
  clang cmake ninja-build pkg-config libgtk-3-dev libx11-dev libxi-dev liblzma-dev \
  libfuse2 flatpak flatpak-builder

flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user --noninteractive flathub org.freedesktop.Platform//24.08 org.freedesktop.Sdk//24.08
```

### 1. Build the Flutter bundle

```bash
flutter build linux --release
```

The system tray comes from `tray_manager` 0.9, built on `nativeapi`: its C++ is compiled during this build against GTK 3, X11 and Xi (the `-dev` packages above), and the tray icon is a StatusNotifierItem over D-Bus. Nothing extra is bundled. GNOME shows it only with the AppIndicator extension (enabled on Ubuntu); KDE and most other desktops show it as-is.

### 2. Package tar.gz

Includes a `.desktop` file, app icon, and `install.sh` for desktop integration.

```bash
TAG=v1.3.0   # the release tag
BUNDLE=build/linux/x64/release/bundle
cp linux/flatpak/io.github.KwasiAsante.PokeTeamDex.desktop "$BUNDLE/"
cp assets/images/app_icon.png "$BUNDLE/io.github.KwasiAsante.PokeTeamDex.png"
cp linux/install.sh "$BUNDLE/install.sh"
chmod +x "$BUNDLE/install.sh"
printf 'VERSION=%s\nARCH=%s\n' "${TAG#v}" "$(uname -m)" > "$BUNDLE/release-info"
cd "$BUNDLE" && tar -czf ~/PokeTeamDex-$TAG-linux-x64.tar.gz . && cd -
```

After extracting, users run `./install.sh` once to register the app in their launcher.
`install.sh` compares `release-info` against an existing setup (see
[Installing over an existing version](../using/install.md#installing-over-an-existing-version));
without the file it skips those checks.

### 3. Build AppImage

Requires `libfuse2`. Run `appimagetool` with `APPIMAGE_EXTRACT_AND_RUN=1` if FUSE is unavailable.

```bash
TAG=v1.3.0
wget -q "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage" \
  -O /tmp/appimagetool
chmod +x /tmp/appimagetool

mkdir -p /tmp/PokeTeamDex.AppDir
cp -r build/linux/x64/release/bundle/. /tmp/PokeTeamDex.AppDir/

printf '#!/bin/bash\nSELF=$(readlink -f "$0")\nHERE=$(dirname "$SELF")\nexec "$HERE/poke_team_dex" "$@"\n' \
  > /tmp/PokeTeamDex.AppDir/AppRun
chmod +x /tmp/PokeTeamDex.AppDir/AppRun

printf '[Desktop Entry]\nName=PokeTeamDex\nExec=poke_team_dex\nIcon=io.github.KwasiAsante.PokeTeamDex\nType=Application\nCategories=Game;\n' \
  > /tmp/PokeTeamDex.AppDir/io.github.KwasiAsante.PokeTeamDex.desktop
cp assets/images/app_icon.png /tmp/PokeTeamDex.AppDir/io.github.KwasiAsante.PokeTeamDex.png
ln -sf io.github.KwasiAsante.PokeTeamDex.png /tmp/PokeTeamDex.AppDir/.DirIcon

APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 /tmp/appimagetool \
  /tmp/PokeTeamDex.AppDir ~/PokeTeamDex-$TAG-x86_64.AppImage
```

To run: `chmod +x PokeTeamDex-*.AppImage && ./PokeTeamDex-*.AppImage`. Double-click in a file manager requires `libfuse2` installed on the host.

### 4. Build Flatpak

The manifest packages the bundle from step 1 into the `org.freedesktop.Platform` 24.08 runtime; there are no extra modules to build. For the tray it grants `--talk-name=org.kde.StatusNotifierWatcher` and `--own-name=org.kde.StatusNotifierItem-2-1` (the app is PID 2 in the sandbox).

```bash
TAG=v1.3.0

# Route all output through /tmp (ext4) so rofiles-fuse overlay works correctly.
# Required when the project directory is on NTFS/exFAT/FUSE-mounted storage.
flatpak-builder --user --force-clean \
  --state-dir=/tmp/poke-flatpak-state \
  --repo=/tmp/poke-flatpak-repo \
  /tmp/poke-flatpak-build \
  linux/flatpak/manifest.yml
flatpak build-bundle /tmp/poke-flatpak-repo ~/PokeTeamDex-$TAG.flatpak \
  io.github.KwasiAsante.PokeTeamDex

# Clean up build artefacts
rm -rf /tmp/poke-flatpak-state /tmp/poke-flatpak-repo /tmp/poke-flatpak-build
```

To install: `flatpak install PokeTeamDex-*.flatpak`  
To run: `flatpak run io.github.KwasiAsante.PokeTeamDex`

> **Note**: if your project directory is on a native ext4/btrfs filesystem, you can omit the `--state-dir`/`--repo` overrides and build in-place using `--disable-rofiles-fuse` instead.

### 5. Upload to GitHub Release

```bash
TAG=v1.3.0
gh release upload $TAG \
  ~/PokeTeamDex-$TAG-linux-x64.tar.gz \
  ~/PokeTeamDex-$TAG-x86_64.AppImage \
  ~/PokeTeamDex-$TAG.flatpak \
  --clobber
```

## macOS / iOS

Not automated:

```bash
flutter build macos --release
flutter build ios --release      # needs macOS, Xcode and a provisioning profile
```
