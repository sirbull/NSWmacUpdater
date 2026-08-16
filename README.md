<p align="center">
  <img src="assets/readme-header.png" alt="Switch SD Updater" width="100%">
</p>

<h1 align="center">Switch SD Updater</h1>

<p align="center">
  <strong>Safe, additive Nintendo Switch SD card updates from macOS.</strong><br>
  Standalone • Local-first • Automatic backups • No Python installation required
</p>

<p align="center">
  <img alt="Version 1.0" src="https://img.shields.io/badge/version-1.0-58f29b?style=flat-square">
  <img alt="macOS 11+" src="https://img.shields.io/badge/macOS-11%2B-20c8ff?style=flat-square">
  <img alt="Apple Silicon" src="https://img.shields.io/badge/Apple%20Silicon-supported-ff7268?style=flat-square">
</p>

Switch SD Updater is a local macOS utility for safely updating a Nintendo Switch SD card. It provides a simple browser-based interface while all file operations run locally on your Mac.

## Why this app exists

Finder can create extra metadata when it copies files to FAT or exFAT volumes. This commonly includes `.DS_Store` files and AppleDouble files whose names start with `._`. Those sidecar files are how macOS preserves resource forks and extended metadata on file systems that do not support them natively.

The extra files are harmless to macOS, but they can create clutter or compatibility problems when an SD card is read by other software or devices. Switch SD Updater copies only regular file data, does not copy extended attributes or resource forks, and removes `.DS_Store` and `._*` metadata from folders touched by an update.

The updater is additive: it only adds or replaces files that are present in the selected package. Existing unrelated files in `bootloader`, `switch`, `atmosphere`, or any other folder are not deleted.

## Features

- Install Atmosphère from a selectable GitHub release or local ZIP file.
- Install Hekate from a selectable GitHub release or local ZIP file.
- Optionally update `fusee.bin` and the root `payload.bin`.
- Install a Homebrew app from a GitHub release, direct HTTPS URL, ZIP file, or NRO file.
- Place standalone NRO files in `switch/<app-name>/` automatically.
- Install a locally selected sigpatches ZIP without locating, downloading, or providing that content.
- Create an optional rollback backup before every update.
- List, rename, restore, delete, and reveal backups in Finder.
- Create an automatic safety backup before restoring another backup.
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
6. Select **Review and start update**.
7. Choose whether to create a backup before the update.
8. Wait for the operation to finish, then eject the SD card in Finder before removing it.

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
