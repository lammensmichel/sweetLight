#!/bin/bash
# A lancer SUR LE VIEUX MAC (ou par SSH depuis le Mac recent) : apres un redemarrage, tout se relance
# tout seul a l'ouverture de session, dans cet ordre :
#   1. VirtualHere (reprend le D512S du Raspberry Pi grace a "Auto-Use")
#   2. Sweetlight, une fois le D512S connecte (attente max 60 s, puis lance quand meme)
#   3. le pont APC40 est deja un service (apc40_bridge/start.command)
# Via des LaunchAgents (~/Library/LaunchAgents/com.sweetlight.*.plist), sans mot de passe.
# Pour que ca demarre SANS avoir a taper le mot de passe au demarrage : Preferences Systeme >
# Utilisateurs et groupes > Options > Ouverture de session automatique (le script verifie).
#
# Usage : ./demarrage-auto-vieux-mac.command [--retirer]

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DIR/logs"
LOG="$DIR/logs/demarrage-auto.log"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
LA="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"
VH="/Applications/VirtualHere.app/Contents/MacOS/VirtualHere"
SL="/Applications/SweetLight/TheLightingController.app"
mkdir -p "$LA"

unload() { launchctl bootout "$DOMAIN/$1" 2>/dev/null; rm -f "$LA/$1.plist"; }
if [ "${1:-}" = "--retirer" ]; then
  unload com.sweetlight.virtualhere; unload com.sweetlight.app; unload com.sweetlight.veille-d512s
  log "demarrage automatique de VirtualHere et Sweetlight retire"; exit 0
fi
[ -x "$VH" ] || { log "ECHEC : VirtualHere absent ($VH) - lance virtualhere-catalina/installer.command"; exit 1; }
[ -d "$SL" ] || { log "ECHEC : Sweetlight absent ($SL)"; exit 1; }

# Script de lancement de Sweetlight : attend que le D512S soit present (VirtualHere) puis l'ouvre.
cat > "$DIR/lancer-sweetlight.sh" <<EOF
#!/bin/bash
# Genere par demarrage-auto-vieux-mac.command : ouvre Sweetlight des que le D512S est connecte.
for i in \$(seq 1 60); do
  ioreg -p IOUSB -l -w0 2>/dev/null | grep -q '"idVendor" = 4201' && break
  sleep 1
done
echo "\$(date '+%Y-%m-%d %H:%M:%S') ouverture de Sweetlight (D512S \$(ioreg -p IOUSB -l -w0 | grep -q '"idVendor" = 4201' && echo present || echo ABSENT apres 60 s))"
pgrep -f "TheLightingController.app" >/dev/null || open -a "$SL"
EOF
chmod +x "$DIR/lancer-sweetlight.sh"

write_agent() {  # label, KeepAlive (XML), commande...
  local label="$1" keep="$2"; shift 2
  local args=""; for a in "$@"; do args="$args        <string>$a</string>
"; done
  cat > "$LA/$label.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$label</string>
    <key>ProgramArguments</key>
    <array>
$args    </array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key>$keep
    <key>LimitLoadToSessionType</key><string>Aqua</string>
    <key>StandardOutPath</key><string>$LOG</string>
    <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF
  launchctl bootout "$DOMAIN/$label" 2>/dev/null
  launchctl bootstrap "$DOMAIN" "$LA/$label.plist" 2>>"$LOG" && log "$label installe" || log "ECHEC : $label (launchctl)"
}

# VirtualHere : s'il tourne deja (lance a la main), on le laisse ; launchd le relancera au prochain demarrage.
pgrep -x VirtualHere >/dev/null && log "VirtualHere tourne deja (garde tel quel)"
# relance seulement s'il plante (une 2e copie lancee alors qu'il tourne deja quitte normalement)
# VirtualHere est gere par le chien de garde com.sweetlight.veille-d512s (ci-dessous) :
# il le lance a l'ouverture de session et le relance s'il s'arrete. L'ancien agent
# KeepAlive echouait (l'app GUI sort apres avoir lance son worker -> pas de relance).
launchctl bootout "$DOMAIN/com.sweetlight.virtualhere" 2>/dev/null
rm -f "$LA/com.sweetlight.virtualhere.plist"
write_agent com.sweetlight.app "<false/>" "$DIR/lancer-sweetlight.sh"

# Chien de garde du D512S : toutes les 60 s, garde la connexion VirtualHere (recuperation douce).
WD="$DIR/virtualhere-catalina/veille-d512s.sh"
if [ -x "$WD" ]; then
  cat > "$LA/com.sweetlight.veille-d512s.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>com.sweetlight.veille-d512s</string>
    <key>ProgramArguments</key><array><string>$WD</string></array>
    <key>StartInterval</key><integer>60</integer>
    <key>RunAtLoad</key><true/>
    <key>LimitLoadToSessionType</key><string>Aqua</string>
</dict>
</plist>
PLIST
  launchctl bootout "$DOMAIN/com.sweetlight.veille-d512s" 2>/dev/null
  launchctl bootstrap "$DOMAIN" "$LA/com.sweetlight.veille-d512s.plist" 2>>"$LOG" && log "chien de garde D512S installe (60 s)" || log "ECHEC : chien de garde D512S"
fi

sleep 3
# Adresse du Pi en dur (Bonjour ne le retrouve pas toujours apres un redemarrage du Pi).
"$VH" -t "MANUAL HUB ADD,${PI_ADDR:-192.168.129.47}:7575" >/dev/null 2>&1 && log "serveur VirtualHere du Pi : ${PI_ADDR:-192.168.129.47}:7575"
pgrep -x VirtualHere | head -1 >/dev/null && log "VirtualHere : en marche"
launchctl print "$DOMAIN/com.sweetlight.apc40bridge" >/dev/null 2>&1 \
  && log "pont APC40 : service en place" || log "pont APC40 : service absent -> lance apc40_bridge/start.command"

AUTO="$(defaults read /Library/Preferences/com.apple.loginwindow autoLoginUser 2>/dev/null)"
if [ "$AUTO" = "$(whoami)" ]; then
  log "ouverture de session automatique : active ($AUTO) - tout redemarre seul"
else
  log "A FAIRE : ouverture de session automatique INACTIVE -> apres un redemarrage, rien ne se lance"
  log "  tant que la session n'est pas ouverte. Preferences Systeme > Utilisateurs et groupes >"
  log "  cadenas > Options > 'Ouverture de session automatique' : $(whoami)"
fi
