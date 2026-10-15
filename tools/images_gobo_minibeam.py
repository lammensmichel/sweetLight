#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Donne aux boutons gobo du minibeam (page GOBO) les vignettes assets/gobos/mb_*.png au lieu de
l'icone generique. L'ordre DMX exact des gobos n'est pas garanti (fiche produit AliExpress) : si
un bouton ne correspond pas a son dessin, inverser les lignes mb_g* ici. Re-executable.
Usage : python3 tools/images_gobo_minibeam.py [dossier_du_show]   (Sweetlight ferme)"""
import os, re, sys, subprocess
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini"); G = os.path.join(REPO, "assets", "gobos")
IMG = {"OUVERT": "mb_open", **{"GOBO%d" % k: "mb_g%d" % k for k in range(1, 8)}}

def main():
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("images_gobo_minibeam : Sweetlight est ouvert")
        subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant images_gobo_minibeam.py"])
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf"); t = raw.decode("utf-8-sig")
    pn = [n for n, b in re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", t)
          if re.fullmatch(r"page\d+", n) and "name = GOBO\n" in b][0][4:]
    n = [0]
    def fix(m):
        b = m.group(0); name = re.search(r"(?m)^name = (.*)$", b).group(1)
        title = re.search(r"(?m)^title = (.*)$", b)
        title = title.group(1) if title else ""
        if name.startswith("MINIBEAM_GOBO_") and title in IMG:
            img = os.path.join(G, IMG[title] + ".png")
            if re.search(r"(?m)^imgpath = ", b): b = re.sub(r"(?m)^imgpath = .*$", "imgpath = " + img, b, count=1)
            else: b = re.sub(r"(?m)^(title = .*)$", r"\1\nimgpath = " + img, b, count=1)
            n[0] += 1
        return b
    t = re.sub(r"(?ms)^\[page%s_button\d+\]\n.*?(?=^\[|\Z)" % pn, fix, t)
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("images_gobo_minibeam : %d boutons gobo minibeam avec leur vignette" % n[0])

if __name__ == "__main__":
    main()
