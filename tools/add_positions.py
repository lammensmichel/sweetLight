#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page MANUEL (bloc de droite) : positions fixes des tetes mobiles (lyres + Krypton + minibeams).
CENTRE, PUBLIC, HAUT, BAS, GAUCHE, DROITE, EVENTAIL (en eventail), CROISE (croisees).
Regle seulement pan/tilt (garde couleur/intensite : associer a une couleur). Valeurs de DEPART a
caler en direct selon l'accroche reelle des machines. Scenes POS_*.scex. Re-executable.
Usage : python3 tools/add_positions.py [dossier_du_show]   (Sweetlight ferme)"""
import os, re, sys, subprocess
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini"); SCENES = os.path.join(BASE, "scenes")
ICON = os.path.join(REPO, "assets", "icons", "rotate.png")
PAGE, DEVICE = "MANUEL", 3
LYRE, MB, KR = "Lyre Ali express", "minibeamstpotled", "MAC250_KRYPTON"
PT = {LYRE: (0, 1, 2, 3), MB: (0, 1, 2, 3), KR: (11, 12, 13, 14)}   # pan,upan,tilt,utilt

# Visee "vers le public" PAR FAMILLE = la ou visent les mouvements : centre 16 bits (32768) + OffsetTilt
# du generateur de mouvements (add_mouvements.py), ramene en 8 bits (canal grossier). C'est ce qui
# corrige le probleme "les lyres eclairent le plafond" : chaque famille a une orientation differente,
# une seule valeur de tilt pour tout le monde est forcement fausse pour certaines.
#   Lyre  : OffsetPan -10900, OffsetTilt -28000  -> pan 85,  tilt 18  (bas = vers le public)
#   Mini  : OffsetPan  +8000, OffsetTilt -20000  -> pan 159, tilt 49
#   Krypton: Offsets 0, 0                         -> pan 128, tilt 128 (horizontal ; mouvements deja ok)
def _c8(off): return max(0, min(255, (32768 + off) // 256))
HOME = {LYRE: (_c8(-10900), _c8(-28000)), MB: (_c8(8000), _c8(-20000)), KR: (_c8(0), _c8(0))}

def clamp(v): return max(0, min(255, int(v)))
# (ligne, col, titre, forme(i, n, (pan0, tilt0))->(pan, tilt))  ; pan0/tilt0 = visee public de la famille
#   i = index de la machine dans sa famille, n = nb de machines de la famille
POS = [(1, 5, "POS_CENTRE",   lambda i, n, h: (h[0], h[1])),
       (1, 6, "POS_PUBLIC",   lambda i, n, h: (h[0], clamp(h[1] - 6))),              # un poil plus bas = plein public
       (1, 7, "POS_HAUT",     lambda i, n, h: (h[0], clamp(h[1] + 90))),             # vers le plafond (effet aerien)
       (1, 8, "POS_BAS",      lambda i, n, h: (h[0], clamp(h[1] - 14))),             # au sol devant
       (2, 5, "POS_GAUCHE",   lambda i, n, h: (clamp(h[0] - 48), h[1])),
       (2, 6, "POS_DROITE",   lambda i, n, h: (clamp(h[0] + 48), h[1])),
       (2, 7, "POS_EVENTAIL", lambda i, n, h: (clamp(h[0] - 50 + 100 * (i / max(1, n - 1))), clamp(h[1] + 10))),
       (2, 8, "POS_CROISE",   lambda i, n, h: (clamp(h[0] + 42) if i < n / 2 else clamp(h[0] - 42), clamp(h[1] + 10)))]

def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") in PT: out.append((int(kv["address"]), int(kv["id"]), kv["name"], kv["model"]))
    return [(fid, nm, mdl) for _, fid, nm, mdl in sorted(out)]

def write_scene(fname, fx, fn):
    bymodel = {}
    for f in fx: bymodel.setdefault(f[2], []).append(f)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, mdl) for fid, nm, mdl in fx]
    out += ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
    for mdl, lst in bymodel.items():
        pan_i, upan_i, tilt_i, utilt_i = PT[mdl]
        home = HOME.get(mdl, (128, 128))
        for i, (fid, nm, _) in enumerate(lst):
            pan, tilt = fn(i, len(lst), home)
            out += ['      <Fixture id="%d">' % fid,
                    '        <Channel index="%d" name="pan" value="%d"/>' % (pan_i, pan),
                    '        <Channel index="%d" name="tilt" value="%d"/>' % (tilt_i, tilt),
                    '      </Fixture>']
    out += ['    </Step>', '  </Steps>', '</Scene>']
    os.makedirs(SCENES, exist_ok=True)
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname

def button(line, col, fname, title):
    note = (5 - line) * 8 + (col - 1)
    return ("line = %d\ncolumn = %d\nname = %s\ntitle = %s\nimgpath = %s\nmasterspeedfader = 0\n"
            "trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
            "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
            "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = 3\ntrigger_midiout_data_off = 1\n"
            % (line, col, fname, title, ICON, DEVICE, note, DEVICE, note))

def main():
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_positions : Sweetlight est ouvert")
        subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_positions.py"])
    for f in os.listdir(SCENES):
        if f.startswith("POS_"): os.remove(os.path.join(SCENES, f))
    fx = fixtures()
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf"); t = raw.decode("utf-8-sig")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t); pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t)); seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = POS_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1))) for b in keep}
    new = []
    for line, col, title, fn in POS:
        if (line, col) in busy: continue
        new.append(button(line, col, write_scene("%s.scex" % title, fx, fn), title))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join("[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_positions : %d positions (page MANUEL) sur %d tetes" % (len(new), len(fx)))

if __name__ == "__main__":
    main()
