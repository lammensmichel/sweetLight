#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Donne le MIDI APC40 aux boutons de la page ADJ (PAR ADJ), creee a la main sans MIDI.

La page ADJ a ses couleurs en COLONNE (lignes 1-8) : l'APC40 n'a que 5 rangees de pads. Sans
toucher a la disposition a l'ecran, les couleurs sont mises sur la RANGEE DU HAUT de l'APC40, dans
le meme ordre que les autres pages (blanc, rouge, orange, jaune, vert, bleu, violet, rose), et le
bouton multicouleur sur le 1er pad de la 2e rangee. LED = couleur du bouton (codes de generate_page).

Peripherique MIDI : le port du pont "SweetLight-P8-PAR ADJ" est le 10e peripherique de Sweetlight
(index SL_DEVICE = 9 : P1..P7 = 0..6, APC40 = 7, COULEUR+ = 8). Seuls les boutons de la page ADJ
sont modifies ; un bouton qui a deja un MIDI (appris a la main) est laisse tel quel.

Usage : python3 tools/midi_adj.py [dossier_du_show]   (Sweetlight ferme)
"""
import os, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(SCRIPT_DIR), "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
PAGE, SL_DEVICE = "ADJ", 9
ORDER = ["blanc", "rouge", "orange", "jaune", "vert", "bleu", "violet", "rose"]    # rangee du haut
APC = {"blanc": (3, 1), "rouge": (5, 6), "orange": (8, 61), "jaune": (11, 18), "vert": (21, 23),
       "bleu": (3, 1), "violet": (49, 50), "rose": (53, 54)}
MULTI = (53, 54)


def note_for(title, used):
    t = title.lower()
    for k, w in enumerate(ORDER):
        if t.startswith(w):
            return 32 + k, APC[w]                         # rangee du haut : notes 32-39
    for n in list(range(24, 32)) + list(range(16, 24)):   # sinon : 2e, puis 3e rangee
        if n not in used:
            return n, MULTI
    return None, None


def main():
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("midi_adj : Sweetlight est ouvert : ferme-le d'abord")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant midi_adj.py"]) != 0:
            sys.exit("midi_adj : sauvegarde impossible")
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    if not m: sys.exit("midi_adj : page %s introuvable" % PAGE)
    pn = m.group(1)
    blocks = list(re.finditer(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, t))
    used = {int(x) for b in blocks for x in re.findall(r"(?m)^trigger_midi_note = (\d+)", b.group(1))}
    out, done = t, []
    for b in reversed(blocks):                    # de la fin vers le debut : les positions restent valides
        body = b.group(1)
        if "trigger_midi_device" in body:
            continue                              # MIDI deja regle a la main : on n'y touche pas
        title = re.search(r"(?m)^title = (.*)$", body).group(1)
        note, leds = note_for(title, used)
        if note is None: continue
        on, off = leds
        used.add(note)
        midi = ("trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
                "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
                "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = %d\n"
                "trigger_midiout_data_off = %d\n" % (SL_DEVICE, note, SL_DEVICE, note, on, off))
        out = out[:b.end(1)] + midi + out[b.end(1):]
        done.append("%s -> note %d" % (title, note))
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + out.encode("utf-8"))
    print("midi_adj : %d boutons ADJ relies a l'APC40 (device %d) : %s" % (len(done), SL_DEVICE, ", ".join(reversed(done))))


if __name__ == "__main__":
    main()
