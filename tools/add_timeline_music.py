#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Timeline Sweetlight (.tml) CALEE AU TEMPO, nerveuse facon "pro" : les scenes sont coupees sur
la grille de beats (pas de scene molle de 8-16 s). La ligne 2 joue le morceau (depuis Live/<fichier>,
JAMAIS dans git - droits d'auteur). Deux lignes de lumiere SANS conflit de canaux :

  - Ligne 3 "Lumiere"  : couleurs + flashs (RGB + dimmer). DROP = couleur vive qui change toutes
                         les 2 noires + coup de blinder sur le temps 1 ; MONTEE = couleur par mesure
                         + STROBE sur la derniere mesure avant le drop (riser) ; CALME = couleur douce
                         tenue 2 mesures.
  - Ligne 4 "Positions": pan/tilt des tetes seulement (aucun conflit avec les couleurs). DROP = balayage
                         toutes les 2 noires (les lyres bougent beaucoup) ; MONTEE = par mesure ;
                         CALME = vers le public, change doucement.

Entrees : /tmp/energy.json {"dur","persec":[...]}, /tmp/bpm.json {"bpm"} (defaut 120).
Sortie  : <show>/Live/TimeLine/timelines/show_<nom>.tml  (BOM + CRLF obligatoires).
Usage   : python3 tools/add_timeline_music.py [show] [--energy f.json] [--bpm f.json]
          [--music "Fichier.wav"] [--offset S]   (--offset = decalage du 1er temps, en secondes)
A ouvrir : fenetre TimeLine (Cmd+F2) > Open. Re-executable. Pousse le fader Vitesse a fond pour des
mouvements de lyres bien nerveux.
"""
import json, os, sys
from collections import Counter

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
args = list(sys.argv[1:])
def opt(flag, default):
    if flag in args:
        i = args.index(flag); v = args[i + 1]; del args[i:i + 2]; return v
    return default
ENERGY = opt("--energy", "/tmp/energy.json")
BPMJSON = opt("--bpm", "/tmp/bpm.json")
MUSIC = opt("--music", "Avicii - Levels (Extended Mix).wav")
OFFSET = float(opt("--offset", "0"))
BASE = os.path.abspath(args[0]) if args else os.path.join(REPO, "v2")
SCENES = os.path.join(BASE, "scenes")
TLDIR = os.path.join(BASE, "Live", "TimeLine", "timelines")

def has(n): return os.path.isfile(os.path.join(SCENES, n))
def pk(c): return [x for x in c if has(x)]
def one(c):
    for x in c:
        if has(x): return x
    return None

# Palettes couleurs (seulement celles qui existent), de douce a vive
COL_CALME = pk(["DJ_COL_BLEU.scex", "DJ_COL_VIOLET.scex", "DJ_COL_VERT.scex"])
COL_MONTEE = pk(["DJ_COL_ORANGE.scex", "DJ_COL_ROSE.scex", "DJ_COL_JAUNE.scex", "DJ_COL_BLEU.scex"])
COL_DROP = pk(["DJ_COL_ROUGE.scex", "DJ_COL_BLEU.scex", "DJ_COL_VERT.scex", "DJ_COL_ROSE.scex",
               "DJ_COL_ORANGE.scex", "DJ_COL_JAUNE.scex", "DJ_COL_VIOLET.scex"])
HIT = one(["FXT_TOUT_BLINDER.scex", "FXT_TOUT_PLEIN_FEU.scex", "FXT_TOUT_FLASH_ALEATOIRE.scex"])  # coup sur le drop
RISER = one(["FXT_TOUT_STROBE.scex", "FXT_TOUT_FLASH_ALEATOIRE.scex", "FXT_TOUT_BLINDER.scex"])    # montee avant drop
SPICE = pk(["FXT_TOUT_CHENILLARD.scex", "FXT_TOUT_DISCO.scex", "FXT_TOUT_ETOILES.scex"])           # variete dans le drop
# Positions : balayage (drop) / vers le public (calme)
POS_MOVE = pk(["POS_EVENTAIL.scex", "POS_CROISE.scex", "POS_GAUCHE.scex", "POS_CENTRE.scex",
               "POS_DROITE.scex", "POS_HAUT.scex"])
POS_PUB = one(["POS_PUBLIC.scex", "POS_CENTRE.scex"])
POS_CALME = pk([x for x in ["POS_PUBLIC.scex", "POS_CENTRE.scex", "POS_EVENTAIL.scex"] if has(x)])
# Minibeam gobo + prisme (ligne 5) : prisme/gobos dans les drops, prisme tournant en montee, propre au calme
MB_OPEN = one(["MB_SHOW_OUVERT.scex"])
MB_PRISME = one(["MB_SHOW_PRISME.scex"])
MB_GP = pk(["MB_SHOW_G3_PRISME.scex", "MB_SHOW_G5_PRISME.scex", "MB_SHOW_G7_PRISME.scex",
            "MB_SHOW_PRISME.scex", "MB_SHOW_GOBO3.scex", "MB_SHOW_GOBO5.scex"])

def tms(sec):
    sec = max(0.0, sec)
    return "%d:%02d:%02d.%d" % (int(sec) // 3600, int(sec) % 3600 // 60, int(sec) % 60, int(sec * 10) % 10)

def main():
    d = json.load(open(ENERGY)); dur = float(d["dur"]); e = d["persec"]
    global OFFSET
    try:
        bj = json.load(open(BPMJSON)); bpm = float(bj["bpm"])
        if OFFSET == 0 and "offset" in bj: OFFSET = float(bj["offset"])   # phase du 1er temps
    except Exception: bpm = 120.0
    beat = 60.0 / bpm; bar = 4 * beat; phrase = 8 * bar
    n = max(1, int(round(dur / phrase)))

    def pmean(i):
        s = e[int(i * phrase):int((i + 1) * phrase)] or [0.0]
        return sum(s) / len(s)
    means = [pmean(i) for i in range(n)]
    sm = sorted(means); lo = sm[int(0.40 * (len(sm) - 1))]; hi = sm[int(0.68 * (len(sm) - 1))]
    kinds = ["drop" if m >= hi else ("calme" if m <= lo else "montee") for m in means]

    ev = []  # (lineIndex, start, scene, length)
    def emit(idx, t, scene, length):
        if scene and t < dur - 0.05:
            ev.append((idx, OFFSET + t, scene, min(length, dur - t)))

    ci = pi = gi = 0
    for p in range(n):
        t0 = p * phrase; t1 = min(dur, (p + 1) * phrase); k = kinds[p]
        next_drop = (p + 1 < n and kinds[p + 1] == "drop")
        # ---------- Ligne 3 : Lumiere (couleurs + flashs) ----------
        if k == "calme":
            t = t0
            while t < t1 - 0.05:
                emit(3, t, COL_CALME[ci % len(COL_CALME)] if COL_CALME else None, 2 * bar); ci += 1; t += 2 * bar
        elif k == "montee":
            t = t0; last_bar_start = t1 - bar
            while t < t1 - 0.05:
                if next_drop and t >= last_bar_start - 0.05 and RISER:   # derniere mesure = riser strobe
                    emit(3, t, RISER, t1 - t); t = t1
                else:
                    emit(3, t, COL_MONTEE[ci % len(COL_MONTEE)] if COL_MONTEE else None, bar); ci += 1; t += bar
        else:  # drop
            if HIT:                                   # coup sur le temps 1
                emit(3, t0, HIT, beat)
            t = t0 + beat
            step = 2 * beat; j = 0
            while t < t1 - 0.05:
                bars_in = int((t - t0) / bar)
                if SPICE and bars_in == 4 and j % 2 == 0:   # un peu de variete au milieu du drop
                    emit(3, t, SPICE[(p) % len(SPICE)], bar); t += bar
                else:
                    emit(3, t, COL_DROP[ci % len(COL_DROP)], step); ci += 1; t += step
                j += 1
        # ---------- Ligne 4 : Positions (pan/tilt, aucun conflit) ----------
        if k == "drop" and POS_MOVE:
            t = t0 + beat   # decale d'une noire par rapport aux couleurs -> ca bouge tout le temps
            while t < t1 - 0.05:
                emit(4, t, POS_MOVE[pi % len(POS_MOVE)], 2 * beat); pi += 1; t += 2 * beat
        elif k == "montee" and POS_MOVE:
            t = t0
            while t < t1 - 0.05:
                emit(4, t, POS_MOVE[pi % len(POS_MOVE)], bar); pi += 1; t += bar
        else:  # calme : vers le public, changement doux
            t = t0
            while t < t1 - 0.05:
                emit(4, t, (POS_CALME[pi % len(POS_CALME)] if POS_CALME else POS_PUB), 2 * bar); pi += 1; t += 2 * bar
        # ---------- Ligne 5 : Minibeam gobo + prisme (canaux 8/9, aucun conflit) ----------
        if k == "drop" and MB_GP:                       # drop : gobos + prisme qui changent par mesure
            t = t0
            while t < t1 - 0.05:
                emit(5, t, MB_GP[gi % len(MB_GP)], bar); gi += 1; t += bar
        elif k == "montee" and MB_PRISME:               # montee : prisme tournant (spider) tenu
            emit(5, t0, MB_PRISME, t1 - t0)
        elif MB_OPEN:                                   # calme : faisceau propre
            emit(5, t0, MB_OPEN, t1 - t0)

    ev.sort(key=lambda x: (x[1], x[0]))
    nlines = 3 if (MB_GP or MB_PRISME or MB_OPEN) else 2
    head = ["[Params]", "Version = 0.2", "CommentTimeLine = 0", "LightTimeLines = %d" % nlines,
            "MediaTimeLines = 1", "ShowWaveForm = 1", "Zoom = 1", "MaxTime = " + tms(dur).split(".")[0],
            "TimeLine_1 = VIDEO PICTURE TIMELINE", "TimeLine_2 = Musique",
            "TimeLine_3 = Lumiere", "TimeLine_4 = Positions", "TimeLine_5 = Minibeam gobo/prisme"]
    out = list(head)
    out += ["[Event_0]", "TimeLineIndex = 2", "StartTime = 0:00:00.0",
            "Path = Live/" + MUSIC, "Length = " + tms(dur), "Speed = 100", "SpeedType = 2"]
    for j, (idx, t, sc, L) in enumerate(ev, 1):
        out += ["[Event_%d]" % j, "TimeLineIndex = %d" % idx, "StartTime = " + tms(t),
                "Path = " + sc, "Length = " + tms(L), "Speed = 100", "SpeedType = 2"]
    os.makedirs(TLDIR, exist_ok=True)
    name = "show_" + os.path.splitext(MUSIC)[0].split(" (")[0].strip().replace(" ", "_").lower() + ".tml"
    open(os.path.join(TLDIR, name), "wb").write(b"\xef\xbb\xbf" + ("\r\n".join(out) + "\r\n").encode("utf-8"))
    c = Counter(kinds); col = sum(1 for x in ev if x[0] == 3); pos = sum(1 for x in ev if x[0] == 4)
    mb = sum(1 for x in ev if x[0] == 5)
    print("add_timeline_music : %s  (%.0f s, BPM %.1f, %d phrases %dcalme/%dmontee/%ddrop)" %
          (name, dur, bpm, n, c["calme"], c["montee"], c["drop"]))
    print("  %d evenements lumiere + %d positions + %d minibeam gobo/prisme (coupes sur la grille de beats)" % (col, pos, mb))
    print("  Musique : Live/%s (a copier a la main, PAS dans git). Pousse le fader Vitesse a fond." % MUSIC)

if __name__ == "__main__":
    main()
