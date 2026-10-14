#!/bin/bash
# SOLUTION 1 - VirtualHere : le boitier D512S branche sur le Raspberry Pi apparait sur le vieux Mac
# comme s'il y etait branche en USB. A lancer SUR LE VIEUX MAC (double-clic), depuis la cle USB.
#
#   - installe Sweetlight Intel + correctif Catalina (commun/installer-sweetlight-catalina.sh)
#   - installe le client VirtualHere 5.4.5 (derniere version Intel compatible Catalina) et le lance
#     a chaque ouverture de session
#   - ouvre les Preferences Securite : macOS demande d'autoriser l'extension systeme de VirtualHere
#     ("Logiciel systeme de VirtualHere Pty. Ltd. bloque" -> Autoriser), puis de redemarrer
#
# Journal : usb-tools/logs/virtualhere.log

set -u
DIR="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$DIR/logs"
LOG="$DIR/logs/virtualhere.log"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
fail() { log "ECHEC : $*"; echo; echo "Journal complet : $LOG"; read -r -p "Entree pour fermer..." _; exit 1; }

log "===== Solution 1 : VirtualHere ($(sw_vers -productVersion)) ====="
[ -f "$DIR/build/VirtualHere.dmg" ] || fail "build/VirtualHere.dmg absent : lance d'abord preparer-cle-usb.command sur le Mac recent."

bash "$DIR/commun/installer-sweetlight-catalina.sh" "$LOG" || fail "installation de Sweetlight (voir ci-dessus)"

log "installation du client VirtualHere 5.4.5"
pkill -x VirtualHere 2>/dev/null; sleep 1
MNT="$(hdiutil attach -nobrowse -readonly -noautoopen "$DIR/build/VirtualHere.dmg" | grep -o '/Volumes/.*' | head -1)"
[ -n "$MNT" ] || fail "image VirtualHere illisible"
rm -rf /Applications/VirtualHere.app 2>/dev/null || sudo rm -rf /Applications/VirtualHere.app
cp -R "$MNT/VirtualHere.app" /Applications/ 2>/dev/null || sudo cp -R "$MNT/VirtualHere.app" /Applications/ || { hdiutil detach "$MNT" -quiet; fail "copie de VirtualHere.app"; }
hdiutil detach "$MNT" -quiet
xattr -dr com.apple.quarantine /Applications/VirtualHere.app 2>/dev/null || true

if ! osascript -e 'tell application "System Events" to get the name of every login item' 2>/dev/null | grep -q "VirtualHere"; then
  osascript -e 'tell application "System Events" to make login item at end with properties {path:"/Applications/VirtualHere.app", hidden:false}' >/dev/null 2>&1 \
    && log "VirtualHere se lancera a chaque ouverture de session" \
    || log "ajout aux elements de connexion refuse : Preferences Systeme > Utilisateurs > Ouverture"
fi

open -a /Applications/VirtualHere.app
# Adresse du Pi en dur : apres un redemarrage du Pi, la recherche automatique (Bonjour) peut ne
# pas le retrouver ; avec l'adresse, VirtualHere se reconnecte tout seul (verifie le 2026-10-14).
sleep 5
/Applications/VirtualHere.app/Contents/MacOS/VirtualHere -t "MANUAL HUB ADD,${PI_ADDR:-192.168.129.47}:7575" >/dev/null 2>&1 \
  && log "serveur VirtualHere du Pi ajoute : ${PI_ADDR:-192.168.129.47}:7575"
open "x-apple.systempreferences:com.apple.preference.security?General"
log "VirtualHere lance. A FAIRE MAINTENANT :"
log "  1. Preferences Securite (ouvertes) : si un message 'logiciel systeme ... bloque' apparait,"
log "     clique sur le cadenas puis 'Autoriser', et redemarre le Mac."
log "  2. Dans VirtualHere : le hub du Raspberry Pi apparait ; clic droit sur le boitier D512S >"
log "     'Auto-Use Device' (il sera repris automatiquement a chaque demarrage)."
log "  3. Ouvre Sweetlight : le D512S doit apparaitre dans les interfaces."
log "  Le D512S ne peut etre utilise que par UN Mac a la fois (deconnecte-le du Mac recent)."
read -r -p "Entree pour fermer..." _
