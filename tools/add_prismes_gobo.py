#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page GOBO : ajoute les prismes (ligne 4), pour avoir gobos + prismes sur la meme page.

  L4 c1-4  Krypton  : PRISME_OFF, PRISME (fixe), PRISME_ROT_LENT, PRISME_ROT_RAPIDE
  L4 c5-8  Minibeam : PRISME_OFF, PULSE_FERME, PULSE_OUVERT, ROTATION
Memes valeurs que la page MANUEL (add_krypton.py / generate_page.py). Les prismes restent aussi sur
MANUEL. Scenes propres PG_*.scex. Script additif et re-executable : ne gere que les boutons PG_* de
la page GOBO. MIDI : device 2 (page GOBO du pont), note = (5-ligne)*8 + colonne-1.

Usage : python3 tools/add_prismes_gobo.py [dossier_du_show]   (Sweetlight ferme)
"""
import os, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
ICONS = os.path.join(REPO, "assets", "icons")
PAGE, DEVICE, LINE = "GOBO", 2, 4
KR, MB = "MAC250_KRYPTON", "minibeamstpotled"
# (modele, titre, index canal, nom canal, valeur, icone, index dimmer)
ITEMS = [(KR, "KR_PRISME_OFF", 10, "prism", 0, "prism.png", None),
         (KR, "KR_PRISME", 10, "prism", 84, "prism.png", None),
         (KR, "KR_PRISME_ROT_LENT", 10, "prism", 75, "rotate.png", None),
         (KR, "KR_PRISME_ROT_RAPIDE", 10, "prism", 25, "rotate.png", None),
         (MB, "MINIBEAM_PRISME_OFF", 9, "prism3D", 0, "prism.png", 5),        # 0 = debut de "pulse_close"
         (MB, "MINIBEAM_PRISME_PULSE_FERME", 9, "prism3D", 60, "prism.png", 5),
         (MB, "MINIBEAM_PRISME_PULSE_OUVERT", 9, "prism3D", 140, "prism.png", 5),
         (MB, "MINIBEAM_PRISME_ROTATION", 9, "prism3D", 200, "rotate.png", 5)]


def fixtures(model):
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    fx = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == model: fx.append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return [(fid, nm) for _, fid, nm in sorted(fx)]


def main():
    if not os.path.isfile(LIVE): sys.exit("add_prismes_gobo : introuvable : " + LIVE)
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_prismes_gobo : Sweetlight est ouvert : ferme-le d'abord")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_prismes_gobo.py"]) != 0:
            sys.exit("add_prismes_gobo : sauvegarde impossible")
    for f in os.listdir(SCENES):
        if f.startswith("PG_"): os.remove(os.path.join(SCENES, f))
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t))
    seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = PG_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
            for b in keep}
    new = []
    for col, (model, title, idx, ch, val, icon, dim_idx) in enumerate(ITEMS, start=1):
        fx = fixtures(model)
        if not fx or (LINE, col) in busy:
            print("  %s non ajoute (%s)" % (title, "case occupee" if fx else "machine absente")); continue
        chans = ([('        <Channel index="%d" name="dimmer" value="255"/>' % dim_idx)] if dim_idx is not None else []) + \
                ['        <Channel index="%d" name="%s" value="%d"/>' % (idx, ch, val)]
        x = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>'] + \
            ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, model) for fid, nm in fx] + \
            ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
        for fid, _ in fx: x += ['      <Fixture id="%d">' % fid] + chans + ['      </Fixture>']
        x += ['    </Step>', '  </Steps>', '</Scene>']
        fname = "PG_%s.scex" % title
        open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(x) + "\n")
        note = (5 - LINE) * 8 + col - 1
        new.append("line = %d\ncolumn = %d\nname = %s\ntitle = %s\nimgpath = %s\nmasterspeedfader = 0\n"
                   "trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
                   "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
                   "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = 53\n"
                   "trigger_midiout_data_off = 54\n" % (LINE, col, fname, title, os.path.join(ICONS, icon),
                                                         DEVICE, note, DEVICE, note))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_prismes_gobo : %d prismes ajoutes en page GOBO (ligne %d)" % (len(new), LINE))


if __name__ == "__main__":
    main()
