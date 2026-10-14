#!/bin/bash
# Installe artnet2dmx + service systemd (demarrage auto au boot) + regle udev.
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

echo "== regle udev (/dev/dmx0 + latency 1ms) =="
install -m 0644 "$here/99-artnet2dmx.rules" /etc/udev/rules.d/99-artnet2dmx.rules
udevadm control --reload-rules
udevadm trigger --subsystem-match=tty --subsystem-match=usb-serial || true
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
