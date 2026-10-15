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
  - scenes KR_* : couleurs de la roue (8 ici + 5 sur COULEUR+), gobos (+ rotation), prisme, focus, strobe, lampe on/off, reset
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
KR_ADDR = [277, 294, 311, 328, 345, 362]          # regle sur l'afficheur de chaque Krypton
KR_NAMES = [KR_MODEL] + ["%s #%d" % (KR_MODEL, k) for k in range(2, 7)]
# Canaux du profil (ordre 16-bit Extended, verifie contre le manuel)
KR_CH = ("shutter,dimmer,dimmer_fine,color,color_fine,gobo,gobo_rotate,gobo_urotate,focus,focus_fine,"
         "prism,pan,upan,tilt,utilt,pantilt_speed,effect_speed")
CH = {n: i for i, n in enumerate(KR_CH.split(","))}
KR_OTHER = [c for c in KR_CH.split(",") if c not in ("pan", "upan", "tilt", "utilt", "dimmer")]

# Valeurs DMX (manuel, 16-bit Extended)
SHUTTER_OPEN, LAMP_ON, LAMP_OFF, RESET = 35, 232, 252, 212
LAMP_STEP_MS = 5000                       # une lampe toutes les 5 s (recommandation Martin)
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
# Boutons-faders relies a un fader physique de l'APC40 : titre -> (canal MIDI, controle). Les faders
# de piste envoient le CC 7 sur le canal 1-8 ; le 8 est libre (3-7 : hazer, rotation, arc-en-ciel).
FADER_CC = {"KR_FOCUS": (8, 7)}
APC_DEVICE = 7                           # l'APC40 lui-meme dans la liste MIDI de Sweetlight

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


def write_scene_steps(fname, ids, steps):
    """steps = [(duree_ms, [canaux de la machine 0, canaux de la machine 1, ...])]."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, KR_MODEL) for fid, nm in ids]
    out += ['  </Fixtures>', '  <Steps>']
    for length, per in steps:
        out.append('    <Step length="%d">' % length)
        for (fid, _), chans in zip(ids, per):
            out += ['      <Fixture id="%d">' % fid] + [chan(n, v) for n, v in chans] + ['      </Fixture>']
        out.append('    </Step>')
    out += ['  </Steps>', '</Scene>']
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
    if title in FADER_CC:                     # bouton-fader pilote par un fader physique de l'APC40
        ch, cc = FADER_CC[title]
        L = [l for l in L if not l.startswith(("trigger_midi", "masterspeedfader"))]
        L += ["trigger_midi_device = %d" % APC_DEVICE, "trigger_midi_channel = %d" % ch, "trigger_midi_type = 1",
              "trigger_midi_note = %d" % cc, "trigger_midi_control = 0", "trigger_midiout_device = %d" % APC_DEVICE,
              "trigger_midiout_channel = %d" % ch, "trigger_midiout_type = 1", "trigger_midiout_note = %d" % cc,
              "trigger_midiout_data = -1", "trigger_midiout_data_off = -1", "fade_in = yes", "fader = yes",
              "preset_step = 128"]
    return L


# Boutons existants deplaces pour que la ligne Krypton soit sous les autres machines (COULEUR L4)
# et que les deux blocs de 4 colonnes de Sweetlight aient 5 rangees pleines (une ligne vide dans un
# bloc fait disparaitre les lignes en dessous a l'affichage).
MOVE_EXISTING = {("COULEUR", n + ".gpj"): 5 for n in ("COMPACT_ARC_EN_CIEL", "LYRE_ARC_EN_CIEL", "MINIBEAM_ARC_EN_CIEL")}


def fixtures_of(model):
    txt = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    fx = []
    for _, b in ini_blocks(txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == model: fx.append((int(kv.get("address", 0)), int(kv["id"]), kv["name"]))
    return [(fid, nm) for _, fid, nm in sorted(fx)]


def write_scene_model(fname, model, fixtures, chans_xml):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, model) for fid, nm in fixtures]
    out += ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
    for fid, _ in fixtures:
        out += ['      <Fixture id="%d">' % fid] + chans_xml + ['      </Fixture>']
    out += ['    </Step>', '  </Steps>', '</Scene>']
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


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
        # Reorganisation (page COULEUR) : les boutons existants listes dans MOVE_EXISTING changent
        # de ligne (une seule fois : s'ils sont deja a la nouvelle place, rien ne change). Leur MIDI
        # n'est pas lie a la position (appris sur un fader de l'APC40), il reste tel quel.
        for k, b in enumerate(keep):
            nm = re.search(r"(?m)^name = (.*)$", b).group(1)
            if (page, nm) in MOVE_EXISTING:
                keep[k] = re.sub(r"(?m)^line = \d+", "line = %d" % MOVE_EXISTING[(page, nm)], b, count=1)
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


def check_gaps():
    """Sweetlight affiche une page en 2 blocs de 4 colonnes ; dans un bloc, une ligne vide entre deux
    lignes occupees fait disparaitre les lignes du dessous. Signale ces trous (toutes les pages)."""
    t = open(LIVE, encoding="utf-8-sig").read()
    sec = re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", t)
    names = {n: re.search(r"(?m)^name = (.*)$", b).group(1) for n, b in sec if re.fullmatch(r"page\d+", n)}
    lines = {}
    for n, b in sec:
        m = re.fullmatch(r"(page\d+)_button\d+", n)
        if m:
            ln = int(re.search(r"(?m)^line = (\d+)", b).group(1)); col = int(re.search(r"(?m)^column = (\d+)", b).group(1))
            lines.setdefault((names[m.group(1)], 0 if col <= 4 else 1), set()).add(ln)
    for (page, blk), ls in sorted(lines.items()):
        holes = [l for l in range(1, max(ls)) if l not in ls]
        if holes:
            print("  attention : page %s, colonnes %s : ligne(s) %s vide(s) -> les lignes en dessous ne "
                  "s'afficheront pas dans Sweetlight" % (page, "1-4" if blk == 0 else "5-8", holes))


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

    # COULEUR : L1-L3 Compact/Lyres/Minibeams (existants), L4 = Krypton (8 couleurs, memes
    # colonnes), L5 = arc-en-ciel existants (deplaces, cf MOVE_EXISTING) + Krypton auto + NOIR par
    # famille. Les 5 autres filtres du Krypton sont sur COULEUR+ (tools/add_couleur_plus.py).
    for c, (nm, v) in enumerate(COLORS, start=1):
        f = write_scene("KR_COULEUR_%s.scex" % nm, ids, on + [("color", v), ("color_fine", 0)])
        adds["COULEUR"].append((4, c, f, "KR_COULEUR_%s" % nm, COLOR_RGB[nm], None, False))
    f = write_scene("KR_COULEUR_AUTO.scex", ids, on + [("color", COLOR_AUTO)])
    adds["COULEUR"].append((5, 4, f, "KR_COULEUR_AUTO", None, None, False))
    # NOIR par famille (fichiers KR_NOIR_* : geres par ce script comme tout ce qui commence par KR_)
    x = lambda i, n: '        <Channel index="%d" name="%s" value="0"/>' % (i, n)
    for c, (model, title, chans) in enumerate([
            ("JB systems Accu-Compact", "COMPACT_NOIR", [x(0, "dimmer")]),
            ("Lyre Ali express", "LYRE_NOIR", [x(6, "dimmer")]),
            ("minibeamstpotled", "MINIBEAM_NOIR", [x(5, "dimmer")])], start=5):
        fx = fixtures_of(model)
        if fx:
            f = write_scene_model("KR_NOIR_%s.scex" % title.split("_")[0], model, fx, chans)
            adds["COULEUR"].append((5, c, f, title, 0, None, False))
    f = write_scene("KR_NOIR.scex", ids, [("shutter", 0), ("dimmer", 0)])
    adds["COULEUR"].append((5, 8, f, "KR_NOIR", 0, None, False))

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
    # Focus : un bouton-FADER (comme HAZER_FOG_STEP) - scene a 2 pas, le curseur glisse de l'un a
    # l'autre : pres (2 m, 255) -> loin (infini, 0). Pilote par le fader de piste 8 de l'APC40.
    f = write_scene_steps("KR_FOCUS.scex", ids, [(500, [[("focus", 255), ("focus_fine", 255)] for _ in ids]),
                                                 (500, [[("focus", 0), ("focus_fine", 0)] for _ in ids])])
    adds["MANUEL"].append((4, 1, f, "KR_FOCUS", None, None, False))

    # STROBE : ligne 4 = lent / moyen / rapide (comme les 3 autres familles)
    for c, nm in enumerate(["LENT", "MOYEN", "RAPIDE"], start=1):
        f = write_scene("KR_STROBE_%s.scex" % nm, ids, [("shutter", STROBE[nm]), ("dimmer", 255)])
        adds["STROBE"].append((4, c, f, "KR_STROBE_%s" % nm, None, icon("strobe.png"), False))

    # LAMPE (manuel Martin, "Lamp power") : lamp-on = 228-237 sur le canal 1 ; ne JAMAIS allumer
    # plusieurs lampes a la fois (pic de courant : disjoncteur / lampes qui ne s'allument pas) -> une
    # lampe toutes les 5 s, puis obturateur ouvert. Lamp-off et reset : a MAINTENIR 5 s ; une lampe
    # eteinte ne se rallume pas avant 8 min. Encore mieux : menu du Krypton ALON = DMX (allumage auto,
    # decale selon l'adresse). Pas de fader Vitesse sur ces scenes (le timing doit rester exact).
    steps = []
    for k in range(len(ids)):
        steps.append((LAMP_STEP_MS, [[("shutter", LAMP_ON if j == k else SHUTTER_OPEN)] for j in range(len(ids))]))
    steps.append((60000, [[("shutter", SHUTTER_OPEN)] for _ in ids]))
    lamp = [("LAMPE_ON", write_scene_steps("KR_LAMPE_ON.scex", ids, steps), "lamp_on.png", "KR_LAMPE_ON"),
            ("LAMPE_OFF", write_scene("KR_LAMPE_OFF.scex", ids, [("shutter", LAMP_OFF)]), "lamp_off.png",
             "KR_LAMPE_OFF_5s"),
            ("RESET", write_scene("KR_RESET.scex", ids, [("shutter", RESET)]), None, "KR_RESET_5s")]
    # FX ligne 5 : lampe, reset, noir ; MANUEL ligne 5 : les memes boutons lampe (reglages de la machine)
    for c, (nm, f, ic, title) in enumerate(lamp, start=1):
        adds["FX"].append((5, c, f, title, None, icon(ic) if ic else None, False))
        adds["MANUEL"].append((5, c, f, title, None, icon(ic) if ic else None, False))
    f = write_scene("KR_NOIR.scex", ids, [("shutter", 0), ("dimmer", 0)])
    adds["FX"].append((5, 4, f, "KR_NOIR", None, None, False))

    # MOUVEMENT : 14 courbes + centre dans les cases libres, en remplissant d'abord la ligne 3 du
    # bloc gauche (vide chez toi : sinon les lignes 4-5 de ce bloc ne s'affichent pas)
    cells = [(3, 1), (3, 2), (3, 3), (3, 4), (3, 6)] + [(4, c) for c in range(1, 9)] + [(5, 1), (5, 5)]   # centre en (5,5) : les 2 blocs ont 5 rangees
    for k, (curve, nm) in enumerate(MOVES):
        f = write_gpj(curve, "KR_" + nm, gen)
        adds["MOUVEMENT"].append(cells[k] + (f, "KR_" + nm, None, move_img(curve), True))
    f = write_scene("KR_CENTRE.scex", ids, [("pan", 128), ("upan", 0), ("tilt", 128), ("utilt", 0),
                                            ("pantilt_speed", 0)])
    adds["MOUVEMENT"].append(cells[len(MOVES)] + (f, "KR_CENTRE", None, None, False))

    update_live(adds)
    check_gaps()
    n = sum(len(v) for v in adds.values())
    missing = [p for v in adds.values() for (_, _, _, _, _, im, _) in v if im and not os.path.exists(im)]
    print("add_krypton : %d Krypton (adresses %s), %d boutons ajoutes dans %s" %
          (len(kr), ", ".join(map(str, KR_ADDR)), n, BASE))
    if missing: print("  images introuvables :", sorted(set(missing)))


if __name__ == "__main__":
    main()
