#!/bin/bash
# Chien de garde du D512S (vieux Mac) : garde la connexion VirtualHere au Pi sans jamais la "churner".
# Toutes les 60 s :
#   - si le hub du Pi n'est pas dans la liste (Pi redemarre, coupure reseau), le re-ajoute (sinon rien)
#   - si le D512S n'est pas "Auto-Use", le remet en Auto-Use
# Ne fait RIEN tant que le D512S est deja "In-use" : pas de deconnexion/reconnexion inutile (ce sont
# ces cycles repetes qui stressent le pilote vhhcd et peuvent faire planter le Mac).
# Installe comme LaunchAgent par demarrage-auto-vieux-mac.command. Journal : logs/veille-d512s.log
PI="${PI_ADDR:-192.168.129.47}"
VH="/Applications/VirtualHere.app/Contents/MacOS/VirtualHere"
DEV="rpiWorker1.1113"
LOG="$(cd "$(dirname "$0")/.." && pwd)/logs/veille-d512s.log"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

[ -x "$VH" ] || { log "VirtualHere absent"; exit 0; }
LIST="$($VH -t LIST 2>/dev/null)"
# Tout va bien : le D512S est utilise par ce Mac -> ne rien faire.
echo "$LIST" | grep -q "In-use by you" && exit 0

# Le hub du Pi n'apparait pas : le (re)declarer (sans effet s'il est deja la).
if ! echo "$LIST" | grep -q "rpiWorker1\|$PI"; then
  $VH -t "MANUAL HUB ADD,$PI:7575" >/dev/null 2>&1
  log "hub du Pi re-ajoute ($PI:7575)"
  sleep 4
fi
# S'assurer que le D512S est en Auto-Use (il se reprend alors tout seul).
LIST="$($VH -t LIST 2>/dev/null)"
if echo "$LIST" | grep -q "D512S"; then
  echo "$LIST" | grep "D512S" | grep -q "[*]" || { $VH -t "AUTO USE DEVICE,$DEV" >/dev/null 2>&1; log "D512S remis en Auto-Use"; }
fi
