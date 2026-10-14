#!/bin/bash
# SOLUTION 2 - Art-Net : installe / met a jour artnet2dmx sur le Raspberry Pi depuis un Mac (SSH).
# artnet2dmx recoit l'Art-Net de Sweetlight et le sort sur l'Enttec Open DMX ET le D512S
# (meme univers). Le service redemarre tout seul a chaque demarrage du Pi.
# Prerequis : cle SSH (usb-tools/cle-ssh-pi.command -> alias "sweetlight-pi").
# Ensuite, choisir qui pilote le D512S :
#   ssh sweetlight-pi sudo d512s-mode.sh artnet        (Sweetlight en Art-Net, solution 2)
#   ssh sweetlight-pi sudo d512s-mode.sh virtualhere   (un Mac via VirtualHere, solution 1)
#
# Usage : ./installer-pi.command [hote_ssh]      (defaut : sweetlight-pi)

set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
PI="${1:-sweetlight-pi}"
SSH="ssh -o BatchMode=yes -o LogLevel=ERROR"
echo "== copie des sources vers $PI:~/artnet2dmx-src =="
tar cf - -C "$DIR/pi" . | $SSH "$PI" 'rm -rf ~/artnet2dmx-src && mkdir ~/artnet2dmx-src && tar xf - -C ~/artnet2dmx-src'
echo "== compilation + installation (sudo sur le Pi) =="
$SSH "$PI" 'cd ~/artnet2dmx-src && sudo ./install.sh' | grep -E "==|OK|Active|rror"
echo "== etat =="
$SSH "$PI" 'systemctl is-enabled artnet2dmx virtualhere; sudo d512s-mode.sh status'
echo "Moniteur web : http://$($SSH "$PI" 'hostname -I | cut -d" " -f1'):9090/"
