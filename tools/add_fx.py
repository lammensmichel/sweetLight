#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Complete la page FX : 20 effets sur TOUTES les machines (Compact, Lyres, Minibeams, Krypton, PAR ADJ).

Cases libres de FX (les boutons existants ne bougent pas) :
  L1 c7-8  TOUT_PLEIN_FEU, TOUT_NOIR
  L2 c2-5  TOUT_STROBE, TOUT_BLINDER, TOUT_FLASH_ALEATOIRE, TOUT_RESPIRATION
  L2 c7-8  PRISME_TOUT (Krypton + Minibeams), GOBO_ROTATION_TOUT
  L3 c5-8  TOUT_CHENILLARD, TOUT_REMPLISSAGE, TOUT_ALTERNE, TOUT_VAGUE
  L4 c5-8  CHASE_MINIBEAM, CHASE_KRYPTON, PAIRES_KRYPTON, TOUT_ETOILES
  L5 c5-8  TOUT_ARC_EN_CIEL, TOUT_POLICE, TOUT_DISCO, TOUT_FEU
Chenillards / alterne / vague / respiration / flash / etoiles : intensite seule -> gardent les couleurs
choisies. Effets de couleur : RVB pour Compact/Lyre/ADJ, couleur de roue la plus proche pour Krypton
et Minibeam. Effets animes au fader Vitesse. Valeurs de canaux = generate_page.py / add_krypton.py.

Script additif et re-executable : ne gere que les scenes FXT_* et leurs boutons sur la page FX.
Usage : python3 tools/add_fx.py [dossier_du_show]   (Sweetlight ferme)
"""
import colorsys, math, os, random, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(SCRIPT_DIR), "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
PAGE, DEVICE = "FX", 5
random.seed(11)

COMPACT, LYRE, MINIBEAM, KR, ADJ = "JB systems Accu-Compact", "Lyre Ali express", "minibeamstpotled", "MAC250_KRYPTON", "par adj "
# index de canaux par modele (profils du show)
IDX = {COMPACT: {"dimmer": 0, "red": 1, "green": 2, "blue": 3, "white": 4, "amber": 5, "strobe_dimmer": 6},
       LYRE: {"dimmer": 6, "red": 7, "green": 8, "blue": 9, "white": 10, "strobe_speed": 11, "color jump": 12},
       MINIBEAM: {"dimmer": 5, "strobe_speed": 6, "rainbow_color": 7, "gobo": 8, "prism3D": 9},
       KR: {"shutter": 0, "dimmer": 1, "dimmer_fine": 2, "color": 3, "color_fine": 4, "gobo": 5, "gobo_rotate": 6,
            "prism": 10},
       ADJ: {"red": 0, "green": 1, "blue": 2, "amber": 3, "dimmer": 4, "strobe_effect": 5}}
MB_COLORS = [((255, 255, 255), 1), ((255, 0, 0), 10), ((255, 80, 0), 28), ((255, 255, 0), 31), ((0, 255, 0), 41),
             ((0, 0, 255), 52), ((130, 0, 255), 71), ((255, 0, 120), 61)]
KR_COLORS = [((255, 255, 255), 0), ((255, 0, 0), 77), ((255, 100, 0), 110), ((255, 255, 0), 22), ((0, 255, 0), 55),
             ((0, 0, 255), 99), ((128, 0, 255), 132), ((255, 0, 200), 44), ((255, 0, 255), 88),
             ((60, 160, 255), 33), ((0, 140, 30), 121)]


def nearest(rgb, table):
    return min(table, key=lambda e: sum((a - b) ** 2 for a, b in zip(rgb, e[0])))[1]


def dim(model, v):                         # intensite seule
    return {"dimmer": v}


def colour(model, rgb, d=255):             # une couleur, convertie pour chaque machine
    r, g, b = rgb
    if model in (COMPACT, LYRE, ADJ):
        c = {"dimmer": d, "red": r, "green": g, "blue": b}
        if model == LYRE: c["color jump"] = 0
        if model == ADJ: c["strobe_effect"] = 0
        return c
    if model == MINIBEAM: return {"dimmer": d, "rainbow_color": nearest(rgb, MB_COLORS), "gobo": 0}
    return {"shutter": 35, "dimmer": d, "dimmer_fine": 0, "color": nearest(rgb, KR_COLORS), "color_fine": 0}


def hue(h):
    return tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h % 1, 1, 1))


WHITE = (255, 255, 255)
STROBE = {COMPACT: {"dimmer": 255, "strobe_dimmer": 140}, LYRE: {"dimmer": 255, "strobe_speed": 120},
          MINIBEAM: {"dimmer": 255, "strobe_speed": 120}, KR: {"shutter": 61, "dimmer": 255},
          ADJ: {"dimmer": 255, "strobe_effect": 150}}
NO_STROBE = {COMPACT: {"strobe_dimmer": 0}, LYRE: {"strobe_speed": 0}, MINIBEAM: {"strobe_speed": 0},
             KR: {"shutter": 35}, ADJ: {"strobe_effect": 0}}


def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") in IDX:
            out.append((int(kv["address"]), int(kv["id"]), kv["name"], kv["model"]))
    return [(fid, nm, mdl) for _, fid, nm, mdl in sorted(out)]       # ordre des adresses DMX


def write_scene(fname, fx, steps, fade=False):
    """steps = [(duree_ms, func(i, model) -> {canal: valeur} ou None)] ; fx = [(id, nom, modele)]."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, mdl) for fid, nm, mdl in fx]
    out += ['  </Fixtures>', '  <Steps>']
    for length, f in steps:
        out.append('    <Step length="%d">' % length)
        for i, (fid, _, mdl) in enumerate(fx):
            ch = f(i, mdl) or {}
            out.append('      <Fixture id="%d">' % fid)
            for name, v in sorted(ch.items(), key=lambda kv: IDX[mdl][kv[0]]):
                fa = ' fade="1"' if fade and name in ("dimmer", "red", "green", "blue") else ""
                out.append('        <Channel index="%d" name="%s" value="%d"%s/>' % (IDX[mdl][name], name, v, fa))
            out.append('      </Fixture>')
        out.append('    </Step>')
    out += ['  </Steps>', '</Scene>']
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


def effects(fx):
    n = len(fx)
    only = lambda models: [x for x in fx if x[2] in models]
    E = []                                     # (ligne, col, titre, fixtures, steps, fade, anime)
    E.append((1, 7, "TOUT_PLEIN_FEU", fx, [(500, lambda i, m: dict(colour(m, WHITE), **NO_STROBE[m]))], False, False))
    E.append((1, 8, "TOUT_NOIR", fx, [(500, lambda i, m: dict(dim(m, 0), **NO_STROBE[m]))], False, False))
    E.append((2, 2, "TOUT_STROBE", fx, [(500, lambda i, m: STROBE[m])], False, False))
    E.append((2, 3, "TOUT_BLINDER", fx, [(80, lambda i, m: colour(m, WHITE)), (80, lambda i, m: dim(m, 0))], False, True))
    picks = [set(random.sample(range(n), max(2, n // 8))) for _ in range(16)]
    E.append((2, 4, "TOUT_FLASH_ALEATOIRE", fx, [(90, (lambda p: lambda i, m: dim(m, 255 if i in p else 0))(p))
                                                 for p in picks], False, True))
    E.append((2, 5, "TOUT_RESPIRATION", fx, [(1500, lambda i, m: dim(m, 255)), (1500, lambda i, m: dim(m, 25))],
              True, True))
    kmb = only((KR, MINIBEAM))
    E.append((2, 7, "PRISME_TOUT", kmb, [(500, lambda i, m: {"prism": 40} if m == KR else {"prism3D": 200})],
              False, False))
    E.append((2, 8, "GOBO_ROTATION_TOUT", kmb, [(500, lambda i, m: {"gobo": 54, "gobo_rotate": 60} if m == KR
                                                    else {"gobo": 200})], False, False))
    E.append((3, 5, "TOUT_CHENILLARD", fx, [(70, (lambda s: lambda i, m: dim(m, 255 if i == s else 0))(s))
                                            for s in range(n)], False, True))
    E.append((3, 6, "TOUT_REMPLISSAGE", fx, [(60, (lambda s: lambda i, m: dim(m, 255 if i <= s else 0))(s))
                                             for s in range(n)] + [(500, lambda i, m: dim(m, 255)),
                                                                   (300, lambda i, m: dim(m, 0))], False, True))
    E.append((3, 7, "TOUT_ALTERNE", fx, [(350, (lambda s: lambda i, m: dim(m, 255 if i % 2 == s else 0))(s))
                                         for s in (0, 1)], False, True))
    W = 12
    E.append((3, 8, "TOUT_VAGUE", fx, [(120, (lambda s: lambda i, m: dim(m, int(127 + 128 * math.cos(
        2 * math.pi * (i / n * 2 - s / W)))))(s)) for s in range(W)], True, True))
    mb, kr = only((MINIBEAM,)), only((KR,))
    E.append((4, 5, "CHASE_MINIBEAM", mb, [(250, (lambda s: lambda i, m: dim(m, 255 if i == s else 0))(s))
                                           for s in range(len(mb))], False, True))
    E.append((4, 6, "CHASE_KRYPTON", kr, [(180, (lambda s: lambda i, m: dim(m, 255 if i == s else 0))(s))
                                          for s in range(len(kr))], False, True))
    E.append((4, 7, "PAIRES_KRYPTON", kr, [(300, (lambda s: lambda i, m: dim(m, 255 if i // 2 == s else 0))(s))
                                           for s in range((len(kr) + 1) // 2)], False, True))
    stars = [set(random.sample(range(n), 1)) for _ in range(20)]
    E.append((4, 8, "TOUT_ETOILES", fx, [(110, (lambda p: lambda i, m: dim(m, 255 if i in p else 0))(p))
                                         for p in stars], False, True))
    E.append((5, 5, "TOUT_ARC_EN_CIEL", fx, [(600, (lambda h: lambda i, m: colour(m, hue(h)))(s / 12))
                                             for s in range(12)], True, True))
    half = n // 2
    E.append((5, 6, "TOUT_POLICE", fx, [(250, (lambda s: lambda i, m: colour(m, (255, 0, 0) if (i < half) == (s == 0)
                                                                              else (0, 0, 255)))(s)) for s in (0, 1)],
              False, True))
    disco = [[hue(random.random()) for _ in range(n)] for _ in range(10)]
    E.append((5, 7, "TOUT_DISCO", fx, [(300, (lambda d: lambda i, m: colour(m, d[i]))(d)) for d in disco], False, True))
    fire = [[((255, random.randint(20, 90), 0), random.randint(120, 255)) for _ in range(n)] for _ in range(12)]
    E.append((5, 8, "TOUT_FEU", fx, [(110, (lambda f: lambda i, m: colour(m, f[i][0], f[i][1]))(f)) for f in fire],
              True, True))
    return E


def button(line, col, fname, title, anim):
    note = (5 - line) * 8 + (col - 1)
    on, off = {1: (3, 1), 2: (3, 1), 3: (49, 50), 4: (53, 54), 5: (5, 6)}[line]
    s = ("line = %d\ncolumn = %d\nname = %s\ntitle = %s\nmasterspeedfader = %d\ntrigger_midi_device = %d\n"
         "trigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\ntrigger_midi_control = 0\n"
         "trigger_midiout_device = %d\ntrigger_midiout_channel = 1\ntrigger_midiout_type = 0\ntrigger_midiout_note = %d\n"
         "trigger_midiout_data = %d\ntrigger_midiout_data_off = %d\n"
         % (line, col, fname, title, 1 if anim else 0, DEVICE, note, DEVICE, note, on, off))
    return s + ("speed_slider = yes\npreset_step = 5\n" if anim else "")


def main():
    if not os.path.isfile(LIVE): sys.exit("add_fx : introuvable : " + LIVE)
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_fx : Sweetlight est ouvert : ferme-le d'abord")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_fx.py"]) != 0:
            sys.exit("add_fx : sauvegarde impossible")
    fx = fixtures()
    for f in os.listdir(SCENES):
        if f.startswith("FXT_"): os.remove(os.path.join(SCENES, f))
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    if not m: sys.exit("add_fx : page %s introuvable" % PAGE)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t))
    seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = FXT_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
            for b in keep}
    new, skipped = [], []
    for line, col, title, sub, steps, fade, anim in effects(fx):
        if (line, col) in busy or not sub:
            skipped.append(title); continue
        f = write_scene("FXT_%s.scex" % title, sub, steps, fade)
        new.append(button(line, col, f, title, anim))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_fx : %d effets ajoutes sur %d machines%s" % (len(new), len(fx),
          (" - non ajoutes (case occupee) : " + ", ".join(skipped)) if skipped else ""))


if __name__ == "__main__":
    main()
