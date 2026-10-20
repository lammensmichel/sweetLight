#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Corrige les boutons arc-en-ciel .gpj de la page COULEUR (COMPACT/LYRE/MINIBEAM_ARC_EN_CIEL) : ils
avaient ete generes avec une liaison MIDI de type FADER (trigger_midi_type=1, device APC40, CC) au
lieu d'une note du pont APC40 -> impossible de les declencher avec un pad. On les remet en bouton
normal : trigger_midi_device = device du pont de la page, type note, note = (5-ligne)*8+(colonne-1),
avec le retour LED (midiout). La vitesse reste pilotee par le fader Vitesse (masterspeedfader=1).
Re-executable. Usage : python3 tools/fix_boutons_arc_en_ciel.py [dossier_du_show]   (Sweetlight ferme)"""
import os, re, sys, subprocess
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")

def main():
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("fix_boutons_arc_en_ciel : Sweetlight est ouvert")
        subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant fix_boutons_arc_en_ciel.py"])
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf"); t = raw.decode("utf-8-sig")

    # device du pont pour chaque page = device majoritaire des boutons "note" (type 0) de la page
    page_dev = {}
    for pm in re.finditer(r"(?m)^\[page(\d+)\]", t):
        pn = pm.group(1)
        seg = t[pm.end():]
        nxt = re.search(r"(?m)^\[page(?!%s_button)" % pn, seg)
        seg = seg[:nxt.start()] if nxt else seg
        ds = re.findall(r"(?ms)^trigger_midi_device = (\d+)\ntrigger_midi_channel = \d+\ntrigger_midi_type = 0", seg)
        if ds: page_dev[pn] = max(set(ds), key=ds.count)

    fixed = []
    def fix_block(m):
        body = m.group(0); pn = m.group(1)
        name = re.search(r"(?m)^name = ([^\r\n]*)", body).group(1)
        ty = re.search(r"(?m)^trigger_midi_type = (\d+)", body)
        if not (name.endswith("_ARC_EN_CIEL.gpj") and ty and ty.group(1) == "1"):
            return body
        dev = page_dev.get(pn)
        if dev is None:
            return body
        dev = int(dev)
        line = int(re.search(r"(?m)^line = (\d+)", body).group(1))
        col = int(re.search(r"(?m)^column = (\d+)", body).group(1))
        note = (5 - line) * 8 + (col - 1)
        # retire l'ancienne liaison, en reecrit une propre (note + retour LED)
        body = re.sub(r"(?m)^trigger_midi(out)?_\w+ = .*\n", "", body)
        inj = ("trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\n"
               "trigger_midi_note = %d\ntrigger_midi_control = 0\n"
               "trigger_midiout_device = %d\ntrigger_midiout_channel = 1\ntrigger_midiout_type = 0\n"
               "trigger_midiout_note = %d\ntrigger_midiout_data = 3\ntrigger_midiout_data_off = 1\n"
               % (dev, note, dev, note))
        # injecte apres la ligne 'name = ...' (ordre des cles sans importance pour Sweetlight)
        body = re.sub(r"(?m)^(name = [^\r\n]*\n)", r"\1" + inj, body, count=1)
        fixed.append((name, dev, note))
        return body

    t = re.sub(r"(?ms)^\[page(\d+)_button\d+\]\n(?:(?!^\[).)*", fix_block, t)
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    if fixed:
        for nm, dev, note in fixed: print("fix_boutons_arc_en_ciel : %s -> device %d, note %d" % (nm, dev, note))
    else:
        print("fix_boutons_arc_en_ciel : rien a corriger (deja bon)")

if __name__ == "__main__":
    main()
