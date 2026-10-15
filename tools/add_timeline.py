#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cree une timeline Sweetlight automatique (.tml) a partir des scenes du show : un show pret a
jouer qui enchaine couleurs, effets, strobe et positions dans le temps, sur 4 lignes de lumiere.
A ouvrir dans Sweetlight : fenetre TimeLine (Cmd+F2) > Open > selectionner "show_auto.tml".
Format releve sur le show de demo (Version 0.2). Re-executable (reecrit le .tml).
Usage : python3 tools/add_timeline.py [dossier_du_show]"""
import os, re, sys
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
SCENES = os.path.join(BASE, "scenes")
TLDIR = os.path.join(BASE, "Live", "TimeLine", "timelines")

def has(name): return os.path.isfile(os.path.join(SCENES, name))
def pick(cands): return [c for c in cands if has(c)]

# 4 lignes : Couleurs (idx3), Effets (idx4), Strobe/decale (idx5), Positions (idx6)
COULEURS = pick(["DJ_COL_BLEU.scex","DJ_COL_VIOLET.scex","DJ_COL_ROUGE.scex","DJ_COL_VERT.scex",
                 "DJ_COL_ORANGE.scex","DJ_COL_ROSE.scex","DJ_COL_JAUNE.scex","DJ_COL_BLANC.scex"])
EFFETS = pick(["FXT_TOUT_ARC_EN_CIEL.scex","FXT_TOUT_CHENILLARD.scex","FXT_TOUT_POLICE.scex",
               "FXT_TOUT_DISCO.scex","FXT_TOUT_FEU.scex","FXT_TOUT_VAGUE.scex","FXT_TOUT_ETOILES.scex",
               "DJ_FX_CHASE.scex","DJ_FX_PULSE.scex"])
STROBES = pick(["CD_DECALE_TOUT.scex","CD_CHASE_TOUT.scex","CD_TROU_TOURNANT.scex","CD_ALLER_RETOUR.scex",
                "FXT_TOUT_STROBE.scex","CD_VAGUE_DECALEE.scex"])
POSITIONS = pick(["POS_CENTRE.scex","POS_EVENTAIL.scex","POS_PUBLIC.scex","POS_CROISE.scex",
                  "POS_HAUT.scex","POS_GAUCHE.scex","POS_DROITE.scex"])

def tms(sec): return "%d:%02d:%02d.%d" % (sec // 3600, sec % 3600 // 60, sec % 60, int(sec * 10) % 10)

def line(idx, scenes, step, dur, off=0.0):
    ev = []; t = off; k = 0
    while t < TOTAL and scenes:
        ev.append((idx, t, scenes[k % len(scenes)], dur)); t += step; k += 1
    return ev

TOTAL = 180  # 3 minutes

def main():
    os.makedirs(TLDIR, exist_ok=True)
    events = []
    events += line(3, COULEURS, 12, 12)          # une couleur toutes les 12 s
    events += line(4, EFFETS, 20, 20, off=4)     # un effet toutes les 20 s
    events += line(5, STROBES, 16, 8, off=8)     # un decale/strobe de 8 s, toutes les 16 s
    events += line(6, POSITIONS, 24, 24, off=2)  # une position toutes les 24 s
    events.sort(key=lambda e: (e[1], e[0]))
    out = ["[Params]", "Version = 0.2", "CommentTimeLine = 0", "LightTimeLines = 4",
           "MediaTimeLines = 1", "ShowWaveForm = 1", "Zoom = 1", "MaxTime = %d:%02d:%02d" % (TOTAL//3600, TOTAL%3600//60, TOTAL%60),
           "TimeLine_1 = VIDEO PICTURE TIMELINE", "TimeLine_2 = Musique", "TimeLine_3 = Couleurs",
           "TimeLine_4 = Effets", "TimeLine_5 = Strobe / decale", "TimeLine_6 = Positions"]
    for i, (idx, t, scene, dur) in enumerate(events):
        out += ["[Event_%d]" % i, "TimeLineIndex = %d" % idx, "StartTime = " + tms(t),
                "Path = " + scene, "Length = " + tms(dur), "Speed = 100", "SpeedType = 2"]
    # Sweetlight (appli d'origine Windows) ne charge un .tml qu'avec fins de ligne CRLF + BOM
    data = b"\xef\xbb\xbf" + ("\r\n".join(out) + "\r\n").encode("utf-8")
    open(os.path.join(TLDIR, "show_auto.tml"), "wb").write(data)
    print("add_timeline : show_auto.tml (%d s, %d evenements) - couleurs:%d effets:%d strobes:%d positions:%d" %
          (TOTAL, len(events), len(COULEURS), len(EFFETS), len(STROBES), len(POSITIONS)))

if __name__ == "__main__":
    main()
