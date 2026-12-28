#!/bin/sh
# Donne au Raspberry Pi une deuxieme adresse en 2.x.x.x, pour dot2 et grandMA qui envoient l'Art-Net depuis 2.x.x.x.
# Regle : l'adresse normale, avec 2 a la place du premier nombre (192.168.8.192 -> 2.168.8.192).
# Tourne en service (artnet-ma.service) : revient a chaque allumage et suit les changements d'adresse du routeur.
#   artnet-ma.sh           boucle (service)
#   artnet-ma.sh une-fois  un seul passage
#   artnet-ma.sh retire    enleve les adresses ajoutees
cartes() { for d in /sys/class/net/*; do n=${d##*/}; case "$n" in eth*|en*|wl*) echo "$n" ;; esac; done; }
adr()    { ip -4 -o addr show dev "$1" 2>/dev/null | awk '{print $4}'; }
passage() {
  for c in $(cartes); do
    src=$(adr "$c" | grep -vE '^(2|127|169\.254)\.' | head -1 | cut -d/ -f1)
    voulu=""; [ -n "$src" ] && voulu="2.${src#*.}/8"
    for a in $(adr "$c" | grep -E '^2\.[0-9.]*/8$'); do            # ancienne adresse, le routeur en a donne une autre
      [ -n "$voulu" ] && [ "$a" != "$voulu" ] && ip addr del "$a" dev "$c" && echo "$c : $a retiree"
    done
    if [ -n "$voulu" ] && ! adr "$c" | grep -qxF "$voulu"; then
      ip addr add "$voulu" dev "$c" && echo "$c : $voulu ajoutee (dot2 / grandMA)"
    fi
  done
}
case "${1:-}" in
  une-fois) passage ;;
  retire) for c in $(cartes); do for a in $(adr "$c" | grep -E '^2\.[0-9.]*/8$'); do ip addr del "$a" dev "$c"; done; done ;;
  *) while :; do passage; sleep 5; done ;;
esac
