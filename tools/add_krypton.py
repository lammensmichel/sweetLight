#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ajoute les 6 Martin MAC 250 Krypton a un show Sweetlight EXISTANT, sans regenerer le reste.

Pourquoi un script a part : le vrai show (Generaliste) a ete beaucoup retouche a la main dans
Sweetlight (page ADJ, page GOBO, ...) ; generate_page.py reecrit toutes ses pages et effacerait ces
retouches. Ici on AJOUTE seulement, et le script est re-executable : il retire d'abord tout ce qu'il
a deja ajoute (boutons/scenes/generateurs "KR_*", fixtures MAC250_KRYPTON) puis le recree.

Ce qu'il ajoute (meme logique que les autres machines) :
  - 6 fixtures MAC250_KRYPTON (mode 16-bit Extended, 17 canaux) aux adresses KR_ADDR,
    profil assets/fixtures/MAC250_KRYPTON.txt, position dans la vue 2D
  - scenes KR_* : les 13 couleurs de la roue (+ rotation auto), gobos (+ rotation), prisme, focus, strobe, lampe on/off, reset
  - generateurs KR_*.gpj : les 15 courbes pan/tilt de la page MOUVEMENT
  - boutons dans les pages COULEUR, GOBO, MANUEL, STROBE, FX, MOUVEMENT (cases libres), avec MIDI
    APC40 (device = page, note = (5-ligne)*8 + colonne-1, LED) comme generate_page.py
  - vignettes de gobos : assets/gobos/kr_*.png (images officielles du manuel Martin, page 19)

Valeurs DMX : manuel Martin "MAC 250 Krypton/Entour" rev. K, protocole 16-bit Extended.
Sweetlight doit etre FERME (il reecrit live.ini en quittant). Show reel : sauvegarde + commit git
automatiques avant ecriture (tools/save_show.sh).

Usage : python3 tools/add_krypton.py [dossier_du_show]   (defaut : copie de test v2/)
"""
import os, re, sys, shutil, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
ASSETS = os.path.join(REPO, "assets")
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
GEN = os.path.join(BASE, "Editor", "Generator", "projects")
CURVES = os.path.join(BASE, "Editor", "Generator", "curves_pantilt")

# ---------- Fixtures ----------
KR_MODEL = "MAC250_KRYPTON"
KR_ADDR = [281, 298, 315, 332, 349, 366]          # regle sur l'afficheur de chaque Krypton
KR_NAMES = [KR_MODEL] + ["%s #%d" % (KR_MODEL, k) for k in range(2, 7)]
# Canaux du profil (ordre 16-bit Extended, verifie contre le manuel)
KR_CH = ("shutter,dimmer,dimmer_fine,color,color_fine,gobo,gobo_rotate,gobo_urotate,focus,focus_fine,"
         "prism,pan,upan,tilt,utilt,pantilt_speed,effect_speed")
CH = {n: i for i, n in enumerate(KR_CH.split(","))}
KR_OTHER = [c for c in KR_CH.split(",") if c not in ("pan", "upan", "tilt", "utilt", "dimmer")]

# Valeurs DMX (manuel, 16-bit Extended)
SHUTTER_OPEN, LAMP_ON, LAMP_OFF, RESET = 35, 232, 252, 212
STROBE = {"LENT": 72, "MOYEN": 61, "RAPIDE": 50}           # 50 = rapide ... 72 = lent
COLORS = [("BLANC", 0), ("ROUGE", 77), ("ORANGE", 110), ("JAUNE", 22),
          ("VERT", 55), ("BLEU", 99), ("VIOLET", 132), ("ROSE", 44)]   # memes colonnes que COULEUR
# Les 5 autres filtres de la roue (manuel : CTC, Blue 104, Blue 108, Magenta 507, Dark green)
COLORS_EXTRA = [("CTC", 11), ("BLEU_CLAIR", 33), ("BLEU_MOYEN", 66), ("MAGENTA", 88), ("VERT_FONCE", 121)]
COLOR_RGB = {"BLANC": 0xFFFFFF, "ROUGE": 0xFF0000, "ORANGE": 0xFF6400, "JAUNE": 0xFFFF00,
             "VERT": 0x00FF00, "BLEU": 0x0000FF, "VIOLET": 0x8000FF, "ROSE": 0xFF00C8,
             "CTC": 0xFFC882, "BLEU_CLAIR": 0x64B4FF, "BLEU_MOYEN": 0x2864FF, "MAGENTA": 0xFF00FF,
             "VERT_FONCE": 0x008C28}
COLOR_AUTO = 220                                           # roue en rotation continue (CW)
# Gobos en mode "rotation" (43-104) : la rotation se regle ensuite sur gobo_rotate (0-2 = arret)
GOBOS = [("OUVERT", 46, "kr_open")] + [("GOBO%d" % k, v, "kr_g%d" % k)
                                         for k, v in enumerate([54, 62, 69, 77, 85, 93, 100], start=1)]
GOBO_ROT = [("ROT_D_LENT", 15), ("ROT_D_MOYEN", 60), ("ROT_D_RAPIDE", 120), ("ROT_STOP", 0),
            ("ROT_G_LENT", 245), ("ROT_G_MOYEN", 190), ("ROT_G_RAPIDE", 135), ("SECOUE", None)]
PRISM = [("PRISME_OFF", 0), ("PRISME", 84), ("PRISME_ROT_LENT", 75), ("PRISME_ROT_RAPIDE", 25)]
FOCUS = [("FOCUS_LOIN", 0), ("FOCUS_MOYEN", 110), ("FOCUS_PRES", 220)]

# Courbes de la page MOUVEMENT (memes que les lyres/minibeams), amplitude identique
MOVES = [("circle_cw", "CERCLE"), ("eight_small", "HUIT_PETIT"), ("eight", "HUIT"), ("wave", "VAGUE"),
         ("square1_ccw", "CARRE1_INV"), ("square1_cw", "CARRE1"), ("star_ccw", "ETOILE_INV"),
         ("star_cw", "ETOILE"), ("star_small", "ETOILE_PETIT"), ("square2_ccw", "CARRE2_INV"),
         ("square2_cw", "CARRE2"), ("crown_vert", "COURONNE_VERT"), ("crown", "COURONNE"),
         ("star_rev", "ETOILE_REV")]
PAN_SCALE, TILT_SCALE = 0.15, 0.35       # = generate_page.py
KR_PAN_OFFSET, KR_TILT_OFFSET = 0, 0     # orientation reelle des Krypton : a caler en direct

# ---------- LED APC40 (= generate_page.py) ----------
APC = {"blanc": (3, 1), "rouge": (5, 6), "orange": (8, 61), "jaune": (11, 18), "vert": (21, 23),
       "bleu": (3, 1), "violet": (49, 50), "rose": (53, 54)}
LINE_LED = {1: APC["blanc"], 2: APC["bleu"], 3: APC["violet"], 4: APC["rose"], 5: APC["blanc"]}
# device MIDI = page du pont APC40 (DJ LIVE 0, COULEUR 1, GOBO 2, MANUEL 3, STROBE 4, FX 5, MOUVEMENT 6)
PAGE_DEVICE = {"COULEUR": 1, "GOBO": 2, "MANUEL": 3, "STROBE": 4, "FX": 5, "MOUVEMENT": 6}


def die(msg):
    sys.exit("add_krypton : " + msg)


def chan(name, val):
    return '        <Channel index="%d" name="%s" value="%d"/>' % (CH[name], name, val)


def write_scene(fname, ids, chans):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, KR_MODEL) for fid, nm in ids]
    out += ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
    for fid, _ in ids:
        out += ['      <Fixture id="%d">' % fid] + [chan(n, v) for n, v in chans] + ['      </Fixture>']
    out += ['    </Step>', '  </Steps>', '</Scene>']
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


def parse_gcv(path):
    d = {"Transition": "0", "Duration": "50", "Shift": "0.0"}; pts = []
    for line in open(path, encoding="utf-8", errors="replace").read().splitlines():
        if "=" not in line: continue
        k, v = [x.strip() for x in line.split("=", 1)]
        if k.startswith("Point_"): pts.append((k, v))
        elif k in d: d[k] = v
    return d, pts


def write_gpj(curve, out_name, gen):
    d, pts = parse_gcv(os.path.join(CURVES, curve + ".gcv"))
    sc = []
    for k, v in pts:
        x, y = (int(a) for a in v.split(","))
        sc.append((k, "%d,%d" % (min(max(round(32768 + (x - 32768) * PAN_SCALE), 0), 65535),
                                 min(max(round(32768 + (y - 32768) * TILT_SCALE), 0), 65535))))
    L = ["[Params]", "PanTiltShift = 0.0", "ExplodePanTilt = 0", "GroupRGB = 0", "FanPanOffset = 0", "FanTiltOffset = 0"]
    for n, (fid, dmx, name) in enumerate(gen):
        L += ["[Fixture_%d]" % n, "ID = %d" % fid, "Name = %s" % name, "DMX = %d" % dmx, "Channels = %s" % KR_CH,
              "ReversePan = 0", "ReverseTilt = 0", "OffsetPan = %d" % KR_PAN_OFFSET,
              "OffsetTilt = %d" % KR_TILT_OFFSET, "ZoomPan = 0", "ZoomTilt = 0", "ExplodeIndex = 0"]
    L += ["[Pan/Tilt/uPan/uTilt]", "Selected = 1", "CurveName = %s" % curve, "Transition = %s" % d["Transition"],
          "Duration = %s" % d["Duration"], "Shift = %s" % d["Shift"]] + ["%s = %s" % p for p in sc]
    for ch in KR_OTHER:
        L += ["[%s]" % ch, "Selected = 0", "CurveName = Default Curve", "Transition = 0", "Duration = 50",
              "Shift = 0.0", "Point_0 = 0,65535", "Point_1 = 65535,65535"]
    os.makedirs(GEN, exist_ok=True)
    open(os.path.join(GEN, out_name + ".gpj"), "w", encoding="utf-8").write("﻿\n" + "\n".join(L) + "\n")
    return out_name + ".gpj"


# ---------- fixtures.ini ----------
def ini_blocks(text):
    """[(section, corps)] dans l'ordre ; le texte avant la 1re section est ignore (BOM)."""
    return re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", text)


def update_fixtures():
    p = os.path.join(BASE, "fixtures.ini")
    raw = open(p, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    first = re.search(r"(?m)^\[", txt)
    preamble = txt[:first.start()] if first else txt          # garde l'en-tete tel quel
    blocks = [(s, b) for s, b in ini_blocks(txt) if f"model = {KR_MODEL}\n" not in b]
    ids = [int(m) for _, b in blocks for m in re.findall(r"(?m)^id = (\d+)", b)]
    used = []
    for _, b in blocks:
        a = re.search(r"(?m)^address = (\d+)", b)
        if a: used.append(int(a.group(1)))
    next_id = max(ids + [1790000000]) + 1
    kr = []
    out = []
    n = 0
    for s, b in blocks:                     # seules les sections FixtureN sont renumerotees
        if re.fullmatch(r"Fixture\d+", s):
            n += 1; out.append("[Fixture%d]\n%s" % (n, b))
        else:
            out.append("[%s]\n%s" % (s, b))
    for k, (addr, name) in enumerate(zip(KR_ADDR, KR_NAMES)):
        if any(addr <= u < addr + 17 for u in used): die("adresse %d deja occupee dans fixtures.ini" % addr)
        n += 1; fid = next_id + k; kr.append((fid, name, addr))
        out.append("[Fixture%d]\naddress = %d\nname = %s\nmodel = %s\nquantity = 1\ngroup = \nid = %d\n"
                   "offset_pan = 0\noffset_tilt = 0\nzoom_pan = 0\nzoom_tilt = 0\n" % (n, addr, name, KR_MODEL, fid))
    open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + (preamble + "".join(out)).encode("utf-8"))
    os.makedirs(os.path.join(BASE, "fixtures"), exist_ok=True)
    shutil.copy(os.path.join(ASSETS, "fixtures", KR_MODEL + ".txt"), os.path.join(BASE, "fixtures", KR_MODEL + ".txt"))
    # vue 2D : une rangee sous les autres machines
    v2 = os.path.join(BASE, "Editor", "2DView", "fixtures.ini")
    if os.path.isfile(v2):
        r2 = open(v2, "rb").read(); bom2 = r2.startswith(b"\xef\xbb\xbf")
        t = r2.decode("utf-8-sig")
        t = re.sub(r"(?ms)^\[%s(?: #\d)?\]\n.*?(?=^\[|\Z)" % re.escape(KR_MODEL), "", t)
        t = t.rstrip("\n") + "\n" + "".join("[%s]\nPosition = %d,%d\n" % (nm, 120 + 110 * k, 420)
                                             for k, nm in enumerate(KR_NAMES))
        open(v2, "wb").write((b"\xef\xbb\xbf" if bom2 else b"") + t.encode("utf-8"))
    return kr


# ---------- live.ini ----------
def button_block(page, num, line, col, fname, title, rgb=None, img=None, speed=False):
    dev = PAGE_DEVICE[page]
    note = (5 - line) * 8 + (col - 1)
    word = next((w for w in APC if w in title.lower()), None)
    on, off = APC[word] if word else LINE_LED[line]
    L = ["line = %d" % line, "column = %d" % col, "name = %s" % fname, "title = %s" % title]
    if img: L.append("imgpath = %s" % img)
    if rgb is not None: L.append("color = %d" % rgb)
    L.append("masterspeedfader = %d" % (1 if speed else 0))
    L += ["trigger_midi_device = %d" % dev, "trigger_midi_channel = 1", "trigger_midi_type = 0",
          "trigger_midi_note = %d" % note, "trigger_midi_control = 0", "trigger_midiout_device = %d" % dev,
          "trigger_midiout_channel = 1", "trigger_midiout_type = 0", "trigger_midiout_note = %d" % note,
          "trigger_midiout_data = %d" % on, "trigger_midiout_data_off = %d" % off]
    if speed: L += ["speed_slider = yes", "preset_step = 5"]
    return L


def update_live(adds):
    """adds = {page: [(line, col, fname, title, rgb, img, speed)]}. Retire les boutons KR_* existants
    de chaque page, verifie que les cases sont libres, ajoute, renumerote."""
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig", errors="replace")
    for page, items in adds.items():
        m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % re.escape(page), text)
        if not m: die("page %s introuvable dans live.ini" % page)
        pn = m.group(1)
        start = m.start()
        nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(text, m.end())
        end = nxt.start() if nxt else len(text)
        seg = text[start:end]
        head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
        btns = re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg)
        keep = [b for b in btns if not re.search(r"(?m)^name = KR_", b)]
        busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
                for b in keep}
        new = []
        for line, col, fname, title, rgb, img, speed in items:
            if (line, col) in busy: die("page %s : case ligne %d colonne %d deja occupee" % (page, line, col))
            new.append("\n".join(button_block(page, 0, line, col, fname, title, rgb, img, speed)) + "\n")
        allb = keep + new
        head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
        seg2 = "[page%s]\n%s" % (pn, head) + "".join("[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1))
        text = text[:start] + seg2 + text[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))


def main():
    for p in (LIVE, os.path.join(BASE, "fixtures.ini"), CURVES):
        if not os.path.exists(p): die("introuvable : " + p)
    if subprocess.run(["pgrep", "-f", "TheLightingController.app"], capture_output=True).returncode == 0 \
            and os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController"))):
        die("Sweetlight est ouvert : ferme-le d'abord (il reecrit live.ini en quittant)")
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_krypton.py"]) != 0:
            die("sauvegarde impossible : rien n'a ete modifie")

    # menage des ajouts precedents
    for d, pre in ((SCENES, "KR_"), (GEN, "KR_")):
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.startswith(pre): os.remove(os.path.join(d, f))

    kr = update_fixtures()
    ids = [(fid, nm) for fid, nm, _ in kr]
    gen = [(fid, addr - 1, nm) for fid, nm, addr in kr]
    gobo_img = lambda n: os.path.join(ASSETS, "gobos", n + ".png")
    icon = lambda n: os.path.join(ASSETS, "icons", n)
    move_img = lambda c: os.path.join(ASSETS, "moves", c + ".png")
    on = [("shutter", SHUTTER_OPEN), ("dimmer", 255), ("dimmer_fine", 0)]
    adds = {p: [] for p in PAGE_DEVICE}

    # COULEUR : ligne 5 = les 8 couleurs (memes colonnes que les autres machines) ;
    # ligne 4 col 4-8 = les 5 autres filtres de la roue (toute la roue est donc disponible)
    for c, (nm, v) in enumerate(COLORS, start=1):
        f = write_scene("KR_COULEUR_%s.scex" % nm, ids, on + [("color", v), ("color_fine", 0)])
        adds["COULEUR"].append((5, c, f, "KR_COULEUR_%s" % nm, COLOR_RGB[nm], None, False))
    for c, (nm, v) in enumerate(COLORS_EXTRA, start=4):
        f = write_scene("KR_COULEUR_%s.scex" % nm, ids, on + [("color", v), ("color_fine", 0)])
        adds["COULEUR"].append((4, c, f, "KR_COULEUR_%s" % nm, COLOR_RGB[nm], None, False))

    # GOBO : ligne 2 = ouvert + 7 gobos (vraies images) ; ligne 3 = rotations
    for c, (nm, v, im) in enumerate(GOBOS, start=1):
        f = write_scene("KR_%s.scex" % nm, ids, [("gobo", v)])
        adds["GOBO"].append((2, c, f, "KR_%s" % nm, None, gobo_img(im), False))
    for c, (nm, v) in enumerate(GOBO_ROT, start=1):
        chans = [("gobo", 165)] if v is None else [("gobo_rotate", v), ("gobo_urotate", 0)]  # 165 = gobo 3 secoue
        f = write_scene("KR_GOBO_%s.scex" % nm, ids, chans)
        adds["GOBO"].append((3, c, f, "KR_GOBO_%s" % nm, None, icon("rotate.png"), False))

    # MANUEL : ligne 3 = prisme ; ligne 4 = focus
    for c, (nm, v) in enumerate(PRISM, start=1):
        f = write_scene("KR_%s.scex" % nm, ids, [("prism", v)])
        adds["MANUEL"].append((3, c, f, "KR_%s" % nm, None, None, False))
    for c, (nm, v) in enumerate(FOCUS, start=1):
        f = write_scene("KR_%s.scex" % nm, ids, [("focus", v), ("focus_fine", 0)])
        adds["MANUEL"].append((4, c, f, "KR_%s" % nm, None, None, False))

    # STROBE : ligne 4 = lent / moyen / rapide (comme les 3 autres familles)
    for c, nm in enumerate(["LENT", "MOYEN", "RAPIDE"], start=1):
        f = write_scene("KR_STROBE_%s.scex" % nm, ids, [("shutter", STROBE[nm]), ("dimmer", 255)])
        adds["STROBE"].append((4, c, f, "KR_STROBE_%s" % nm, None, icon("strobe.png"), False))

    # FX : ligne 5 = lampe (decharge : allumer ~5 s avant usage), reset, noir, roue en rotation
    for c, (nm, chans, ic) in enumerate([("LAMPE_ON", [("shutter", LAMP_ON)], "lamp_on.png"),
                                         ("LAMPE_OFF", [("shutter", LAMP_OFF)], "lamp_off.png"),
                                         ("RESET", [("shutter", RESET)], None),
                                         ("NOIR", [("shutter", 0), ("dimmer", 0)], None),
                                         ("COULEUR_AUTO", on + [("color", COLOR_AUTO)], None)], start=1):
        f = write_scene("KR_%s.scex" % nm, ids, chans)
        adds["FX"].append((5, c, f, "KR_%s" % nm, None, icon(ic) if ic else None, False))

    # MOUVEMENT : lignes 4-5 = les 14 courbes + position centre
    for k, (curve, nm) in enumerate(MOVES):
        f = write_gpj(curve, "KR_" + nm, gen)
        adds["MOUVEMENT"].append((4 + k // 8, 1 + k % 8, f, "KR_" + nm, None, move_img(curve), True))
    f = write_scene("KR_CENTRE.scex", ids, [("pan", 128), ("upan", 0), ("tilt", 128), ("utilt", 0),
                                            ("pantilt_speed", 0)])
    adds["MOUVEMENT"].append((5, 7, f, "KR_CENTRE", None, None, False))

    update_live(adds)
    n = sum(len(v) for v in adds.values())
    missing = [p for v in adds.values() for (_, _, _, _, _, im, _) in v if im and not os.path.exists(im)]
    print("add_krypton : %d Krypton (adresses %s), %d boutons ajoutes dans %s" %
          (len(kr), ", ".join(map(str, KR_ADDR)), n, BASE))
    if missing: print("  images introuvables :", sorted(set(missing)))


if __name__ == "__main__":
    main()
