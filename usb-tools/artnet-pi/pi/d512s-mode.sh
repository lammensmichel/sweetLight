#!/bin/bash
# Bascule le boitier D512S (branche sur ce Raspberry Pi) entre :
#   artnet       -> pilote par artnet2dmx (Sweetlight envoie de l'Art-Net, solution 2) ;
#                   VirtualHere ne le partage plus (IgnoredDevices)
#   virtualhere  -> partage par VirtualHere (un Mac l'utilise comme s'il y etait branche, solution 1) ;
#                   artnet2dmx le lache
#   status       -> affiche le mode actuel
# L'Enttec Open DMX n'est pas concerne (il reste toujours a artnet2dmx).
# Usage : sudo d512s-mode.sh artnet|virtualhere|status

set -eu
CFG=/usr/local/etc/virtualhere/config.ini
OFF=/var/lib/artnet2dmx/state.d512s-off
ID=1069:1044

mode() { if [ -e "$OFF" ]; then echo virtualhere; else echo artnet; fi; }
ignored() { grep -q "^IgnoredDevices=.*$ID" "$CFG"; }

case "${1:-status}" in
  status)
    echo "D512S : mode $(mode) (VirtualHere l'ignore : $(ignored && echo oui || echo non))"
    journalctl -u artnet2dmx -n 50 --no-pager 2>/dev/null | grep -i d512s | tail -2
    ;;
  artnet)
    [ "$(id -u)" -eq 0 ] || { echo "lance avec sudo"; exit 1; }
    systemctl stop virtualhere
    if ! ignored; then
      if grep -q "^IgnoredDevices=" "$CFG"; then sed -i "s/^IgnoredDevices=\(.*\)/IgnoredDevices=\1,$ID/" "$CFG"
      else echo "IgnoredDevices=$ID" >> "$CFG"; fi
    fi
    rm -f "$OFF"
    systemctl start virtualhere
    echo "D512S -> Art-Net (artnet2dmx le reprend dans quelques secondes)"
    ;;
  virtualhere)
    [ "$(id -u)" -eq 0 ] || { echo "lance avec sudo"; exit 1; }
    touch "$OFF"; chown --reference=/var/lib/artnet2dmx "$OFF" 2>/dev/null || true
    sleep 2                                   # artnet2dmx lache le D512S
    systemctl stop virtualhere
    sed -i -e "s/,$ID//g" -e "s/=$ID,/=/" -e "s/^IgnoredDevices=$ID$/IgnoredDevices=/" "$CFG"
    systemctl start virtualhere
    echo "D512S -> VirtualHere (le Mac en 'Auto-Use' le reprend tout seul)"
    ;;
  *) echo "usage : sudo $0 artnet|virtualhere|status"; exit 2 ;;
esac
