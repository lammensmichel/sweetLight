#!/bin/bash
# Chien de garde du D512S (vieux Mac) : garde le client VirtualHere VIVANT, rien de plus.
# Lance par le LaunchAgent com.sweetlight.veille-d512s toutes les 60 s et a l'ouverture de session.
#
# VirtualHere memorise tout seul (dans ~/Library/Preferences/vhui Preferences) :
#   - le hub du Pi (ManualHubs=192.168.129.47:7575)
#   - l'Auto-Use du D512S  -> il se reconnecte seul des que le client tourne et que le Pi est la
# Donc ce script ne touche NI au hub NI a l'Auto-Use : les re-declarer en boucle creait des
# connexions en double et stressait le pilote. Il se contente de relancer le client s'il est tombe.
# Journal : usb-tools/logs/veille-d512s.log
APP="/Applications/VirtualHere.app"
LOG="$(cd "$(dirname "$0")/.." && pwd)/logs/veille-d512s.log"
mkdir -p "$(dirname "$LOG")"

[ -d "$APP" ] || exit 0
if ! pgrep -x VirtualHere >/dev/null; then
  open -a "$APP"
  echo "$(date '+%Y-%m-%d %H:%M:%S') client VirtualHere relance (etait arrete)" >> "$LOG"
fi
