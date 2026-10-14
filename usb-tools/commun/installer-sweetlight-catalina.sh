#!/bin/bash
# Installe Sweetlight V9 (version Intel) sur le vieux Mac (macOS 10.15) avec le correctif Catalina.
# Appele par virtualhere-catalina/installer.command et efk-proxy/installer-mac.command.
#   1. sauvegarde un /Applications/SweetLight existant (~/SweetLight-sauvegarde-<date>)
#   2. copie Sweetlight depuis build/SweetLight_Mac.dmg
#   3. remplace efk_usb.dylib par la version corrigee (ou par celle passee en argument : efk-proxy)
#      et ajoute iokit_compat.dylib
#   4. re-signe l'app localement (signature "ad hoc", sans "hardened runtime") : sinon macOS refuse
#      de charger une bibliotheque modifiee dans Sweetlight
# Ne touche pas aux shows (~/TheLightingController).
#
# Usage : installer-sweetlight-catalina.sh <journal> [efk_usb.dylib a installer]

set -eu
DIR="$(cd "$(dirname "$0")/.." && pwd)"
LOG="${1:?journal}"
USB_LIB="${2:-$DIR/build/efk_usb.dylib}"
DEST="/Applications/SweetLight"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
die() { log "ECHEC : $*"; exit 1; }

for f in "$DIR/build/SweetLight_Mac.dmg" "$DIR/build/iokit_compat.dylib" "$USB_LIB"; do
  [ -f "$f" ] || die "fichier manquant : $f (lance d'abord preparer-cle-usb.command sur le Mac recent)"
done
pgrep -f "TheLightingController" >/dev/null && die "Sweetlight est ouvert : ferme-le puis relance."

# /Applications est modifiable par un administrateur sans sudo ; sinon on demande le mot de passe.
SUDO=""
[ -w /Applications ] || SUDO="sudo"

if [ -d "$DEST" ]; then
  BK="$HOME/SweetLight-sauvegarde-$(date +%Y%m%d-%H%M%S)"
  log "sauvegarde de l'installation existante -> $BK"
  cp -R "$DEST" "$BK" || die "sauvegarde impossible"
fi

log "copie de Sweetlight (Intel) dans $DEST"
MNT="$(hdiutil attach -nobrowse -readonly -noautoopen "$DIR/build/SweetLight_Mac.dmg" | grep -o '/Volumes/.*' | head -1)"
[ -n "$MNT" ] && [ -d "$MNT/SweetLight" ] || die "image Sweetlight illisible"
$SUDO mkdir -p "$DEST"
$SUDO cp -R "$MNT/SweetLight/." "$DEST/" || { hdiutil detach "$MNT" -quiet; die "copie de Sweetlight"; }
hdiutil detach "$MNT" -quiet

log "correctif Catalina : efk_usb.dylib ($(basename "$(dirname "$USB_LIB")")) + iokit_compat.dylib"
$SUDO cp -f "$USB_LIB" "$DEST/efk_usb.dylib"
$SUDO cp -f "$DIR/build/iokit_compat.dylib" "$DEST/iokit_compat.dylib"

log "re-signature locale de Sweetlight (autorise la bibliotheque modifiee)"
$SUDO xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || true
$SUDO codesign -f -s - "$DEST/efk_usb.dylib" "$DEST/iokit_compat.dylib" >>"$LOG" 2>&1 || die "signature des bibliotheques"
$SUDO codesign -f --deep -s - "$DEST/TheLightingController.app" >>"$LOG" 2>&1 || die "signature de l'app"
codesign -dv "$DEST/TheLightingController.app" 2>&1 | grep -q "flags=0x2(adhoc)" \
  || log "attention : signature inattendue (voir 'codesign -dv' dans le journal)"
codesign -dv "$DEST/TheLightingController.app" >>"$LOG" 2>&1 || true
log "Sweetlight installe dans $DEST"
