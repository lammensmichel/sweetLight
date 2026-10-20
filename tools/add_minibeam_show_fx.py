#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scenes "effet minibeam pour le show" : gobo + prisme 3D des minibeams (tetes spider).
Elles ne reglent QUE gobo (canal 8) et prism3D (canal 9) : ni dimmer, ni couleur, ni pan/tilt.
Ainsi la timeline peut les empiler sur une ligne a part SANS entrer en conflit : l'allumage et la
couleur restent pilotes par la ligne "Lumiere", le pan/tilt par la ligne "Positions".
Scenes MB_SHOW_*.scex, re-executable. Utilisees par tools/add_timeline_music.py (ligne 5).
Usage : python3 tools/add_minibeam_show_fx.py [dossier_du_show]"""
import os, re, sys
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
SCENES = os.path.join(BASE, "scenes")
MB = "minibeamstpotled"
GOBO_I, PRISM_I = 8, 9
PRISM_ROT = 200            # prisme en rotation (effet spider multi-faisceaux), releve des scenes existantes
GOBOS = {3: 35, 5: 55, 7: 75}   # quelques gobos (valeurs DMX des scenes MINIBEAM_GOBO_*)

# (nom, gobo, prism)  ; gobo/prism = 0 -> ouvert / eteint
VARIANTS = [("MB_SHOW_OUVERT", 0, 0),            # faisceau propre (calme)
            ("MB_SHOW_PRISME", 0, PRISM_ROT),    # prisme tournant seul = spider
            ("MB_SHOW_G3_PRISME", GOBOS[3], PRISM_ROT),
            ("MB_SHOW_G5_PRISME", GOBOS[5], PRISM_ROT),
            ("MB_SHOW_G7_PRISME", GOBOS[7], PRISM_ROT),
            ("MB_SHOW_GOBO3", GOBOS[3], 0),
            ("MB_SHOW_GOBO5", GOBOS[5], 0)]

def minibeams():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == MB: out.append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return [(fid, nm) for _, fid, nm in sorted(out)]

def write(fname, fx, gobo, prism):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, MB) for fid, nm in fx]
    out += ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
    for fid, _ in fx:
        out += ['      <Fixture id="%d">' % fid,
                '        <Channel index="%d" name="gobo" value="%d"/>' % (GOBO_I, gobo),
                '        <Channel index="%d" name="prism3D" value="%d"/>' % (PRISM_I, prism),
                '      </Fixture>']
    out += ['    </Step>', '  </Steps>', '</Scene>']
    open(os.path.join(SCENES, fname + ".scex"), "w", encoding="utf-8").write("\n".join(out) + "\n")

def main():
    fx = minibeams()
    if not fx:
        print("add_minibeam_show_fx : aucun minibeam dans ce show."); return
    os.makedirs(SCENES, exist_ok=True)
    for name, g, p in VARIANTS:
        write(name, fx, g, p)
    print("add_minibeam_show_fx : %d scenes MB_SHOW_* (gobo+prisme) sur %d minibeams" % (len(VARIANTS), len(fx)))

if __name__ == "__main__":
    main()
