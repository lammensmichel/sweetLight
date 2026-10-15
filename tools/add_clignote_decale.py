#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page STROBE : clignotements DECALES - chaque motif = UN bouton qui agit sur TOUTES les machines,
mais ou CHAQUE FAMILLE clignote independamment (les lyres entre elles, les Krypton entre eux, etc.).
Avantage : le meme bouton marche quelles que soient les machines branchees (les absentes sont
ignorees, les presentes font leur chenillard). Dimmer seul (garde la couleur choisie), suit le
fader Vitesse. Cases libres de la page STROBE (colonnes 4-8). Scenes CD_*.scex, re-executable.
Usage : python3 tools/add_clignote_decale.py [dossier_du_show]   (Sweetlight ferme)"""
import math, os, random, re, sys, subprocess
from math import gcd
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini"); SCENES = os.path.join(BASE, "scenes")
ICON = os.path.join(REPO, "assets", "icons", "strobe.png")
PAGE, DEVICE = "STROBE", 4
random.seed(5)
LYRE, COMPACT, MINIBEAM, KR, PAR = "Lyre Ali express", "JB systems Accu-Compact", "minibeamstpotled", "MAC250_KRYPTON", "par adj "
DIMMER = {LYRE: 6, COMPACT: 0, MINIBEAM: 5, KR: 1, PAR: 4}
FAMILIES = [LYRE, KR, MINIBEAM, COMPACT, PAR]        # chaque famille clignote independamment

# motif(n) -> liste de pas ; un pas = liste de n niveaux (0..255), pour UNE famille de n machines
def rotatif(n):      w=max(1,n//2); return [[255 if ((i-s)%n)<w else 0 for i in range(n)] for s in range(n)]
def chenillard(n):   return [[255 if i==s else 0 for i in range(n)] for s in range(n)]
def deux(n):         return [[255 if i//2==s else 0 for i in range(n)] for s in range((n+1)//2)]
def pair_impair(n):  return [[255 if i%2==s else 0 for i in range(n)] for s in (0,1)]
def trou(n):         return [[0 if i==s else 255 for i in range(n)] for s in range(n)]
def aller_retour(n): seq=list(range(n))+list(range(n-2,0,-1)); return [[255 if i==s else 0 for i in range(n)] for s in seq]
def remplissage(n):  return [[255 if i<=s else 0 for i in range(n)] for s in range(n)]+[[0]*n]
def vague(n):        return [[int(127+128*math.cos(2*math.pi*(i/max(1,n)-s/8))) for i in range(n)] for s in range(8)]
def aleatoire(n):    return [[255 if i in set(random.sample(range(n),max(1,n//2))) else 0 for i in range(n)] for _ in range(12)]
def quarts(n):       return [[255 if min(3,(i*4)//max(1,n))==s else 0 for i in range(n)] for s in range(4)]
def centre_ext(n):
    c=(n-1)/2; rings=[]
    for dd in range((n+1)//2+1):
        on=[i for i in range(n) if round(abs(i-c))==dd]
        if on: rings.append([255 if i in on else 0 for i in range(n)])
    return rings or [[255]*n]

PATTERNS = [(1,4,"ROTATIF",rotatif),(2,4,"CHENILLARD",chenillard),(3,4,"DEUX_PAR_DEUX",deux),
            (4,4,"PAIR_IMPAIR",pair_impair),(5,4,"TROU_TOURNANT",trou),
            (1,5,"ALLER_RETOUR",aller_retour),(2,5,"REMPLISSAGE",remplissage),(3,5,"VAGUE",vague),
            (4,5,"QUARTS",quarts),(5,5,"CENTRE_EXT",centre_ext),(1,6,"ALEATOIRE",aleatoire)]

def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    byf = {m: [] for m in FAMILIES}
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") in byf: byf[kv["model"]].append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return {m: [(fid, nm) for _, fid, nm in sorted(v)] for m, v in byf.items() if v}

def write_scene(fname, byf, fn):
    groups = {m: fn(len(lst)) for m, lst in byf.items()}      # motif par famille
    total = 1
    for st in groups.values(): total = total * len(st) // gcd(total, len(st))
    total = min(total, 48)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    for m, lst in byf.items():
        out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, m) for fid, nm in lst]
    out += ['  </Fixtures>', '  <Steps>']
    for s in range(total):
        out.append('    <Step length="140">')
        for m, lst in byf.items():
            pat = groups[m]; levels = pat[s % len(pat)]
            for (fid, _), v in zip(lst, levels):
                out += ['      <Fixture id="%d">' % fid,
                        '        <Channel index="%d" name="dimmer" value="%d"/>' % (DIMMER[m], max(0, min(255, int(v)))),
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
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_clignote_decale : Sweetlight est ouvert")
        subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_clignote_decale.py"])
    for f in os.listdir(SCENES):
        if f.startswith("CD_"): os.remove(os.path.join(SCENES, f))
    byf = fixtures()
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf"); t = raw.decode("utf-8-sig")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t); pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t)); seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = CD_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1))) for b in keep}
    new = []
    for line, col, title, fn in PATTERNS:
        if (line, col) in busy: continue
        new.append(button(line, col, write_scene("CD_%s.scex" % title, byf, fn), title))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join("[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_clignote_decale : %d motifs decales (1 bouton chacun, chaque famille independante) sur %d familles"
          % (len(new), len(byf)))

if __name__ == "__main__":
    main()
