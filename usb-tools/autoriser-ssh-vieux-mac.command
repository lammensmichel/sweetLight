#!/bin/bash
# A lancer SUR LE VIEUX MAC (double-clic depuis la cle USB) : permet au Mac recent (et a Claude,
# qui travaille dessus) de se connecter en SSH au vieux Mac, sans mot de passe, pour installer et
# verifier Sweetlight / VirtualHere / Art-Net a distance.
#   1. active "Session a distance" (serveur SSH de macOS)
#   2. autorise la cle publique du Mac recent (cles/mac-recent.pub, dans git)
#   3. affiche l'adresse a donner : ssh <utilisateur>@<adresse>
# Pour retirer l'acces : supprime la ligne "sweetlight-mac-recent" de ~/.ssh/authorized_keys et
# decoche Preferences Systeme > Partage > Session a distance.

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DIR/logs"
LOG="$DIR/logs/ssh-vieux-mac.log"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
fail() { log "ECHEC : $*"; read -r -p "Entree pour fermer..." _; exit 1; }

PUB="$DIR/cles/mac-recent.pub"
[ -s "$PUB" ] || PUB="$DIR/build/mac-recent.pub"
[ -s "$PUB" ] || fail "cle publique du Mac recent absente (usb-tools/cles/mac-recent.pub) : fais un git pull."

log "1. activation de la Session a distance (mot de passe administrateur demande)"
if sudo systemsetup -getremotelogin 2>/dev/null | grep -qi ": On"; then
  log "   deja active"
elif sudo systemsetup -setremotelogin on >>"$LOG" 2>&1; then
  log "   activee"
else
  # Catalina : systemsetup exige parfois l'acces complet au disque pour Terminal.
  log "   impossible en ligne de commande : dans la fenetre qui s'ouvre, coche 'Session a distance'"
  open "x-apple.systempreferences:com.apple.preferences.sharing?Services_RemoteLogin" 2>/dev/null \
    || open /System/Library/PreferencePanes/SharingPref.prefPane
  read -r -p "   Coche 'Session a distance' puis appuie sur Entree... " _
fi

log "2. autorisation de la cle du Mac recent"
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
touch "$HOME/.ssh/authorized_keys" && chmod 600 "$HOME/.ssh/authorized_keys"
KEY="$(awk '{print $1" "$2}' "$PUB")"
if grep -qF "$KEY" "$HOME/.ssh/authorized_keys"; then
  log "   deja autorisee"
else
  echo "$KEY sweetlight-mac-recent" >> "$HOME/.ssh/authorized_keys"
  log "   ajoutee"
fi

IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)"
log "3. OK. Donne ceci a Claude :  ssh $(whoami)@${IP:-<adresse introuvable>}"
log "   (Mac : $(sw_vers -productName) $(sw_vers -productVersion), $(sysctl -n hw.model))"
read -r -p "Entree pour fermer..." _
