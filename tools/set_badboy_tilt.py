#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Visee des Bad Boy dans les mouvements : change UNIQUEMENT OffsetTilt / OffsetPan des blocs
[Fixture_N] des Bad Boy (modele "prg") dans tous les .gpj du show (BB_*, MV_TOUT_*, ONDE_*...),
sans regenerer les pages (les reglages faits a la main dans Sweetlight sont gardes).

Tilt du Bad Boy : 270 deg sur 0-65535, centre 32768 = faisceau dans l'axe de la machine (au sol :
vers le plafond). 90 deg = 65536 * 90 / 270 = 21845 -> -20000 ~ 82 deg = presque horizontal, vers le
public, legerement plongeant. Si les faisceaux partent vers l'ARRIERE : mettre +20000.

Meme valeur a reporter dans add_badboy.py (BB_TILT_OFFSET), source des futurs mouvements
(add_pro_show.py recopie les blocs Bad Boy depuis les BB_*.gpj).

Usage : python3 tools/set_badboy_tilt.py [tilt] [pan] [dossier_du_show]
        (defaut : -20000 0 ~/TheLightingController/LightShows/Generaliste)
Ferme Sweetlight proprement, applique, commite le show, le relance.
"""
import glob, os, re, subprocess, sys, time

TILT = int(sys.argv[1]) if len(sys.argv) > 1 else -20000
PAN = int(sys.argv[2]) if len(sys.argv) > 2 else 0
BASE = os.path.expanduser(sys.argv[3] if len(sys.argv) > 3 else "~/TheLightingController/LightShows/Generaliste")
APP = "/Applications/SweetLight/TheLightingController.app"


def running():
    return subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0


def main():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    ids = set()
    for b in re.findall(r"(?ms)^\[Fixture\d+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model", "").strip() == "prg":
            ids.add(kv["id"].strip())
    reopen = running()
    if reopen:
        subprocess.run(["osascript", "-e", 'tell application "%s" to quit' % APP], capture_output=True)
        for _ in range(60):
            if not running():
                break
            time.sleep(1)
        else:
            sys.exit("Sweetlight ne se ferme pas : rien n'a ete modifie")
    fichiers = blocs = 0
    for f in glob.glob(os.path.join(BASE, "Editor", "Generator", "projects", "*.gpj")):
        txt = open(f, encoding="utf-8-sig").read()

        def fix(m):
            b = m.group(0)
            if re.search(r"(?m)^ID = (\d+)", b).group(1) not in ids:
                return b
            b = re.sub(r"(?m)^OffsetTilt = -?\d+", "OffsetTilt = %d" % TILT, b)
            return re.sub(r"(?m)^OffsetPan = -?\d+", "OffsetPan = %d" % PAN, b)

        new = re.sub(r"(?ms)^\[Fixture_\d+\]\n.*?(?=^\[)", fix, txt)
        if new != txt:
            n = sum(1 for i in re.findall(r"(?m)^ID = (\d+)", txt) if i in ids)
            open(f, "w", encoding="utf-8").write("﻿" + new)
            fichiers += 1
            blocs += n
    print("Bad Boy : OffsetTilt = %d, OffsetPan = %d dans %d mouvements (%d machines-mouvement)" % (TILT, PAN, fichiers, blocs))
    if os.path.isdir(os.path.join(BASE, ".git")):
        subprocess.run(["git", "add", "-A"], cwd=BASE)
        subprocess.run(["git", "commit", "-qm", "Visee Bad Boy : OffsetTilt %d (tools/set_badboy_tilt.py)" % TILT], cwd=BASE)
    if reopen:
        subprocess.run(["open", APP])


if __name__ == "__main__":
    main()
