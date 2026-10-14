#!/bin/bash
# A lancer sur le Mac RECENT (il a les outils de compilation), une fois, avant de copier usb-tools/
# sur une cle USB pour le vieux Mac (MacBook Pro 2012, macOS 10.15 Catalina).
#
# Prepare dans usb-tools/build/ (hors git) :
#   - SweetLight_Mac.dmg          version Intel officielle de Sweetlight V9
#   - efk_usb.dylib + iokit_compat.dylib   correctif Catalina (voir commun/iokit_compat.c)
#   - mac-recent.pub              cle SSH publique du Mac recent (acces au vieux Mac)
#   - VirtualHere.dmg             client VirtualHere 5.4.5 (mars 2023, Intel, macOS 10.10+), copie
#                                 archivee par web.archive.org, verifiee : signee + notarisee par
#                                 VirtualHere Pty. Ltd. (N8C8ZTN347) et empreinte SHA-256 fixe
# Puis, si une cle USB est branchee, propose d'y copier tout usb-tools/.
#
# Usage : ./preparer-cle-usb.command [/Volumes/MA_CLE]

set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
BUILD="$DIR/build"
mkdir -p "$BUILD"
step() { echo; echo "=== $* ==="; }
die()  { echo "ECHEC : $*" >&2; exit 1; }

SL_URL="https://download.thelightingcontroller.com/software/V9/SweetLight/SweetLight_Mac.dmg"
VH_URL="https://web.archive.org/web/20230329205008id_/https://www.virtualhere.com/sites/default/files/usbclient/VirtualHere.dmg"
VH_SHA256="47a2236388b6ff0ec600a14088ff88807125692face8a19830e9e407ab81f065"

command -v clang >/dev/null || die "outils de compilation absents : xcode-select --install"

step "Sweetlight Intel"
[ -s "$BUILD/SweetLight_Mac.dmg" ] || curl -fL -o "$BUILD/SweetLight_Mac.dmg" "$SL_URL" || die "telechargement de Sweetlight"
MNT="$(hdiutil attach -nobrowse -readonly -noautoopen "$BUILD/SweetLight_Mac.dmg" | grep -o '/Volumes/.*' | head -1)"
[ -n "$MNT" ] || die "image Sweetlight illisible"
SRC_USB="$MNT/SweetLight/efk_usb.dylib"
[ -f "$SRC_USB" ] || { hdiutil detach "$MNT" -quiet; die "efk_usb.dylib introuvable dans l'image Sweetlight"; }

step "Correctif Catalina (iokit_compat.dylib + efk_usb.dylib)"
clang -arch x86_64 -mmacosx-version-min=10.13 -dynamiclib -O2 \
  -install_name @loader_path/iokit_compat.dylib -compatibility_version 1.0.0 -current_version 275.0.0 \
  -Wl,-reexport_framework,IOKit -o "$BUILD/iokit_compat.dylib" "$DIR/commun/iokit_compat.c"
lipo "$SRC_USB" -thin x86_64 -output "$BUILD/efk_usb.dylib"
hdiutil detach "$MNT" -quiet
xcrun install_name_tool -change /System/Library/Frameworks/IOKit.framework/Versions/A/IOKit \
  @loader_path/iokit_compat.dylib "$BUILD/efk_usb.dylib" 2>/dev/null
xcrun vtool -set-build-version macos 10.13 14.0 -replace -output "$BUILD/efk_usb.dylib" "$BUILD/efk_usb.dylib" 2>/dev/null
codesign -f -s - "$BUILD/efk_usb.dylib" "$BUILD/iokit_compat.dylib" 2>/dev/null
otool -L "$BUILD/efk_usb.dylib" | grep -q "@loader_path/iokit_compat.dylib" || die "efk_usb.dylib n'a pas ete relie a iokit_compat"
# Controle : la lib corrigee doit se charger (en Intel via Rosetta si dispo).
TEST="$(mktemp -d)"
printf '#include <dlfcn.h>\n#include <stdio.h>\nint main(int c,char**v){return dlopen(v[1],RTLD_NOW)?0:(printf("%%s\\n",dlerror()),1);}\n' > "$TEST/t.c"
clang -arch x86_64 -o "$TEST/t" "$TEST/t.c"
if arch -x86_64 /usr/bin/true 2>/dev/null; then
  arch -x86_64 "$TEST/t" "$BUILD/efk_usb.dylib" || die "la lib corrigee ne se charge pas"
  echo "efk_usb.dylib corrigee : chargement OK"
else
  echo "(Rosetta absent : test de chargement saute, il sera fait sur le vieux Mac)"
fi
rm -rf "$TEST"

step "Client VirtualHere 5.4.5 (Intel, compatible Catalina)"
if [ ! -s "$BUILD/VirtualHere.dmg" ] || [ "$(shasum -a 256 "$BUILD/VirtualHere.dmg" | cut -d' ' -f1)" != "$VH_SHA256" ]; then
  curl -fL -o "$BUILD/VirtualHere.dmg" "$VH_URL" || die "telechargement de VirtualHere"
fi
[ "$(shasum -a 256 "$BUILD/VirtualHere.dmg" | cut -d' ' -f1)" = "$VH_SHA256" ] || die "VirtualHere.dmg : empreinte inattendue"
MNT="$(hdiutil attach -nobrowse -readonly -noautoopen "$BUILD/VirtualHere.dmg" | grep -o '/Volumes/.*' | head -1)"
spctl -a -t exec "$MNT/VirtualHere.app" 2>/dev/null || { hdiutil detach "$MNT" -quiet; die "VirtualHere.app : signature refusee"; }
hdiutil detach "$MNT" -quiet
echo "VirtualHere.dmg verifie (signe et notarise par VirtualHere Pty. Ltd.)"

step "Cle SSH du Mac recent (pour autoriser-ssh-vieux-mac.command)"
[ -f "$HOME/.ssh/id_ed25519.pub" ] || ssh-keygen -t ed25519 -N "" -f "$HOME/.ssh/id_ed25519" -C "$(whoami)@$(hostname -s)"
cp "$HOME/.ssh/id_ed25519.pub" "$BUILD/mac-recent.pub"
echo "cle publique copiee dans build/mac-recent.pub"

step "Termine"
ls -lh "$BUILD"
DEST="${1:-}"
if [ -z "$DEST" ]; then
  for v in /Volumes/*; do
    [ "$v" = "/Volumes/Macintosh HD" ] && continue
    diskutil info "$v" 2>/dev/null | grep -q "Removable Media:.*Removable\|Protocol:.*USB" && DEST="$v" && break
  done
fi
if [ -n "$DEST" ] && [ -d "$DEST" ]; then
  read -r -p "Copier usb-tools/ sur $DEST ? [o/N] " r
  if [ "$r" = "o" ] || [ "$r" = "O" ]; then
    rsync -a --exclude '.DS_Store' "$DIR/" "$DEST/usb-tools/" && echo "Copie sur $DEST/usb-tools/ - branche la cle sur le vieux Mac."
  fi
else
  echo "Copie maintenant le dossier usb-tools/ sur une cle USB (aucune cle detectee)."
fi
