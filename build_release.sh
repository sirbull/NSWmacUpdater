#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
VERSION="1.0.0"
ARCH="$(uname -m)"
case "$ARCH" in
  arm64) PLATFORM_NAME="Apple-Silicon" ;;
  x86_64) PLATFORM_NAME="Intel" ;;
  *) echo "Unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

"$PROJECT_DIR/build_app.sh"

RELEASE_DIR="$PROJECT_DIR/release"
mkdir -p "$RELEASE_DIR"
RELEASE_ZIP="$RELEASE_DIR/Switch-SD-Updater-v${VERSION}-macOS-${PLATFORM_NAME}.zip"
RELEASE_BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/switch-sd-updater-release.XXXXXX")"
TEMP_ZIP="$RELEASE_BUILD_DIR/release.zip"
trap 'rm -rf "$RELEASE_BUILD_DIR"' EXIT

(cd "$PROJECT_DIR" && COPYFILE_DISABLE=1 /usr/bin/zip -qry -X "$TEMP_ZIP" "Switch SD Updater.app")
mv -f "$TEMP_ZIP" "$RELEASE_ZIP"
(cd "$RELEASE_DIR" && shasum -a 256 "$(basename "$RELEASE_ZIP")" > "$(basename "$RELEASE_ZIP").sha256")

echo "Release archive: $RELEASE_ZIP"
echo "Checksum: $RELEASE_ZIP.sha256"
