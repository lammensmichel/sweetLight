#!/bin/bash
# Installe artnet2dmx (Enttec + D512S) + service systemd (demarrage auto au boot) + regles udev
# + d512s-mode.sh. Depuis le Mac : usb-tools/artnet-pi/installer-pi.command (copie et lance ce script).
# A lancer sur le Raspberry Pi :   sudo ./install.sh
set -e

if [ "$(id -u)" -ne 0 ]; then echo "Lance avec sudo."; exit 1; fi
here="$(cd "$(dirname "$0")" && pwd)"

echo "== compilation =="
make -C "$here" clean all

echo "== copie du binaire =="
install -m 0755 "$here/artnet2dmx" /usr/local/bin/artnet2dmx
install -d /usr/local/share/artnet2dmx
[ -f "$here/README.md" ] && install -m 0644 "$here/README.md" /usr/local/share/artnet2dmx/README.md || true

echo "== script de bascule D512S (Art-Net / VirtualHere) =="
install -m 0755 "$here/d512s-mode.sh" /usr/local/sbin/d512s-mode.sh
install -d -o pi -g dialout /var/lib/artnet2dmx

echo "== regle udev (/dev/dmx0 + latency 1ms + acces USB D512S) =="
install -m 0644 "$here/99-artnet2dmx.rules" /etc/udev/rules.d/99-artnet2dmx.rules
udevadm control --reload-rules
udevadm trigger --subsystem-match=tty --subsystem-match=usb-serial --subsystem-match=usb || true
sleep 1

echo "== service systemd =="
install -m 0644 "$here/artnet2dmx.service" /etc/systemd/system/artnet2dmx.service
systemctl daemon-reload
systemctl enable artnet2dmx.service
systemctl restart artnet2dmx.service
sleep 1
systemctl --no-pager --full status artnet2dmx.service || true

echo
echo "OK. Le noeud demarrera automatiquement a chaque boot."
echo "Logs en direct :   journalctl -u artnet2dmx -f"
echo "Changer l'univers/fps :   sudoedit /etc/systemd/system/artnet2dmx.service  puis  sudo systemctl daemon-reload && sudo systemctl restart artnet2dmx"
