Switch SD Updater Web 2.0
=========================

En lokal web-app for macOS som oppdaterer filer på Nintendo Switch-SD-kort
uten å bruke Finder til selve kopieringen.

START
1. Pakk ut ZIP-filen.
2. Dobbeltklikk "Start Switch SD Updater.command".
3. Et Terminal-vindu blir stående åpent med serverstatus.
4. Nettleseren åpnes automatisk på http://127.0.0.1:8765/

Hvis macOS blokkerer .command-filen første gang:
- Ctrl-klikk / høyreklikk filen
- Velg Åpne
- Bekreft Åpne

KREVER
- Python 3
- Ingen pip-pakker, Homebrew-biblioteker eller andre avhengigheter.

FUNKSJONER
- Atmosphère fra valgfri GitHub-repository
- Hekate fra valgfri GitHub-repository
- Liste over GitHub Releases
- Valg av ZIP asset for releasen
- Dra-og-slipp / filvelger for egen ZIP
- Automatisk liste over skrivbare volumer under /Volumes
- Live progresjon og detaljert logg i nettleseren
- Synlig Terminal-vindu mens lokalserveren kjører
- Backup av filer som overskrives
- ZIP path traversal- og symlink-kontroll
- Kopiering uten macOS extended attributes/resource forks
- Rydding av ._* og .DS_Store i mapper som faktisk berøres
- fusee.bin fra samme valgte Atmosphère-release
- Valgfri oppdatering av payload.bin fra Hekate-pakken

BACKUP
~/Documents/Switch SD Updater Backups/

LOGG
~/Library/Logs/SwitchSDUpdaterWeb.log

SIKKERHET / NETTVERK
Webserveren lytter bare på 127.0.0.1. Den er altså ikke tilgjengelig for andre
maskiner på nettverket. Nettverk brukes bare når du henter GitHub releases
eller laster ned valgte GitHub-assets.

MERK
Appen inneholder ikke funksjon for nedlasting/installasjon av sigpatches.
Lokal ZIP er ment for lovlige homebrew-/SD-pakker du selv velger.
