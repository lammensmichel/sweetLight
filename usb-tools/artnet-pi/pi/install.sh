#!/bin/bash
# Installe tout : outils, artnet2dmx (Enttec + D512S), regles udev, d512s-mode.sh, et deux services qui
# demarrent a chaque allumage : artnet2dmx (Art-Net -> DMX) et artnet-ma (adresse en 2.x pour dot2 / grandMA). Depuis le Mac : usb-tools/artnet-pi/installer-pi.command (copie et lance ce script).
# A lancer sur le Raspberry Pi :   sudo ./install.sh
set -e

if [ "$(id -u)" -ne 0 ]; then echo "Lance avec sudo."; exit 1; fi
here="$(cd "$(dirname "$0")" && pwd)"
# utilisateur du service : celui qui lance sudo (pi par defaut)
RUN_USER="${SUDO_USER:-pi}"; [ "$RUN_USER" = root ] && RUN_USER=pi
id "$RUN_USER" >/dev/null 2>&1 || { echo "Utilisateur $RUN_USER introuvable : lance sudo depuis ton compte normal."; exit 1; }

echo "== outils =="
manque=""
for p in gcc make libftdi1-dev libusb-1.0-0-dev; do dpkg -s "$p" >/dev/null 2>&1 || manque="$manque $p"; done
if [ -n "$manque" ]; then apt-get update && apt-get install -y --no-install-recommends libc6-dev $manque; else echo "deja la"; fi

echo "== compilation =="
make -C "$here" clean all

echo "== copie du binaire =="
install -m 0755 "$here/artnet2dmx" /usr/local/bin/artnet2dmx
install -d /usr/local/share/artnet2dmx
[ -f "$here/README.md" ] && install -m 0644 "$here/README.md" /usr/local/share/artnet2dmx/README.md || true

echo "== script de bascule D512S (Art-Net / VirtualHere) =="
install -m 0755 "$here/d512s-mode.sh" /usr/local/sbin/d512s-mode.sh
install -d -o "$RUN_USER" -g dialout /var/lib/artnet2dmx

echo "== adresse en 2.x pour dot2 / grandMA =="
install -m 0755 "$here/artnet-ma.sh" /usr/local/bin/artnet-ma.sh
install -m 0644 "$here/artnet-ma.service" /etc/systemd/system/artnet-ma.service

echo "== regle udev (/dev/dmx0 + latency 1ms + acces USB D512S) =="
install -m 0644 "$here/99-artnet2dmx.rules" /etc/udev/rules.d/99-artnet2dmx.rules
udevadm control --reload-rules
udevadm trigger --subsystem-match=tty --subsystem-match=usb-serial --subsystem-match=usb || true
sleep 1

echo "== service systemd =="
sed "s/^User=pi$/User=$RUN_USER/" "$here/artnet2dmx.service" > /etc/systemd/system/artnet2dmx.service
systemctl daemon-reload
systemctl enable artnet2dmx.service artnet-ma.service
systemctl restart artnet2dmx.service artnet-ma.service
sleep 1
systemctl --no-pager --full status artnet2dmx.service artnet-ma.service || true

echo
echo "OK. Tout redemarrera automatiquement a chaque allumage."
echo "Adresses du Pi :     $(ip -4 -o addr show scope global | awk '$2 ~ /^(eth|en|wl)/ {print $4}' | cut -d/ -f1 | tr '\n' ' ')"
echo "Page web :           http://<adresse-du-pi>:9090"
echo "Pas de dot2 / grandMA ?   sudo systemctl disable --now artnet-ma"
echo "Logs en direct :   journalctl -u artnet2dmx -f"
echo "Changer l'univers/fps :   sudoedit /etc/systemd/system/artnet2dmx.service  puis  sudo systemctl daemon-reload && sudo systemctl restart artnet2dmx"
