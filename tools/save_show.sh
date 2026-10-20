#!/usr/bin/env bash
# Sauvegarde TOUT ~/TheLightingController (shows + param.ini = reglages Sweetlight, dont la config
# MIDI) et les pages du pont APC40 (apc40_bridge/pages.json) dans ce repo, dossier TheLightingController/, puis fait un commit git. Permet de retrouver
# une version anterieure (git log / git checkout) et de tout recuperer sur un autre Mac (git clone).
#
# Appele automatiquement par generate_page.py AVANT de toucher a un show reel (donc aussi par
# install.sh). Peut se lancer a la main a tout moment : ./tools/save_show.sh ["message"]
# SAVE_SHOW_PUSH=1 ./tools/save_show.sh  -> pousse aussi le commit sur GitHub.
#
# Ne modifie jamais ~/TheLightingController (copie dans un seul sens : Sweetlight -> repo).

set -e

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# Le Mac recent est la reference : les shows y sont modifies puis recopies vers le vieux Mac
# (usb-tools/synchro-shows-vieux-mac.command). Sur le vieux Mac, ce fichier desactive la sauvegarde
# git (sinon son historique diverge de celui du Mac recent et "git pull" echoue).
if [ -e "$HOME/.sweetlight-pas-de-sauvegarde-git" ]; then
  echo "save_show : desactive sur ce Mac (~/.sweetlight-pas-de-sauvegarde-git) - rien a faire."
  exit 0
fi
SRC="$HOME/TheLightingController"
DEST="$REPO_DIR/TheLightingController"
MSG="${1:-Sauvegarde Sweetlight}"

if [ ! -d "$SRC" ]; then
  echo "save_show : $SRC absent, rien a sauvegarder."
  exit 0
fi

mkdir -p "$DEST"
# .git exclu : un show peut avoir son propre historique local (cf CLAUDE.md), on ne l'imbrique pas.
# Fichiers audio EXCLUS (droits d'auteur) : la musique des timelines vit dans <show>/Live/ sur les
# Macs mais ne doit JAMAIS entrer dans git. La synchro vieux Mac (rsync direct) la copie, elle.
rsync -a --delete --exclude '.git' --exclude '.DS_Store' \
  --exclude '*.wav' --exclude '*.mp3' --exclude '*.m4a' --exclude '*.aiff' --exclude '*.aif' --exclude '*.flac' --exclude '*.ogg' \
  "$SRC/" "$DEST/"

cd "$REPO_DIR"
# + les pages du pont APC40 (apc40_bridge/pages.json, reecrit par apc40_bridge/bridge.py)
PATHS="TheLightingController"
[ -f apc40_bridge/pages.json ] && PATHS="$PATHS apc40_bridge/pages.json"
git add -A -- $PATHS
if git diff --cached --quiet -- $PATHS; then
  echo "save_show : aucun changement depuis la derniere sauvegarde."
else
  git commit -q -m "$MSG ($(date '+%Y-%m-%d %H:%M'))" -- $PATHS
  echo "save_show : sauvegarde commitee ($(git rev-parse --short HEAD))."
fi

if [ "${SAVE_SHOW_PUSH:-0}" = "1" ]; then
  git push || echo "save_show : push impossible (reseau ?) - la sauvegarde reste dans le commit local."
fi
