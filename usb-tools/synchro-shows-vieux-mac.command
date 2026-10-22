#!/bin/bash
# A lancer sur le Mac RECENT : recopie tes shows Sweetlight (pages, boutons, scenes, images,
# fixtures...) vers le vieux Mac, par SSH. A relancer apres chaque modification faite sur le Mac
# recent.
#   1. verifie que Sweetlight est ferme sur le vieux Mac (--quitter : le ferme proprement)
#   2. sauvegarde ~/TheLightingController du vieux Mac (~/TheLightingController-sauvegarde-<date>.tgz)
#   3. copie ~/TheLightingController/LightShows a l'identique (shows en trop sur le vieux Mac retires,
#      ils restent dans la sauvegarde) + les images du depot (assets/)
#   4. corrige les chemins : les boutons pointent vers /Users/<toi>/workspace/sweetLight/assets/...
#      du Mac recent -> remplaces par les chemins du vieux Mac
#   5. ouvre le meme show qu'ici (PROJECT de param.ini) ; le reste de param.ini du vieux Mac
#      (MIDI, reseau) n'est pas touche
#   6. liste les images introuvables, s'il en reste
#
# Usage : ./synchro-shows-vieux-mac.command [utilisateur@adresse] [--quitter]
# (defaut : light-mimi@192.168.129.27 ; acces SSH : autoriser-ssh-vieux-mac.command)

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$DIR/.." && pwd)"
mkdir -p "$DIR/logs"
LOG="$DIR/logs/synchro-shows.log"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
fail() { log "ECHEC : $*"; [ -t 0 ] && read -r -p "Entree pour fermer..." _; exit 1; }

DEST="light-mimi@192.168.129.27"; QUIT=""
for a in "$@"; do case "$a" in --quitter) QUIT=1 ;; *) DEST="$a" ;; esac; done
SSH="ssh -o BatchMode=yes -o ConnectTimeout=8 -o LogLevel=ERROR"
SRC="$HOME/TheLightingController"

log "===== synchro des shows -> $DEST ====="
[ -d "$SRC/LightShows" ] || fail "$SRC/LightShows introuvable"
pgrep -f "TheLightingController.app" >/dev/null \
  && log "attention : Sweetlight est ouvert ICI - ce qui n'est pas encore enregistre ne sera pas copie"

R_HOME="$($SSH "$DEST" 'echo $HOME' 2>/dev/null)" || fail "connexion SSH a $DEST impossible (lance autoriser-ssh-vieux-mac.command sur le vieux Mac)"
R_REPO="$($SSH "$DEST" 'for d in ~/workspace/sweetLight ~/sweetLight; do [ -d "$d" ] && { echo "$d"; break; }; done')"
[ -n "$R_REPO" ] || R_REPO="$R_HOME/workspace/sweetLight"
log "vieux Mac : home $R_HOME, depot $R_REPO"

if $SSH "$DEST" 'pgrep -f TheLightingController.app >/dev/null'; then
  [ -n "$QUIT" ] || fail "Sweetlight est ouvert sur le vieux Mac : ferme-le (il reecrit ses fichiers en quittant), ou relance avec --quitter"
  log "fermeture de Sweetlight sur le vieux Mac"
  # 1) fermeture normale ; 2) sinon arret du processus (macOS peut bloquer la demande de fermeture
  # envoyee par SSH) : sans risque ici, le show du vieux Mac est de toute facon remplace par la copie.
  $SSH "$DEST" '(osascript -e "quit app \"TheLightingController\"" >/dev/null 2>&1 &) ; for i in $(seq 1 10); do pgrep -f TheLightingController.app >/dev/null || exit 0; sleep 1; done
    pkill -TERM -f TheLightingController.app; for i in $(seq 1 10); do pgrep -f TheLightingController.app >/dev/null || exit 0; sleep 1; done
    pkill -KILL -f TheLightingController.app; sleep 1; ! pgrep -f TheLightingController.app >/dev/null' \
    || fail "Sweetlight ne se ferme pas sur le vieux Mac"
  RELANCER=1
fi

BK="TheLightingController-sauvegarde-$(date +%Y%m%d-%H%M%S).tgz"
log "sauvegarde du vieux Mac -> ~/$BK"
$SSH "$DEST" "[ -d ~/TheLightingController ] && tar czf ~/$BK -C ~ TheLightingController || true" || fail "sauvegarde sur le vieux Mac"

log "copie des shows"
$SSH "$DEST" 'mkdir -p ~/TheLightingController/LightShows'
rsync -a --delete --exclude '.git' --exclude '.DS_Store' -e "$SSH" "$SRC/LightShows/" "$DEST:TheLightingController/LightShows/" >>"$LOG" 2>&1 \
  || fail "copie des shows (rsync)"
log "copie des images du depot (assets/)"
$SSH "$DEST" "mkdir -p '$R_REPO'"
rsync -a --exclude '.DS_Store' -e "$SSH" "$REPO/assets/" "$DEST:$R_REPO/assets/" >>"$LOG" 2>&1 || fail "copie des images"
log "copie des images de la vue 2D (tools/gen_2dview.py) dans la bibliotheque Sweetlight"
PICS="/Applications/SweetLight/TheLightingController/2dview_fixtures_pictures/Generaliste"
$SSH "$DEST" "mkdir -p '$PICS'" && rsync -a --delete --include '*.png' --exclude '*' -e "$SSH" "$REPO/assets/2dview/" "$DEST:$PICS/" >>"$LOG" 2>&1 \
  || fail "copie des images de la vue 2D"

log "correction des chemins ($REPO -> $R_REPO, $HOME -> $R_HOME)"
$SSH "$DEST" "cd ~/TheLightingController/LightShows && grep -rlI -e '$HOME/' . 2>/dev/null | while IFS= read -r f; do
    sed -i '' -e 's#$REPO/#$R_REPO/#g' -e 's#$HOME/#$R_HOME/#g' \"\$f\"; done" || fail "correction des chemins"

PROJ="$(sed -n 's/^PROJECT *= *//p' "$SRC/param.ini" | tr -d '\r')"
if [ -n "$PROJ" ]; then
  log "show ouvert au demarrage : $PROJ"
  $SSH "$DEST" "P=~/TheLightingController/param.ini; [ -f \"\$P\" ] || printf '[Other]\n' > \"\$P\";
    if grep -q '^PROJECT *=' \"\$P\"; then sed -i '' 's#^PROJECT *=.*#PROJECT = $PROJ#' \"\$P\"; else sed -i '' 's#^\[Other\]#[Other]\\
PROJECT = $PROJ#' \"\$P\"; fi"
fi

MISSING="$($SSH "$DEST" 'cd ~/TheLightingController/LightShows && grep -rhoI --include=live.ini "^imgpath = .*" . | sed "s/^imgpath = //" | sort -u | while IFS= read -r p; do [ -e "$p" ] || echo "$p"; done')"
if [ -n "$MISSING" ]; then
  log "images introuvables sur le vieux Mac :"; echo "$MISSING" | tee -a "$LOG"
else
  log "toutes les images des boutons sont trouvees"
fi
[ -n "${RELANCER:-}" ] && $SSH "$DEST" 'open -a /Applications/SweetLight/TheLightingController.app' && log "Sweetlight relance sur le vieux Mac"
log "OK : shows synchronises sur $DEST (sauvegarde : ~/$BK)"
