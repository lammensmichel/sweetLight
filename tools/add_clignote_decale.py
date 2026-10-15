#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page STROBE : clignotements DECALES - les machines s'allument/s'eteignent en decalage, jamais
toutes ensemble (effet "rotatif" : la moitie allumee tourne autour du groupe).

Colonne 5 de la page STROBE (cases libres) :
  L1 DECALE_TOUT | L2 DECALE_LYRES | L3 DECALE_TOUTES_TETES | L4 DECALE_KRYPTON | L5 DECALE_PAR_COMPACT
Dimmer seul (garde la couleur choisie : presser une couleur d'abord). Suit le fader Vitesse.

Script additif et re-executable : ne gere que les scenes CD_*.scex et leurs boutons sur STROBE.
Usage : python3 tools/add_clignote_decale.py [dossier_du_show]   (Sweetlight ferme)
"""
import math, os, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
ICON = os.path.join(REPO, "assets", "icons", "strobe.png")
PAGE, DEVICE = "STROBE", 4
LYRE, COMPACT, MINIBEAM, KR, PAR = "Lyre Ali express", "JB systems Accu-Compact", "minibeamstpotled", "MAC250_KRYPTON", "par adj "
DIMMER = {LYRE: 6, COMPACT: 0, MINIBEAM: 5, KR: 1, PAR: 4}
# (ligne, titre, modeles concernes)
GROUPS = [(1, "DECALE_TOUT", [COMPACT, LYRE, MINIBEAM, KR, PAR]),
          (2, "DECALE_LYRES", [LYRE]),
          (3, "DECALE_TOUTES_TETES", [LYRE, KR, MINIBEAM]),
          (4, "DECALE_KRYPTON", [KR]),
          (5, "DECALE_PAR_COMPACT", [PAR, COMPACT])]
COL = 5


def fixtures(models):
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") in models:
            out.append((int(kv["address"]), int(kv["id"]), kv["name"], kv["model"]))
    return [(fid, nm, mdl) for _, fid, nm, mdl in sorted(out)]       # ordre des adresses DMX


def write_scene(fname, fx):
    n = len(fx)
    win = max(1, n // 2)                              # moitie allumee, qui tourne
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, mdl) for fid, nm, mdl in fx]
    out += ['  </Fixtures>', '  <Steps>']
    for s in range(n):
        out.append('    <Step length="140">')
        for i, (fid, _, mdl) in enumerate(fx):
            on = ((i - s) % n) < win
            out += ['      <Fixture id="%d">' % fid,
                    '        <Channel index="%d" name="dimmer" value="%d"/>' % (DIMMER[mdl], 255 if on else 0),
                    '      </Fixture>']
        out.append('    </Step>')
    out += ['  </Steps>', '</Scene>']
    os.makedirs(SCENES, exist_ok=True)
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


def button(line, col, fname, title):
    note = (5 - line) * 8 + (col - 1)
    return ("line = %d\ncolumn = %d\nname = %s\ntitle = %s\nimgpath = %s\nmasterspeedfader = 1\n"
            "trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
            "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
            "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = 5\ntrigger_midiout_data_off = 6\n"
            "speed_slider = yes\npreset_step = 5\n" % (line, col, fname, title, ICON, DEVICE, note, DEVICE, note))


def main():
    if not os.path.isfile(LIVE): sys.exit("add_clignote_decale : introuvable : " + LIVE)
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_clignote_decale : Sweetlight est ouvert : ferme-le d'abord")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_clignote_decale.py"]) != 0:
            sys.exit("add_clignote_decale : sauvegarde impossible")
    for f in os.listdir(SCENES):
        if f.startswith("CD_"): os.remove(os.path.join(SCENES, f))
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    if not m: sys.exit("add_clignote_decale : page %s introuvable" % PAGE)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t))
    seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = CD_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
            for b in keep}
    new = []
    for line, title, models in GROUPS:
        fx = fixtures(models)
        if not fx or (line, COL) in busy:
            print("  %s non ajoute (%s)" % (title, "case occupee" if fx else "machines absentes")); continue
        f = write_scene("CD_%s.scex" % title, fx)
        new.append(button(line, COL, f, title))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_clignote_decale : %d clignotements decales ajoutes (page STROBE, colonne %d)" % (len(new), COL))


if __name__ == "__main__":
    main()
