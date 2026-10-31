#!/bin/bash
# LED de l'APC40 pour TheLightingController II : lance (ou relance) tlc2_leds.py en service macOS
# (LaunchAgent com.sweetlight.tlc2leds, redemarre tout seul). Arrete le pont v1 (bridge.py), qui
# se disputerait les LED de l APC40 (et le desactive). Retour a la v1 : ./start.command (qui
# reactive le pont et desactive ce service).
# Journal : apc40_bridge/logs/tlc2_leds.log
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/.venv/bin/python"
LABEL="com.sweetlight.tlc2leds"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
mkdir -p "$DIR/logs" "$HOME/Library/LaunchAgents"
[ -x "$PY" ] || { echo "Environnement Python absent : lance d'abord ./start.command une fois."; exit 1; }

# pont v1 : arrete ET desactive (sinon son LaunchAgent le relance a la prochaine session)
launchctl bootout "$DOMAIN/com.sweetlight.apc40bridge" 2>/dev/null && echo "Pont v1 arrete."
launchctl disable "$DOMAIN/com.sweetlight.apc40bridge" 2>/dev/null
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null
launchctl enable "$DOMAIN/$LABEL" 2>/dev/null

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-u</string><string>$DIR/tlc2_leds.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/logs/tlc2_leds.log</string>
  <key>StandardErrorPath</key><string>$DIR/logs/tlc2_leds.log</string>
</dict></plist>
EOF
launchctl bootstrap "$DOMAIN" "$PLIST" && echo "Service $LABEL lance."
sleep 2
tail -n 5 "$DIR/logs/tlc2_leds.log"
