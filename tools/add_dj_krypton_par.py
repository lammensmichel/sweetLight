#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ajoute les Krypton et les PAR ADJ aux scenes de la page DJ LIVE (couleurs DJ_COL_* et looks
DJ_LOOK_*), pour que ta page de regie principale pilote TOUTES les machines. Chaque Krypton/PAR
reprend, pas par pas, la couleur du 1er Accu-Compact de la scene (PAR = RVBA, Krypton = couleur de
roue la plus proche). N'enleve/ne modifie AUCUNE machine deja presente. Re-executable (retire
d'abord ses propres ajouts). Une scene non analysable est laissee telle quelle.
Usage : python3 tools/add_dj_krypton_par.py [dossier_du_show]   (Sweetlight ferme)"""
import os, re, sys, subprocess
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
SCENES = os.path.join(BASE, "scenes")
KR, PAR = "MAC250_KRYPTON", "par adj "
KR_COLORS = [((255,255,255),0),((255,0,0),77),((255,100,0),110),((255,255,0),22),((0,255,0),55),
             ((0,0,255),99),((128,0,255),132),((255,0,200),44),((255,0,255),88),((60,160,255),33),((0,140,30),121)]

def nearest(rgb): return min(KR_COLORS, key=lambda e: sum((a-b)**2 for a,b in zip(rgb,e[0])))[1]

def fixtures(model):
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == model: out.append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return [(fid, nm) for _, fid, nm in sorted(out)]

def main():
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_dj_krypton_par : Sweetlight est ouvert")
        subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_dj_krypton_par.py"])
    kr, par = fixtures(KR), fixtures(PAR)
    files = [f for f in os.listdir(SCENES) if (f.startswith("DJ_COL_") or f.startswith("DJ_LOOK_")) and f.endswith(".scex")]
    done = 0
    for f in sorted(files):
        p = os.path.join(SCENES, f); s = open(p, encoding="utf-8").read()
        # retirer d'eventuels ajouts precedents (Krypton / PAR) pour re-execution
        s = re.sub(r'(?ms)^\s*<Fixture id="\d+" name="[^"]*" model="(?:MAC250_KRYPTON|par adj )"/>\n', "", s)
        s = re.sub(r'(?ms)^\s*<Fixture id="(\d+)">\n(?:(?!</Fixture>).)*?</Fixture>\n', lambda m: "" if _iskrpar(m.group(1), kr, par) else m.group(0), s)
        if "<Steps>" not in s: continue
        # declaration des fixtures : ajouter Krypton + PAR avant </Fixtures>
        decl = "".join('    <Fixture id="%d" name="%s" model="%s"/>\n' % (fid, nm, KR) for fid, nm in kr)
        decl += "".join('    <Fixture id="%d" name="%s" model="%s"/>\n' % (fid, nm, PAR) for fid, nm in par)
        s = s.replace("  </Fixtures>", decl + "  </Fixtures>", 1)
        # chaque Step : couleur du 1er Accu-Compact -> Krypton + PAR
        def addstep(m):
            step = m.group(0)
            fc = re.search(r'<Fixture id="\d+">\s*(.*?)</Fixture>', step, re.S)  # 1er fixture du step
            # chercher un compact avec red/green/blue
            cols = re.findall(r'name="red" value="(\d+)".*?name="green" value="(\d+)".*?name="blue" value="(\d+)"', step, re.S)
            dims = re.findall(r'name="dimmer" value="(\d+)"', step)
            r, g, b = (int(x) for x in cols[0]) if cols else (255, 255, 255)
            dim = int(dims[0]) if dims else 255
            on = dim > 0 and (r + g + b) > 0
            blocks = []
            for fid, _ in kr:
                blocks.append('      <Fixture id="%d">\n        <Channel index="0" name="shutter" value="35"/>\n'
                              '        <Channel index="1" name="dimmer" value="%d"/>\n'
                              '        <Channel index="3" name="color" value="%d"/>\n      </Fixture>'
                              % (fid, dim if on else 0, nearest((r, g, b))))
            for fid, _ in par:
                blocks.append('      <Fixture id="%d">\n        <Channel index="0" name="red" value="%d"/>\n'
                              '        <Channel index="1" name="green" value="%d"/>\n'
                              '        <Channel index="2" name="blue" value="%d"/>\n'
                              '        <Channel index="4" name="dimmer" value="%d"/>\n      </Fixture>'
                              % (fid, r, g, b, dim))
            return step.replace("    </Step>", "\n".join(blocks) + "\n    </Step>", 1)
        s = re.sub(r'(?ms)^    <Step.*?</Step>', addstep, s)
        open(p, "w", encoding="utf-8").write(s); done += 1
    print("add_dj_krypton_par : %d scenes DJ LIVE enrichies (%d Krypton + %d PAR)" % (done, len(kr), len(par)))

def _iskrpar(fid, kr, par):
    ids = {str(x[0]) for x in kr} | {str(x[0]) for x in par}
    return fid in ids

if __name__ == "__main__":
    main()
