#!/bin/bash
# Lance (ou relance) le pont APC40 <-> Sweetlight. C'est le SEUL fichier a executer :
# double-clic dans le Finder, ou ./start.command dans un terminal.
#   - prepare Python : environnement dedie apc40_bridge/.venv avec python-rtmidi ; si le Mac n'a pas
#     de python3, l'installe (Homebrew s'il est la, sinon outils de developpement Apple)
#   - installe / met a jour le service macOS (LaunchAgent com.sweetlight.apc40bridge) : le pont
#     demarre a chaque ouverture de session et se relance tout seul s'il plante
#   - verifie que l'interface repond puis l'ouvre dans le navigateur (sauf avec --no-open)
#   - en cas de souci : explique le probleme et affiche la fin du journal
# Journal complet (demarrage, APC40 branche/debranche, actions de l'interface, erreurs avec leur
# trace) : apc40_bridge/logs/bridge.log
# Autre port que 8090 : APC40_BRIDGE_PORT=4444 ./start.command

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$DIR/logs"
LOG="$LOG_DIR/bridge.log"
PORT="${APC40_BRIDGE_PORT:-8090}"
LABEL="com.sweetlight.apc40bridge"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
mkdir -p "$LOG_DIR" "$HOME/Library/LaunchAgents"

# Rotation du journal au-dela de 5 Mo (on garde l'ancien en bridge.log.1).
if [ -f "$LOG" ] && [ "$(stat -f%z "$LOG")" -gt 5000000 ]; then mv -f "$LOG" "$LOG.1"; fi

say()  { echo "$(date '+%Y-%m-%d %H:%M:%S') START   $*" | tee -a "$LOG"; }
fail() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') ERROR   start.command : $*" | tee -a "$LOG"
  echo; echo "--- fin du journal ($LOG) ---"; tail -n 30 "$LOG"
  [ -t 0 ] && read -r -p "Appuie sur Entree pour fermer..." _
  exit 1
}

say "===== start.command ====="
# ---------- Python : trouve (ou installe) python3, puis un environnement dedie apc40_bridge/.venv ----------
# Double-clic depuis le Finder = PATH minimal : on ajoute les emplacements usuels.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
VENV="$DIR/.venv"

py_ok() { [ -x "$1" ] && "$1" -c "import sys, venv; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; }
find_python() {
  for c in /opt/homebrew/bin/python3 /usr/local/bin/python3; do py_ok "$c" && { echo "$c"; return 0; }; done
  # /usr/bin/python3 n'est qu'un raccourci si les outils Xcode ne sont pas installes (il ouvrirait
  # une fenetre) : on ne l'essaie que s'ils sont la.
  xcode-select -p >/dev/null 2>&1 && py_ok /usr/bin/python3 && { echo /usr/bin/python3; return 0; }
  c="$(command -v python3 2>/dev/null)" && py_ok "$c" && { echo "$c"; return 0; }
  return 1
}

if py_ok "$VENV/bin/python3"; then
  PY="$VENV/bin/python3"
else
  BASE="$(find_python)"
  if [ -z "$BASE" ]; then
    say "aucun python3 utilisable sur ce Mac : installation..."
    if command -v brew >/dev/null 2>&1; then
      say "installation de Python avec Homebrew (brew install python)..."
      brew install python >>"$LOG" 2>&1 || fail "brew install python a echoue (detail juste au-dessus)."
    else
      say "installation des outils de developpement Apple (contiennent python3) : une fenetre macOS"
      say "va s'ouvrir -> clique sur 'Installer' et attends la fin (quelques minutes)."
      xcode-select --install >>"$LOG" 2>&1
      for _ in $(seq 1 180); do xcode-select -p >/dev/null 2>&1 && py_ok /usr/bin/python3 && break; sleep 10; done
    fi
    BASE="$(find_python)" || fail "python3 toujours introuvable. Installe-le (https://www.python.org/downloads/macos/) puis relance start.command."
  fi
  say "python de base : $BASE ($("$BASE" --version 2>&1)) -> creation de $VENV"
  rm -rf "$VENV"
  "$BASE" -m venv "$VENV" >>"$LOG" 2>&1 || fail "creation de l'environnement Python ($VENV) impossible."
  PY="$VENV/bin/python3"
fi
say "python3 : $PY ($("$PY" --version 2>&1))"
if ! "$PY" -c "import rtmidi" 2>/dev/null; then
  say "installation de python-rtmidi dans $VENV..."
  "$PY" -m pip install --quiet --upgrade pip >>"$LOG" 2>&1
  "$PY" -m pip install python-rtmidi >>"$LOG" 2>&1 \
    || fail "installation de python-rtmidi impossible (pas d'internet ? detail juste au-dessus)."
fi
say "python-rtmidi $("$PY" -c 'import rtmidi; print(rtmidi.__version__)' 2>&1)"

# Le port doit etre libre ou tenu par le pont lui-meme : verifie AVANT d'arreter le pont en marche.
for pid in $(lsof -nP -t -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null); do
  if ! ps -o command= -p "$pid" | grep -q "apc40_bridge"; then
    fail "le port $PORT est deja utilise par un autre programme :
$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null)
-> ferme ce programme, ou lance le pont sur un autre port : APC40_BRIDGE_PORT=4444 ./start.command"
  fi
done

# Arrete l'instance precedente (service, ou lancee a la main, y compris l'ancien tools/apc40_bridge.py).
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null
# retour a la v1 : reactive ce service (desactive par start_tlc2.command) et arrete les LED TLC II
launchctl enable "$DOMAIN/$LABEL" 2>/dev/null
launchctl bootout "$DOMAIN/com.sweetlight.tlc2leds" 2>/dev/null
launchctl disable "$DOMAIN/com.sweetlight.tlc2leds" 2>/dev/null
pkill -f "apc40_bridge/bridge.py" 2>/dev/null
pkill -f "tools/apc40_bridge.py" 2>/dev/null
for _ in $(seq 1 20); do
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1 || break
  sleep 0.5
done

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PY</string>
        <string>-u</string>
        <string>$DIR/bridge.py</string>
        <string>--http-port</string>
        <string>$PORT</string>
    </array>
    <key>WorkingDirectory</key><string>$DIR</string>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>ThrottleInterval</key><integer>10</integer>
    <key>StandardOutPath</key><string>$LOG</string>
    <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
PLIST

# bootstrap peut echouer juste apres un bootout (service pas encore decharge) : quelques essais.
OK=""
for _ in 1 2 3 4 5; do
  if launchctl bootstrap "$DOMAIN" "$PLIST" 2>>"$LOG"; then OK=1; break; fi
  sleep 1
done
[ -n "$OK" ] || fail "macOS (launchctl) refuse de demarrer le service $LABEL."
say "service $LABEL demarre ($PLIST)"

for _ in $(seq 1 30); do
  curl -sf -m 1 "http://localhost:$PORT/state" >/dev/null 2>&1 && break
  sleep 0.5
done
curl -sf -m 2 "http://localhost:$PORT/state" >/dev/null 2>&1 \
  || fail "le pont ne repond pas sur http://localhost:$PORT apres 15 s (cause dans le journal ci-dessous)."

say "OK : pont en marche - interface http://localhost:$PORT - journal $LOG"
[ "${1:-}" = "--no-open" ] || open "http://localhost:$PORT"
