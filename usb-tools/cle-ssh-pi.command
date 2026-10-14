#!/bin/bash
# Installe une cle SSH de ce Mac sur le Raspberry Pi : ensuite "ssh sweetlight-pi" (et les scripts
# d'installation du Pi) se connectent sans mot de passe. A lancer une fois par Mac (recent et vieux).
# Le mot de passe du Pi est demande UNE fois (par defaut : raspberry).
#
# Usage : ./cle-ssh-pi.command [adresse_du_pi] [utilisateur]     (defaut : recherche auto, pi)

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DIR/logs"
LOG="$DIR/logs/cle-ssh.log"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
fail() { log "ECHEC : $*"; read -r -p "Entree pour fermer..." _; exit 1; }

PI_USER="${2:-pi}"
PI="${1:-}"
if [ -z "$PI" ]; then
  log "recherche du Raspberry Pi sur le reseau..."
  ping -c1 -t2 raspberrypi.local >/dev/null 2>&1 && PI="raspberrypi.local"
  # Adresses materielles Raspberry Pi (b8:27:eb, dc:a6:32, e4:5f:01, d8:3a:dd, 2c:cf:67, 28:cd:c1)
  [ -z "$PI" ] && PI="$(arp -a | grep -iE 'b8:27:eb|dc:a6:32|e4:5f:01|d8:3a:dd|2c:cf:67|28:cd:c1' | head -1 | sed -E 's/.*\(([0-9.]+)\).*/\1/')"
  [ -n "$PI" ] || fail "Raspberry Pi introuvable : passe son adresse en argument (./cle-ssh-pi.command 192.168.x.y)"
fi
log "Raspberry Pi : $PI_USER@$PI"

KEY="$HOME/.ssh/id_ed25519"
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
[ -f "$KEY" ] || { ssh-keygen -t ed25519 -N "" -f "$KEY" -C "$(whoami)@$(hostname -s) sweetlight" >>"$LOG" 2>&1 && log "cle creee : $KEY"; }

if ssh -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new -i "$KEY" "$PI_USER@$PI" true 2>/dev/null; then
  log "la cle est deja autorisee sur le Pi"
else
  log "autorisation de la cle sur le Pi : tape le mot de passe du Pi quand il est demande"
  # ssh-copy-id n'existe pas sur les vieux macOS : equivalent manuel.
  ssh -o StrictHostKeyChecking=accept-new "$PI_USER@$PI" \
    'mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys' < "$KEY.pub" \
    || fail "connexion au Pi refusee (mauvais mot de passe ?)"
fi

# Raccourci "sweetlight-pi" dans ~/.ssh/config (remplace l'ancien s'il existe).
CFG="$HOME/.ssh/config"; touch "$CFG"; chmod 600 "$CFG"
awk 'BEGIN{skip=0} /^# >>> sweetlight-pi/{skip=1} !skip{print} /^# <<< sweetlight-pi/{skip=0}' "$CFG" > "$CFG.tmp" && mv "$CFG.tmp" "$CFG"
cat >> "$CFG" <<EOF
# >>> sweetlight-pi (usb-tools/cle-ssh-pi.command)
Host sweetlight-pi
    HostName $PI
    User $PI_USER
    IdentityFile $KEY
    StrictHostKeyChecking accept-new
# <<< sweetlight-pi
EOF

ssh -o BatchMode=yes -o ConnectTimeout=5 sweetlight-pi 'echo "connexion OK : $(hostname), $(uname -m)"' 2>&1 | tee -a "$LOG" | grep -q "connexion OK" \
  || fail "la connexion sans mot de passe ne marche pas"
log "OK : 'ssh sweetlight-pi' se connecte sans mot de passe."
[ -t 0 ] && read -r -p "Entree pour fermer..." _
exit 0
