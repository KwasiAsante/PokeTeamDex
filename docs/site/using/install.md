# Install the app

| Platform | How to get it |
|---|---|
| **Web** | Open <https://poketeamdex.web.app>. Nothing to install. |
| **Android** | Download `PokeTeamDex-<version>.apk` from [GitHub Releases](https://github.com/KwasiAsante/PokeTeamDex/releases) and open it (allow installs from your browser or file manager when asked). |
| **Windows** | Download `PokeTeamDex-<version>-Setup.exe` (recommended) or `-Setup.msi` from Releases and run it. |
| **Linux** | Download the `-x86_64.AppImage` (make it executable and run it), the `.flatpak` (`flatpak install --user PokeTeamDex-<version>.flatpak`), or the `-linux-x64.tar.gz` (extract it, then run `./install.sh` to add it to your app menu, or run `poke_team_dex` directly). |
| **macOS / iOS** | No published builds; build from source (see [Building apps](../developing/building.md)). |

## Installing over an existing version

The Windows installers and the Linux `install.sh` check for a copy that is
already installed before changing anything:

| Already installed | What happens |
|---|---|
| An older version | The install goes ahead as an update. The folder step is pre-filled with the existing install's folder (you can still change it). The EXE asks you to confirm the update first. |
| The same version | Stops: uninstall it first to reinstall. |
| A newer version | Stops: uninstall it first to install the older one. Nothing is downgraded. |
| A different architecture (for example 64-bit installed, 32-bit installer) | Stops, naming both versions and architectures: get an installer of the installed architecture, or uninstall first. |

- The MSI and the EXE are separate products: each only checks for its own
  earlier installs, so use the same one each time.
- **Linux tar.gz:** run `./install.sh` from the new version's folder. If an
  older version is set up in another folder, it offers to update that folder
  in place. To uninstall, run `./install.sh --uninstall` from the installed
  folder: it removes the app menu entry, then asks before deleting the folder.
- **Flatpak** manages versions itself: `flatpak install` skips an app that's
  already installed, and `flatpak uninstall io.github.KwasiAsante.PokeTeamDex`
  removes it.
- Uninstalling never deletes your teams or settings.

## Updates

When it starts, the app checks [GitHub Releases](https://github.com/KwasiAsante/PokeTeamDex/releases)
for a newer version and offers the download for your platform (**Settings →
About** shows it too). On Android, iOS and macOS a push notification also
announces each release. The web app is always the latest version.
