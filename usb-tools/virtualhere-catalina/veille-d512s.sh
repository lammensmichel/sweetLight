#!/bin/bash
# Chien de garde du D512S (vieux Mac) : garde le client VirtualHere vivant ET connecte au Pi, sans
# jamais "churner" la connexion. Lance par le LaunchAgent com.sweetlight.veille-d512s toutes les 60 s.
# Journal : usb-tools/logs/veille-d512s.log
#
# A chaque passage :
#   1. si le client VirtualHere n'est pas lance -> le lancer (c'etait la vraie faille : l'app GUI
#      sort apres avoir lance son worker, ce qui trompe le KeepAlive de launchd)
#   2. si le D512S est deja "In-use by you" -> ne rien faire (pas de cycle inutile sur le pilote)
#   3. sinon : (re)declarer le hub du Pi s'il manque, puis remettre le D512S en Auto-Use
PI="${PI_ADDR:-192.168.129.47}"
APP="/Applications/VirtualHere.app"
VH="$APP/Contents/MacOS/VirtualHere"
DEV="rpiWorker1.1113"
LOG="$(cd "$(dirname "$0")/.." && pwd)/logs/veille-d512s.log"
mkdir -p "$(dirname "$LOG")"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

[ -x "$VH" ] || { log "VirtualHere absent"; exit 0; }

# 1. client lance ?
if ! pgrep -x VirtualHere >/dev/null; then
  open -a "$APP"
  log "client VirtualHere relance (etait arrete)"
  sleep 6
fi

LIST="$($VH -t LIST 2>/dev/null)"
# 2. tout va bien -> stop.
echo "$LIST" | grep -q "In-use by you" && exit 0

# 3. (re)declarer le hub du Pi s'il n'apparait pas (Pi redemarre / coupure reseau), sans effet sinon.
if ! echo "$LIST" | grep -q "rpiWorker1\|$PI"; then
  $VH -t "MANUAL HUB ADD,$PI:7575" >/dev/null 2>&1
  log "hub du Pi (re)declare ($PI:7575)"
  sleep 4
  LIST="$($VH -t LIST 2>/dev/null)"
fi
# remettre l'Auto-Use si besoin : le D512S se reprend alors tout seul.
if echo "$LIST" | grep -q "D512S" && ! echo "$LIST" | grep "D512S" | grep -q "[*]"; then
  $VH -t "AUTO USE DEVICE,$DEV" >/dev/null 2>&1
  log "D512S remis en Auto-Use"
fi
