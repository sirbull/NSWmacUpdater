<p align="center">
  <img src="assets/readme-header.png" alt="Switch SD Updater" width="100%">
</p>

<h1 align="center">Switch SD Updater</h1>

<p align="center">
  <strong>Safe, additive Nintendo Switch SD card updates from macOS.</strong><br>
  Standalone • Local-first • Automatic backups • No Python installation required
</p>

<p align="center">
  <img alt="Version 1.0.0" src="https://img.shields.io/badge/version-1.0.0-58f29b?style=flat-square">
  <img alt="macOS 11+" src="https://img.shields.io/badge/macOS-11%2B-20c8ff?style=flat-square">
  <img alt="Apple Silicon" src="https://img.shields.io/badge/Apple%20Silicon-supported-ff7268?style=flat-square">
</p>

Switch SD Updater is a local macOS utility for safely updating a Nintendo Switch SD card. It provides a simple browser-based interface while all file operations run locally on your Mac.

## Why this app exists

Finder can create extra metadata when it copies files to FAT or exFAT volumes. This commonly includes `.DS_Store` files and AppleDouble files whose names start with `._`. Those sidecar files are how macOS preserves resource forks and extended metadata on file systems that do not support them natively.

The extra files are harmless to macOS, but they can create clutter or compatibility problems when an SD card is read by other software or devices. Switch SD Updater copies only regular file data, does not copy extended attributes or resource forks, and removes `.DS_Store` and `._*` metadata from folders touched by an update.

Use **Check SD card for macOS bugs** to scan the entire selected card and remove only those same Finder metadata files. The cleanup creates a reversible backup when it finds files; it does not remove regular, hidden, or Switch system files.

The updater is additive: it only adds or replaces files that are present in the selected package. Existing unrelated files in `bootloader`, `switch`, `atmosphere`, or any other folder are not deleted.

## Features

- Install Atmosphère from a selectable GitHub release or local ZIP file.
- Install Hekate from a selectable GitHub release or local ZIP file.
- Optionally update `fusee.bin` and the root `payload.bin`.
- Send an official Hekate or fusee payload, or a selected `.bin` file, to a compatible Switch in RCM mode from the RCM Injector section.
- Install a Homebrew app from a GitHub release, direct HTTPS URL, ZIP file, or NRO file.
- Place standalone NRO files in `switch/<app-name>/` automatically.
- Install a locally selected sigpatches ZIP without locating, downloading, or providing that content.
- Extract a locally selected firmware ZIP into its own `firmware/<zip-name>/` folder on the SD card.
- Create an optional rollback backup before every update.
- List, rename, restore, delete, and reveal backups in Finder.
- Create an automatic safety backup before restoring another backup.
- Scan the entire SD card for Finder metadata and safely clean `.DS_Store` and `._*` files.
- Validate ZIP paths and reject symbolic links and path traversal.
- Back up overwritten files and track newly introduced files.
- Display live progress and detailed logs.
- Start from a normal macOS `.app` without an open Terminal window.

## Install on macOS

1. Download the correct ZIP from the **Assets** section of the latest GitHub release and extract it.
2. Move `Switch SD Updater.app` to a convenient location, such as Applications.
3. Double-click `Switch SD Updater.app`.
4. If macOS blocks an unsigned or unnotarized build, follow [Apple's guidance for safely opening downloaded apps](https://support.apple.com/en-ca/102445). Only override the warning if you trust the download source.

### Requirements for the standalone release

- Apple Silicon Mac (M1 or newer).
- macOS 11 Big Sur or later.
- An SD card slot or USB card reader.

No separate software is required. The release includes its own Python runtime, and users do not need Python, Homebrew, pip, Xcode, developer tools, or Terminal utilities.

### RCM Injector browser requirement

The RCM Injector uses WebUSB. Open the app in Google Chrome or Microsoft Edge on macOS; Safari and Firefox do not provide the required WebUSB support. The app asks you to select the APX device before it can send a payload.

Official Apple resources:

- [Check which macOS version is installed](https://support.apple.com/en-us/109033)
- [Update or upgrade macOS](https://support.apple.com/en-us/108382)

> Public releases should be signed and notarized with an Apple Developer ID to avoid the first-launch security warning.

## Quick start

1. Insert the Nintendo Switch SD card into your Mac.
2. Open Switch SD Updater and select the correct mounted volume.
3. Enable the packages you want to install.
4. For Atmosphère or Hekate, choose either a GitHub repository URL and release, or a local ZIP.
5. For a Homebrew app, choose GitHub, a direct `.zip`/`.nro` URL, or a local file.
6. Optionally choose a local firmware ZIP. It is extracted under `firmware/<zip-name>/` and Finder metadata is removed from that destination.
7. Select **Review and start update**.
8. Choose whether to create a backup before the update.
9. Wait for the operation to finish, then eject the SD card in Finder before removing it.

## Backups

Backups are shown in the **Backups** section of the app. Their default names use this format:

```text
backup-dd.mm.yyyy-hh.mm.ss
```

You can rename, restore, or delete a backup. Deletion always requires confirmation. Restoring also requires confirmation and creates a new safety backup of the current state first.

Backups are stored in the standard writable macOS application data location:

```text
~/Library/Application Support/Switch SD Updater/Backups/
```

Use **Open in Finder** in the app to access the folder directly. Backups are not stored inside the `.app` bundle because changing files inside a signed app would invalidate its code signature.

Each backup contains:

- Original copies of files that were overwritten.
- A manifest of files introduced by the update.
- Package, SD volume, timestamp, status, and display-name metadata.

During restore, original files are copied back and only files recorded as newly introduced by that update are removed. Unrelated files remain untouched.

## Homebrew packages

A standalone `.nro` is installed as:

```text
switch/<app-name>/<filename>.nro
```

The app name is derived from the filename unless you enter a custom app folder name. ZIP packages retain their own directory structure and are merged into the SD root without deleting unrelated files.

## Privacy and network access

The server listens only on `127.0.0.1`, so other computers on the network cannot access it. Network requests are made only when you request GitHub release information or explicitly choose a file to download.

Logs are stored at:

```text
~/Library/Logs/SwitchSDUpdaterWeb.log
~/Library/Logs/SwitchSDUpdaterLauncher.log
```

## Sources and acknowledgements

### Payload releases

- [Atmosphère](https://github.com/Atmosphere-NX/Atmosphere) — official Atmosphère releases and `fusee.bin` payloads offered by the app.
- [Hekate](https://github.com/CTCaer/hekate) — official Hekate releases and payloads offered by the app.

### RCM Injector

The payload construction and WebUSB USB-transfer flow in the RCM Injector are adapted from [WebRCM](https://github.com/reubenjds/webrcm), under its MIT license. The complete required attribution text is included in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and in the packaged app.

WebRCM in turn credits these projects, which are acknowledged here as part of that lineage:

- [Original WebRCM](https://github.com/webrcm/webrcm.github.io)
- [web-fusee-launcher](https://github.com/atlas44/web-fusee-launcher) by atlas44

### Technical references

- [MDN WebUSB API](https://developer.mozilla.org/en-US/docs/Web/API/WebUSB_API) — browser API and compatibility guidance.
- [W3C Secure Contexts](https://www.w3.org/TR/secure-contexts/) — local `127.0.0.1` secure-context behavior required for WebUSB.

## Development

Development builds require Python 3.12 and the packages in `requirements-build.txt`. The build script creates a private `.build-venv` automatically and uses `uv` to locate Python 3.12 when available.

After changing `server.py`, the web files, or the icon, rebuild the standalone app:

```bash
./build_app.sh
```

Create the GitHub release ZIP with:

```bash
./build_release.sh
```

PyInstaller builds are architecture-specific. Build the Apple Silicon release on an Apple Silicon Mac and an Intel release on an Intel Mac.

Run the automated tests with:

```bash
python3 -m unittest discover -s tests -v
```

`Start Switch SD Updater.command` remains available as a development fallback. Regular users should open the `.app` bundle.
