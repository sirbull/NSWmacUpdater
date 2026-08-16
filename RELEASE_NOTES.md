# Switch SD Updater 1.0.0

## What users need

- An Apple Silicon Mac (M1 or newer) running macOS 11 Big Sur or later.
- A way to connect the Nintendo Switch SD card to the Mac, such as a built-in SD slot or USB card reader.
- The `Switch-SD-Updater-v1.0.0-macOS-Apple-Silicon.zip` file from the **Assets** section of this release.

That is all. The release is standalone and already includes its Python runtime. Users do **not** need to install Python, Homebrew, pip, developer tools, or Terminal utilities.

An optional `.sha256` checksum file is included in the release assets for users who want to verify the downloaded archive.

Useful official Apple links:

- [Check which macOS version your Mac is using](https://support.apple.com/en-us/109033)
- [Update or upgrade macOS](https://support.apple.com/en-us/108382)
- [Apple guidance for safely opening downloaded apps](https://support.apple.com/en-ca/102445)

## Install

1. Download the Apple Silicon ZIP from the release **Assets**.
2. Double-click the ZIP to extract it.
3. Move `Switch SD Updater.app` to Applications or another convenient folder.
4. Open the app.
5. If this release has not been notarized, try opening it once, then go to **System Settings → Privacy & Security** and choose **Open Anyway** only if you trust the download source.

## Highlights

- Additive Atmosphère, Hekate, sigpatches, and Homebrew updates that preserve unrelated files.
- Local firmware ZIP extraction to `firmware/<zip-name>/`, with `.DS_Store` and `._*` metadata excluded.
- GitHub release, direct URL, ZIP, and NRO installation options.
- Optional rollback backups before updates.
- Backup listing, rename, restore, confirmed deletion, and Finder access.
- Automatic safety backup before a restore.
- Removal of macOS `.DS_Store` and AppleDouble `._*` metadata from folders touched by an update.
- RCM Injector for official Hekate and fusee payloads, or a user-selected `.bin` payload. This requires Google Chrome or Microsoft Edge on macOS.

## Architecture note

This attached build is for Apple Silicon. An Intel release must be built separately on an Intel Mac by running `./build_release.sh`. PyInstaller produces platform-specific binaries, so an Apple Silicon build cannot be presented as an Intel-compatible build.
