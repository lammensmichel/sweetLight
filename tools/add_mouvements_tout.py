#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page MOUVEMENT entierement refaite : CHAQUE mouvement fait bouger TOUTES les tetes mobiles
(4 lyres + 6 Krypton + 2 minibeams) d'un coup, avec les corrections d'orientation par famille.
Plus de versions separees "lyres seules" / "KR_". En plus, des variantes CROISE : dans chaque
famille, la moitie des machines part en pan inverse -> les faisceaux se croisent (par groupe de
machine). Tout suit le fader Vitesse (generateur .gpj).

Ne touche PAS les .gpj existants (CERCLE.gpj, KR_*, etc.) car la page DJ LIVE les reutilise : les
mouvements "toutes machines" sont de NOUVEAUX fichiers prefixes MV_TOUT_. Seuls les boutons de la
page MOUVEMENT sont reecrits. Re-executable.

Usage : python3 tools/add_mouvements_tout.py [dossier_du_show]   (Sweetlight ferme)
"""
import math, os, re, sys, subprocess, importlib.util

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
ASSETS = os.path.join(REPO, "assets")
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
GEN = os.path.join(BASE, "Editor", "Generator", "projects")
SHOW_CURVES = os.path.join(BASE, "Editor", "Generator", "curves_pantilt")
CURVES = os.path.join(ASSETS, "curves")
PAGE, DEVICE = "MOUVEMENT", 6
PAN_SCALE, TILT_SCALE = 0.15, 0.35
TILT_DESCEND = 3000   # abaisse le centre de visee des mouvements (plus vers le public/sol) ; + grand = plus bas

FAMILIES = [
    ("Lyre Ali express",
     "pan,upan,tilt,utilt,motor speed,rotation,dimmer,red,green,blue,white,strobe_speed,color jump,sped adjust,reset",
     ["motor speed", "rotation", "red", "green", "blue", "white", "strobe_speed", "color jump", "sped adjust", "reset"],
     -10900, -28000),
    ("minibeamstpotled", "pan,upan,tilt,utilt,pantilt_speed,dimmer,strobe_speed,rainbow_color,gobo,prism3D,fonction,mode",
     ["pantilt_speed", "strobe_speed", "rainbow_color", "gobo", "prism3D", "fonction", "mode"], 8000, -20000),
    ("MAC250_KRYPTON", "shutter,dimmer,dimmer_fine,color,color_fine,gobo,gobo_rotate,gobo_urotate,focus,focus_fine,"
     "prism,pan,upan,tilt,utilt,pantilt_speed,effect_speed",
     ["shutter", "dimmer_fine", "color", "color_fine", "gobo", "gobo_rotate", "gobo_urotate", "focus",
      "focus_fine", "prism", "pantilt_speed", "effect_speed"], 0, 0),
]

# --- formes : on reutilise les COURBES D'ORIGINE du show (curves_pantilt/*.gcv), une version
# "toutes machines" de CHAQUE forme d'origine (donc autant de mouvements qu'avant). (titre, courbe, croise?)
# 25 formes + 15 croisees = 40 cases pile (le pad entier). croise True = genere aussi la variante.
SHAPES = [
    ("CERCLE",        "circle_cw",   True),
    ("HUIT",          "eight",       True),
    ("HUIT_PETIT",    "eight_small", True),
    ("VAGUE",         "wave",        True),
    ("CARRE1",        "square1_cw",  True),
    ("CARRE1_INV",    "square1_ccw", False),
    ("CARRE2",        "square2_cw",  True),
    ("CARRE2_INV",    "square2_ccw", False),
    ("ETOILE",        "star_cw",     True),
    ("ETOILE_INV",    "star_ccw",    False),
    ("ETOILE_PETIT",  "star_small",  True),
    ("ETOILE_REV",    "star_rev",    False),
    ("COURONNE",      "crown",       True),
    ("COURONNE_VERT", "crown_vert",  False),
    ("TRIANGLE",      "triangle",    True),
    ("DIAGONALE",     "diagonal",    True),
    ("BALAYAGE",      "sweep_h",     True),
    ("HOCHEMENT",     "nod_v",       True),
    ("ZIGZAG",        "zigzag",      True),
    ("LISSAJOUS",     "lissajous",   True),
    ("ROSACE",        "rose",        False),
    ("BALLYHOO",      "ballyhoo",    False),
    ("CENTRE",        "centre",      False),
    ("HAUT",          "haut",        False),
    ("BAS",           "bas",         False),
]

def parse_gcv(curve):
    """Lit une courbe pan/tilt d'origine : rend (transition, [(x,y),...]) en 0..65535."""
    p = os.path.join(SHOW_CURVES, curve + ".gcv")
    if not os.path.isfile(p): p = os.path.join(CURVES, curve + ".gcv")
    t = open(p, encoding="utf-8-sig", errors="replace").read()
    trans = int((re.search(r"Transition\s*=\s*(\d+)", t) or [0, "1"])[1])
    pts = [(int(x), int(y)) for x, y in re.findall(r"Point_\d+\s*=\s*(\d+),(\d+)", t)]
    return trans, pts

def die(m): sys.exit("add_mouvements_tout : " + m)

def write_curve(curve, trans, pts):
    txt = "[Curve]\nTransition=%d\nDuration=100\nShift=0\n" % trans + "".join(
        "Point_%d=%d,%d\n" % (k, x, y) for k, (x, y) in enumerate(pts))
    for d in (CURVES, SHOW_CURVES):
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, curve + ".gcv"), "w", encoding="utf-8").write(txt)

def img_for(curve):
    """Vignette du mouvement : reutilise assets/moves/<courbe>.png si deja la, sinon la dessine depuis
    la courbe d'origine (curves_pantilt) avec Pillow."""
    out = os.path.join(ASSETS, "moves", curve + ".png")
    if os.path.isfile(out): return out
    gcv = os.path.join(SHOW_CURVES, curve + ".gcv")
    if not os.path.isfile(gcv): gcv = os.path.join(CURVES, curve + ".gcv")
    try:
        spec = importlib.util.spec_from_file_location("gt", os.path.join(SCRIPT_DIR, "gen_thumbs.py"))
        gt = importlib.util.module_from_spec(spec); spec.loader.exec_module(gt)
        from PIL import Image, ImageDraw
        trans, pts = gt.parse(gcv)
        im = Image.new("RGB", (gt.R, gt.R), gt.BG); d = ImageDraw.Draw(im); p = gt.norm(pts)
        path = [p[0], p[1], p[0]] if len(p) == 2 else (gt.catmull_closed(p) if trans == 2 else p + [p[0]])
        d.line(path, fill=gt.FG, width=7, joint="curve")
        if trans != 2:
            for x, y in p: d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=gt.DOT)
        os.makedirs(os.path.dirname(out), exist_ok=True); gt.save_icon(im, out)
    except Exception:
        if not os.path.isfile(out): die("vignette manquante et Pillow indisponible : " + curve)
    return out

def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read(); out = {}
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if "model" in kv and "id" in kv:
            out.setdefault(kv["model"], []).append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return {m: sorted(v) for m, v in out.items()}

def write_gpj(name, curve, trans, pts, fx, croise=False):
    sc = [(min(max(round(32768 + (x - 32768) * PAN_SCALE), 0), 65535),
           min(max(round(32768 + (y - 32768) * TILT_SCALE), 0), 65535)) for x, y in pts]
    L = ["[Params]", "PanTiltShift = 0.0", "ExplodePanTilt = 0", "GroupRGB = 0", "FanPanOffset = 0", "FanTiltOffset = 0"]
    n, others = 0, []
    for model, chs, oth, opan, otilt in FAMILIES:
        lst = fx.get(model, [])
        cut = (len(lst) + 1) // 2                      # croise : 2e moitie de CHAQUE famille en pan inverse
        for idx, (addr, fid, nm) in enumerate(lst):
            rev = 1 if (croise and idx >= cut) else 0
            # Groupe inverse : ReversePan miroir le pan, MAIS on inverse aussi l'offset de pan pour
            # que le centre de visee reste a l'AVANT (face au public) ; seul le mouvement est miroir.
            op = -opan if rev else opan
            ot = otilt - TILT_DESCEND                   # abaisse la visee (plus vers le public/sol)
            L += ["[Fixture_%d]" % n, "ID = %d" % fid, "Name = %s" % nm, "DMX = %d" % (addr - 1),
                  "Channels = %s" % chs, "ReversePan = %d" % rev, "ReverseTilt = 0",
                  "OffsetPan = %d" % op, "OffsetTilt = %d" % ot, "ZoomPan = 0", "ZoomTilt = 0", "ExplodeIndex = 0"]
            n += 1
        if lst: others += [c for c in oth if c not in others]
    L += ["[Pan/Tilt/uPan/uTilt]", "Selected = 1", "CurveName = %s" % curve, "Transition = %d" % trans,
          "Duration = 100", "Shift = 0.0"] + ["Point_%d = %d,%d" % (k, x, y) for k, (x, y) in enumerate(sc)]
    for ch in others:
        L += ["[%s]" % ch, "Selected = 0", "CurveName = Default Curve", "Transition = 0", "Duration = 50",
              "Shift = 0.0", "Point_0 = 0,65535", "Point_1 = 65535,65535"]
    os.makedirs(GEN, exist_ok=True)
    open(os.path.join(GEN, name + ".gpj"), "w", encoding="utf-8").write("﻿\n" + "\n".join(L) + "\n")
    return name + ".gpj"

def button(line, col, fname, title, img):
    note = (5 - line) * 8 + (col - 1)
    on, off = {1: (3, 1), 2: (3, 1), 3: (49, 50), 4: (53, 54), 5: (3, 1)}[line]
    return ("line = %d\ncolumn = %d\nname = %s\ntitle = %s\nimgpath = %s\ncolor = 8224125\nmasterspeedfader = 1\n"
            "trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
            "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
            "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = %d\n"
            "trigger_midiout_data_off = %d\nspeed_slider = yes\npreset_step = 5\n"
            % (line, col, fname, title, img, DEVICE, note, DEVICE, note, on, off))

def main():
    if not os.path.isfile(LIVE): die("introuvable : " + LIVE)
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            die("Sweetlight est ouvert : ferme-le d'abord")
        subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_mouvements_tout.py"])
    for f in os.listdir(GEN) if os.path.isdir(GEN) else []:
        if f.startswith("MV_"): os.remove(os.path.join(GEN, f))       # ne touche QUE les MV_ (DJ LIVE garde les autres)
    fx = fixtures()
    nheads = sum(len(fx.get(m, [])) for m, *_ in FAMILIES)

    # liste finale (toutes les formes normales, puis les croisees) -> (title, fname, img)
    items = []
    for title, curve, cro in SHAPES:
        trans, pts = parse_gcv(curve)
        items.append(("TOUT_" + title, write_gpj("MV_TOUT_" + title, curve, trans, pts, fx), img_for(curve)))
    for title, curve, cro in SHAPES:
        if not cro: continue
        trans, pts = parse_gcv(curve)
        items.append(("CROISE_" + title, write_gpj("MV_TOUT_" + title + "_CROISE", curve, trans, pts, fx, croise=True), img_for(curve)))

    cells = [(l, c) for l in range(1, 6) for c in range(1, 9)]
    if len(items) > len(cells): die("trop de mouvements (%d) pour %d cases" % (len(items), len(cells)))

    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf"); t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    if not m: die("page %s introuvable" % PAGE)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t)); seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    # on REMPLACE tous les boutons de la page MOUVEMENT
    allb = [button(l, c, fname, title, img) for (title, fname, img), (l, c) in zip(items, cells)]
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_mouvements_tout : %d mouvements 'toutes machines' (%d tetes) sur la page MOUVEMENT "
          "(%d normaux + %d croises)" % (len(items), nheads, len(SHAPES), len(items) - len(SHAPES)))

if __name__ == "__main__":
    main()
