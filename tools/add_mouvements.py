#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Complete la page MOUVEMENT : un nouveau mouvement dans chaque case libre, avec sa vignette.

Chaque mouvement "TOUT_*" fait bouger TOUTES les lyres motorisees a la fois (Lyres, Minibeams,
Krypton), avec les memes amplitudes (PAN/TILT_SCALE) et corrections d'orientation que les
mouvements existants (generate_page.py / add_krypton.py). Vitesse : fader Vitesse (generateur .gpj).

Les courbes sont dans assets/curves/*.gcv (copiees aussi dans le show, pour l'editeur Sweetlight) ;
les vignettes assets/moves/<courbe>.png sont dessinees comme celles de tools/gen_thumbs.py.

Script additif et re-executable : il ne gere que les fichiers MV_* et leurs boutons ; les cases
libres de la page MOUVEMENT sont remplies dans l'ordre de lecture. A lancer apres add_krypton.py.

Usage : python3 tools/add_mouvements.py [dossier_du_show]   (Sweetlight ferme)
"""
import math, os, re, sys, subprocess, importlib.util

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
ASSETS = os.path.join(REPO, "assets")
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
GEN = os.path.join(BASE, "Editor", "Generator", "projects")
SHOW_CURVES = os.path.join(BASE, "Editor", "Generator", "curves_pantilt")
CURVES = os.path.join(ASSETS, "curves")
PAGE, DEVICE = "MOUVEMENT", 6
PAN_SCALE, TILT_SCALE = 0.15, 0.35

# (modele, canaux, canaux "autres" du generateur, offset pan, offset tilt) - cf generate_page.py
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


def P(x, y):  # coordonnees 0..1 -> 0..65535
    return (int(round(max(0, min(1, x)) * 65535)), int(round(max(0, min(1, y)) * 65535)))


# (titre, courbe, Transition 1 = segments / 2 = spline fermee, points)
NEW = [
    ("BALAYAGE", "sweep_h", 1, [P(0, .5), P(1, .5)]),
    ("HOCHEMENT", "nod_v", 1, [P(.5, 0), P(.5, 1)]),
    ("DIAGONALE", "diagonal", 1, [P(0, 0), P(1, 1)]),
    ("TRIANGLE", "triangle", 1, [P(.5, 1), P(1, 0), P(0, 0)]),
    ("ZIGZAG", "zigzag", 1, [P(0, .2), P(.25, .8), P(.5, .2), P(.75, .8), P(1, .2), P(.75, .8), P(.5, .2), P(.25, .8)]),
    ("LISSAJOUS", "lissajous", 2, [P(.5 + .5 * math.sin(3 * t), .5 + .5 * math.sin(2 * t))
                                   for t in [k * 2 * math.pi / 24 for k in range(24)]]),
    ("ROSACE", "rose", 2, [P(.5 + .5 * math.cos(5 * t) * math.cos(t), .5 + .5 * math.cos(5 * t) * math.sin(t))
                           for t in [k * math.pi / 30 for k in range(30)]]),
    ("BALLYHOO", "ballyhoo", 2, [P(.05, .55), P(.3, .95), P(.6, .7), P(.95, .9), P(.85, .35), P(.55, .05), P(.25, .3)]),
]


def die(m):
    sys.exit("add_mouvements : " + m)


def write_curve(curve, trans, pts):
    os.makedirs(CURVES, exist_ok=True)
    txt = "[Curve]\nTransition=%d\nDuration=100\nShift=0\n" % trans + "".join(
        "Point_%d=%d,%d\n" % (k, x, y) for k, (x, y) in enumerate(pts))
    for d in (CURVES, SHOW_CURVES):
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, curve + ".gcv"), "w", encoding="utf-8").write(txt)


def thumbnail(curve):
    spec = importlib.util.spec_from_file_location("gt", os.path.join(SCRIPT_DIR, "gen_thumbs.py"))
    gt = importlib.util.module_from_spec(spec); spec.loader.exec_module(gt)
    from PIL import Image, ImageDraw
    trans, pts = gt.parse(os.path.join(CURVES, curve + ".gcv"))
    im = Image.new("RGB", (gt.R, gt.R), gt.BG); d = ImageDraw.Draw(im); p = gt.norm(pts)
    path = [p[0], p[1], p[0]] if len(p) == 2 else (gt.catmull_closed(p) if trans == 2 else p + [p[0]])
    d.line(path, fill=gt.FG, width=7, joint="curve")
    if trans != 2:                                   # points de controle (pas sur les courbes denses)
        for x, y in p: d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=gt.DOT)
    out = os.path.join(ASSETS, "moves", curve + ".png")
    gt.save_icon(im, out)
    return out


def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = {}
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if "model" in kv and "id" in kv:
            out.setdefault(kv["model"], []).append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return {m: sorted(v) for m, v in out.items()}


def write_gpj(name, curve, trans, pts, fx):
    sc = [(min(max(round(32768 + (x - 32768) * PAN_SCALE), 0), 65535),
           min(max(round(32768 + (y - 32768) * TILT_SCALE), 0), 65535)) for x, y in pts]
    L = ["[Params]", "PanTiltShift = 0.0", "ExplodePanTilt = 0", "GroupRGB = 0", "FanPanOffset = 0", "FanTiltOffset = 0"]
    n, others = 0, []
    for model, chs, oth, opan, otilt in FAMILIES:
        for addr, fid, nm in fx.get(model, []):
            L += ["[Fixture_%d]" % n, "ID = %d" % fid, "Name = %s" % nm, "DMX = %d" % (addr - 1), "Channels = %s" % chs,
                  "ReversePan = 0", "ReverseTilt = 0", "OffsetPan = %d" % opan, "OffsetTilt = %d" % otilt,
                  "ZoomPan = 0", "ZoomTilt = 0", "ExplodeIndex = 0"]
            n += 1
        if fx.get(model):
            others += [c for c in oth if c not in others]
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
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_mouvements.py"]) != 0:
            die("sauvegarde impossible")
    for f in os.listdir(GEN) if os.path.isdir(GEN) else []:
        if f.startswith("MV_"): os.remove(os.path.join(GEN, f))
    fx = fixtures()

    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    if not m: die("page %s introuvable" % PAGE)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t))
    seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = MV_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
            for b in keep}
    free = [(l, c) for l in range(1, 6) for c in range(1, 9) if (l, c) not in busy]
    new = []
    for (line, col), (title, curve, trans, pts) in zip(free, NEW):
        write_curve(curve, trans, pts)
        try:
            img = thumbnail(curve)
        except ImportError:                    # pas de Pillow (vieux Mac) : vignette deja dans le depot
            img = os.path.join(ASSETS, "moves", curve + ".png")
            if not os.path.isfile(img): die("Pillow absent et vignette %s introuvable" % img)
        f = write_gpj("MV_TOUT_" + title, curve, trans, pts, fx)
        new.append(button(line, col, f, "TOUT_" + title, img))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    fams = [mdl for mdl, *_ in FAMILIES if fx.get(mdl)]
    print("add_mouvements : %d mouvements ajoutes dans %d cases libres (machines : %s)%s" %
          (len(new), len(free), ", ".join(fams), "" if len(free) <= len(NEW) else
           " - %d cases encore libres" % (len(free) - len(NEW))))


if __name__ == "__main__":
    main()
