#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_BUNDLE="$PROJECT_DIR/Switch SD Updater.app"
BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/switch-sd-updater-build.XXXXXX")"
NEW_APP="$BUILD_DIR/Switch SD Updater.app"
BUILD_VENV="$PROJECT_DIR/.build-venv"

cleanup() {
  rm -rf "$BUILD_DIR"
}
trap cleanup EXIT

if [[ -n "${SWITCH_UPDATER_BUILD_PYTHON:-}" ]]; then
  BUILD_PYTHON="$SWITCH_UPDATER_BUILD_PYTHON"
elif command -v uv >/dev/null 2>&1 && uv python find 3.12 >/dev/null 2>&1; then
  BUILD_PYTHON="$(uv python find 3.12)"
else
  BUILD_PYTHON="$(command -v python3)"
fi

if [[ ! -x "$BUILD_VENV/bin/pyinstaller" ]]; then
  "$BUILD_PYTHON" -m venv "$BUILD_VENV"
  "$BUILD_VENV/bin/python" -m pip install --disable-pip-version-check -r "$PROJECT_DIR/requirements-build.txt"
fi

export MACOSX_DEPLOYMENT_TARGET=11.0
"$BUILD_VENV/bin/pyinstaller" \
  --noconfirm \
  --clean \
  --onedir \
  --name SwitchSDUpdaterServer \
  --distpath "$BUILD_DIR/frozen" \
  --workpath "$BUILD_DIR/pyinstaller-work" \
  --specpath "$BUILD_DIR" \
  --add-data "$PROJECT_DIR/web:web" \
  "$PROJECT_DIR/server.py" >/dev/null

mkdir -p "$NEW_APP/Contents/MacOS" "$NEW_APP/Contents/Resources/web" "$NEW_APP/Contents/Resources/Server"
cp "$PROJECT_DIR/server.py" "$NEW_APP/Contents/Resources/server.py"
cp "$PROJECT_DIR/web/index.html" "$PROJECT_DIR/web/app.js" "$PROJECT_DIR/web/style.css" "$PROJECT_DIR/web/icon.png" "$NEW_APP/Contents/Resources/web/"
cp "$PROJECT_DIR/THIRD_PARTY_NOTICES.md" "$NEW_APP/Contents/Resources/THIRD_PARTY_NOTICES.md"
cp -R "$BUILD_DIR/frozen/SwitchSDUpdaterServer/." "$NEW_APP/Contents/Resources/Server/"

ICONSET="$BUILD_DIR/AppIcon.iconset"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  double=$((size * 2))
  sips -z "$size" "$size" "$PROJECT_DIR/assets/app-icon.png" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  sips -z "$double" "$double" "$PROJECT_DIR/assets/app-icon.png" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$NEW_APP/Contents/Resources/AppIcon.icns"

cat > "$NEW_APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleDisplayName</key><string>Switch SD Updater</string>
  <key>CFBundleExecutable</key><string>SwitchSDUpdater</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleIdentifier</key><string>com.switchsdupdater.app</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>Switch SD Updater</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0.0</string>
  <key>CFBundleVersion</key><string>100</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

cat > "$NEW_APP/Contents/MacOS/SwitchSDUpdater" <<'LAUNCHER'
#!/bin/bash
set -u

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
APP_RESOURCES="$(cd "$(dirname "$0")/../Resources" && pwd)"
LAUNCH_LOG="$HOME/Library/Logs/SwitchSDUpdaterLauncher.log"

for APP_PORT in {8765..8795}; do
  APP_URL="http://127.0.0.1:${APP_PORT}/"
  if /usr/bin/curl --silent --fail --max-time 1 "${APP_URL}api/health" 2>/dev/null | /usr/bin/grep --quiet '"app": "Switch SD Updater"'; then
    /usr/bin/open -a "Google Chrome" "$APP_URL" 2>/dev/null || /usr/bin/open -a "Microsoft Edge" "$APP_URL" 2>/dev/null || /usr/bin/open "$APP_URL"
    exit 0
  fi
done

PACKAGED_SERVER="$APP_RESOURCES/Server/SwitchSDUpdaterServer"
if [[ -x "$PACKAGED_SERVER" ]]; then
  mkdir -p "$(dirname "$LAUNCH_LOG")"
  exec "$PACKAGED_SERVER" >>"$LAUNCH_LOG" 2>&1
fi

PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  /usr/bin/osascript -e 'display alert "The app is incomplete" message "The bundled server is missing. Download Switch SD Updater again and try once more." as critical buttons {"OK"} default button "OK"'
  exit 1
fi
mkdir -p "$(dirname "$LAUNCH_LOG")"
exec "$PYTHON_BIN" "$APP_RESOURCES/server.py" >>"$LAUNCH_LOG" 2>&1
LAUNCHER

chmod +x "$NEW_APP/Contents/MacOS/SwitchSDUpdater"
plutil -lint "$NEW_APP/Contents/Info.plist"
codesign --force --deep --sign - "$NEW_APP" >/dev/null

if [[ -e "$APP_BUNDLE" ]]; then
  rm -rf "$APP_BUNDLE"
fi
mv "$NEW_APP" "$APP_BUNDLE"

echo "Built: $APP_BUNDLE"
