#!/bin/bash
set -u
cd "$(dirname "$0")"

clear
echo "Switch SD Updater Web"
echo "====================="
echo

if ! command -v python3 >/dev/null 2>&1; then
  /usr/bin/osascript -e 'display alert "Python 3 mangler" message "Switch SD Updater Web trenger Python 3. Installer Python 3 og prøv igjen." as critical buttons {"OK"} default button "OK"'
  echo "FEIL: python3 ble ikke funnet."
  echo "Trykk Enter for å lukke."
  read -r
  exit 1
fi

echo "Python:"
python3 --version
echo
echo "Starter lokal web-app …"
echo

python3 server.py
status=$?

echo
echo "Appen stoppet med kode $status."
echo "Trykk Enter for å lukke terminalvinduet."
read -r
exit "$status"
