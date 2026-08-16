#!/bin/bash
set -u
cd "$(dirname "$0")"

clear
echo "Switch SD Updater"
echo "================="
echo

if ! command -v python3 >/dev/null 2>&1; then
  /usr/bin/osascript -e 'display alert "Python 3 is missing" message "Switch SD Updater requires Python 3. Install Python 3 and try again." as critical buttons {"OK"} default button "OK"'
  echo "ERROR: python3 was not found."
  echo "Press Enter to close."
  read -r
  exit 1
fi

echo "Python:"
python3 --version
echo
echo "Starting the local app…"
echo

python3 server.py
status=$?

echo
echo "The app stopped with status $status."
echo "Press Enter to close this Terminal window."
read -r
exit "$status"
