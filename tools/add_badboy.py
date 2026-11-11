#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page BAD BOY : tout pour piloter les PRG Bad Boy Spot (fixture "prg", 42 canaux), ajoutee a un
show EXISTANT sans toucher aux autres pages.

La page depasse la grille de l'APC40 (16 lignes x 8) : les lignes 1-5 sont sur les pads de l'APC40,
les lignes 6-12 seulement a l'ecran (pas de MIDI).
  APC40  L1  roue gobos 1 : OUVERT + 7 gobos (vraies images PRG)
         L2  roue gobos 2 : OUVERT + 7 gobos
         L3  rotation gobo 1 et 2 (droite, gauche, stop), ARC-EN-CIEL, FROST
         L4  ALLUMER, CERCLE, HUIT, VAGUE, STROBE moyen/rapide, PULSE, NOIR
         L5  8 couleurs favorites (peignes CMY), juste au-dessus du reste de la palette
  ecran  L6  blancs du plus chaud au plus froid (CTO ... CTB)
         L7  rouges/oranges/jaunes   L8 verts/bleus   L9 violets/roses (cercle chromatique d'affilee)
         L10 roue de couleurs (filtres verre d'origine) + defilement
         L11 effets couleur (arc-en-ciel, pastel, coucher de soleil, chaud/froid, police, scintille, flash, stop)
         L12 faisceau : ZOOM, NETTETE, IRIS, FROST (curseurs = knobs 1-4 de l'APC40), centre, roues qui defilent
         L13 strobe, rotations rapides, lampe, reset
         L14-L16 mouvements : toutes les formes du show + grandes amplitudes (vignette "x2")

Valeurs DMX : doc PRG "Bad Boy Spot DMX Mapping" ; jeux de gobos et de filtres : "Bad Boy Standard
Load" / "Bad Boy CMY Spot Gobo Wheels" (vignettes assets/gobos/bb_*.png). Points cles :
  - CMY = 3 peignes : 0 = ouvert, 255 = sature ; C retire le rouge, M le vert, Y le bleu.
    Les teintes ci-dessous visent les gelatines classiques (references Lee entre parentheses) ;
  - iris 0 = ferme, 255 = ouvert -> chaque scene de lumiere ouvre l'iris (Sweetlight envoie 0 aux
    canaux qu'aucune scene ne pilote, pas de valeur par defaut par canal) ;
  - canaux "Control" des roues : 0 = continu, 20-39 = rotation, 40-49 flash aleatoire, 50+ flash ;
  - canal 42 (control) : valeur a tenir >= 3 s puis 0 (lampe 30 = ON, 20 = OFF, 10 = reset).
Les fixtures sont lues dans fixtures.ini (modele "prg") : ajouter des Bad Boy dans Sweetlight puis
relancer le script suffit.

MIDI : port du pont "SweetLight-P10-BAD BOY" = 11e peripherique de Sweetlight (index SL_DEVICE = 10 :
P1..P7 = 0..6, APC40 = 7, COULEUR+ = 8, PAR ADJ = 9). Le script l'ajoute a param.ini et a
apc40_bridge/pages.json. Onglet : bouton Scene Launch 1 de l'APC40 (note 82, canal 1).

Usage : python3 tools/add_badboy.py [dossier_du_show]   (defaut : copie v2/)
Sur le show reel : si Sweetlight est ouvert, le script le FERME proprement, sauvegarde, applique,
commite le show puis le RELANCE.
"""
import json, os, re, sys, subprocess, time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
ICONS = os.path.join(REPO, "assets", "icons")
GOBO_IMG = os.path.join(REPO, "assets", "gobos")
MOVES_IMG = os.path.join(REPO, "assets", "moves")
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
GEN = os.path.join(BASE, "Editor", "Generator", "projects")
CURVES = os.path.join(BASE, "Editor", "Generator", "curves_pantilt")
PARAM = os.path.expanduser("~/TheLightingController/param.ini")
BRIDGE_PAGES = os.path.join(REPO, "apc40_bridge", "pages.json")

PAGE, MODEL = "BAD BOY", "prg"
# Patch : 14 Bad Boy en Art-Net, 7 par univers, memes adresses dans chaque univers (1, 43, ... 253).
# Sweetlight compte les adresses a la suite : univers 2 = 513-1024, univers 3 = 1025-1536.
BB_ADDR = [base + 42 * k for base in (513, 1025) for k in range(7)]
BB_NAMES = ["PRG Bad Boy"] + ["PRG Bad Boy #%d" % k for k in range(2, len(BB_ADDR) + 1)]
# anciens noms (avant le 2026-10-22) : la machine k garde son id, son IP et sa place dans la vue 2D
BB_OLD_NAMES = [MODEL] + ["%s #%d" % (MODEL, k) for k in range(2, len(BB_ADDR) + 1)]
UNIVERSES = 3                                      # nombre d'univers logiciels de Sweetlight
BB_ARTNET_IP = "10.10.10.10"                       # IP Art-Net (choisie par Michel dans Sweetlight) ;
                                                   # une machine qui a deja la sienne la garde
LAMP_STEP_MS = 3000                                # une lampe toutes les 3 s (pic de courant)
SL_DEVICE, PORT = 10, "SweetLight-P10-BAD BOY"
TAB_NOTE, TAB_CH, TAB_LED_ON = 82, 1, 21           # Scene Launch 1, LED verte quand l'onglet est actif
APC_DEVICE = 7                                     # l'APC40 lui-meme dans la liste MIDI de Sweetlight
APC_LINES = 5                                      # lignes 1-5 = pads de l'APC40 ; au-dela : ecran seul
KNOB = {"BB_ZOOM": 16, "BB_NETTETE": 17, "BB_IRIS": 18, "BB_FROST": 19}   # knobs du haut (CC 16-23, canal 1)

CH = ("dimmer,udimmer,pan,upan,tilt,utilt,cyan,ucyan,Cyan Control,yellow,uyellow,Yellow Control,"
      "magenta,umagenta,Magenta Control,color,ucolor,Designer Control,gobo,ugobo,Gobo1 Control,"
      "gobo_rotate,gobo_urotate,Index1 Control,gobo2,ugobo2,Gobo2 Control,gobo_rotate2,gobo_urotate2,"
      "Index2 Control,zoom,uzoom,focus,ufocus,iris,uiris,shutter,frost,focus_time,color_time,beam_time,control")
IDX = {n: i for i, n in enumerate(CH.split(","))}
OTHER = [c for c in CH.split(",") if c not in ("pan", "upan", "tilt", "utilt")]

ON = [("dimmer", 255), ("udimmer", 255), ("iris", 255), ("uiris", 255), ("shutter", 0)]   # 0-9 = ouvert

# Palette CMY (cyan, magenta, jaune) - a affiner a l'oeil sur la machine
CMY = {
    # blancs / temperatures
    "BLANC": (0, 0, 0), "CTO_QUART": (0, 10, 40), "CTO_DEMI": (0, 22, 80), "CTO_3200K": (0, 45, 150),
    "BASTARD": (0, 50, 70), "PAILLE": (0, 12, 100), "CTB_DEMI": (55, 15, 0), "CTB": (115, 30, 0),
    # chauds
    "JAUNE": (0, 0, 255), "OR": (0, 70, 255), "AMBRE": (0, 110, 255), "ORANGE": (0, 150, 255),
    "FLAMME": (0, 215, 255), "ROUGE": (0, 255, 255), "ROSE": (0, 210, 70), "ROSE_PALE": (0, 95, 40),
    # froids
    "MAGENTA": (0, 255, 0), "VIOLET": (140, 255, 0), "LAVANDE": (55, 95, 0), "BLEU_CONGO": (235, 255, 0),
    "BLEU": (255, 190, 0), "BLEU_ACIER": (70, 15, 0), "CYAN": (255, 0, 0), "TURQUOISE": (255, 0, 70),
    # verts
    "VERT": (255, 0, 255), "VERT_LIME": (90, 0, 255), "VERT_JADE": (255, 0, 140),
    # complements pour des rangees pleines
    "ROUGE_SANG": (70, 255, 255), "CORAIL": (0, 130, 170), "INDIGO": (185, 255, 0),
    "FUCHSIA": (0, 255, 90), "ROSE_BONBON": (0, 120, 60),
}
LEE = {"CTO_QUART": "L206", "CTO_DEMI": "L205", "CTO_3200K": "L204", "BASTARD": "L162", "PAILLE": "L103",
       "CTB_DEMI": "L202", "CTB": "L201", "JAUNE": "L101", "OR": "L021", "AMBRE": "L020", "ORANGE": "L105",
       "FLAMME": "L164", "ROUGE": "L106", "ROSE": "L128", "ROSE_PALE": "L036", "MAGENTA": "L113",
       "VIOLET": "L126", "LAVANDE": "L136", "BLEU_CONGO": "L181", "BLEU": "L119", "BLEU_ACIER": "L117",
       "CYAN": "L118", "TURQUOISE": "L116", "VERT": "L139", "VERT_LIME": "L088", "VERT_JADE": "L124"}
FAVORITES = ["BLANC", "CTO_3200K", "AMBRE", "ROUGE", "MAGENTA", "BLEU_CONGO", "CYAN", "VERT"]
# L6 blancs du plus chaud au plus froid, puis L7-L9 = le cercle chromatique d'affilee
ROWS_CMY = [["CTO_3200K", "BASTARD", "CTO_DEMI", "PAILLE", "CTO_QUART", "BLANC", "CTB_DEMI", "CTB"],
            ["ROUGE_SANG", "ROUGE", "FLAMME", "CORAIL", "ORANGE", "AMBRE", "OR", "JAUNE"],
            ["VERT_LIME", "VERT", "VERT_JADE", "TURQUOISE", "CYAN", "BLEU_ACIER", "BLEU", "BLEU_CONGO"],
            ["INDIGO", "VIOLET", "LAVANDE", "MAGENTA", "FUCHSIA", "ROSE", "ROSE_BONBON", "ROSE_PALE"]]
# Roue de couleurs d'origine (filtres verre, doc PRG) : positions 8192 x n -> octet fort 32 x n
DESIGNER = [("ROUGE_PROFOND", 32, 0xB00000), ("TURQUOISE_VERRE", 64, 0x00C8C8), ("CTO_VERRE", 96, 0xFFB060),
            ("MOINS_VERT", 128, 0xFFD0F0), ("MAGENTA_ROSE", 160, 0xFF40A0), ("VERT_VERRE", 192, 0x00B040),
            ("UV", 224, 0x5000FF)]
# Gobos (doc PRG, mode continu) : positions 16 bits
GOBO_POS = [7641, 16023, 24398, 32768, 41142, 49511, 57894]
W1 = ["JUST_HOLES", "PENCIL_DUST", "PINHOLE", "LESS_SQUARES", "RUBBERBAND", "CRACKLE", "CARDBOARD"]
W2 = ["BRAMBLE", "TRIANGLE", "LINE_OF_HOLES", "SLOT", "DROPLETS", "SPIRAL", "PRISME_3"]
# Rotation : Control de l'index en "spin" (20-39) + vitesse/sens sur l'index (127/128 = arret,
# vers 0 = sens horaire rapide, vers 255 = anti-horaire rapide) - les deux sont coherents.
ROT = {"DROITE": (32, 115), "DROITE_RAPIDE": (39, 10), "STOP": (0, 127), "GAUCHE": (27, 140), "GAUCHE_RAPIDE": (20, 245)}
STROBE = {"STROBE_LENT": 125, "STROBE_MOYEN": 185, "STROBE_RAPIDE": 245, "STROBE_ALEATOIRE": 108, "PULSE": 35}
MOVES = [("circle_cw", "CERCLE"), ("eight", "HUIT"), ("wave", "VAGUE")]
# L13-L15 : toutes les autres formes du show (= add_mouvements_tout.SHAPES) + grandes amplitudes
# (courbe, titre, amplitude : 1 = comme les autres machines)
MOVES_MORE = [
    ("eight_small", "HUIT_PETIT", 1), ("square1_cw", "CARRE1", 1), ("square1_ccw", "CARRE1_INV", 1),
    ("square2_cw", "CARRE2", 1), ("square2_ccw", "CARRE2_INV", 1), ("star_cw", "ETOILE", 1),
    ("star_ccw", "ETOILE_INV", 1), ("star_small", "ETOILE_PETIT", 1),
    ("star_rev", "ETOILE_REV", 1), ("crown", "COURONNE", 1), ("crown_vert", "COURONNE_VERT", 1),
    ("triangle", "TRIANGLE", 1), ("diagonal", "DIAGONALE", 1), ("sweep_h", "BALAYAGE", 1),
    ("nod_v", "HOCHEMENT", 1), ("zigzag", "ZIGZAG", 1),
    ("lissajous", "LISSAJOUS", 1), ("rose", "ROSACE", 1), ("ballyhoo", "BALLYHOO", 1),
    ("circle_cw", "GRAND_CERCLE", 2), ("eight", "GRAND_HUIT", 2), ("sweep_h", "GRAND_BALAYAGE", 2),
    ("ballyhoo", "GRAND_BALLYHOO", 2), ("wave", "GRANDE_VAGUE", 2),
]
PAN_SCALE, TILT_SCALE = 0.15, 0.35        # = add_krypton.py (pan 540, tilt 270 comme le Krypton)
BB_PAN_OFFSET, BB_TILT_OFFSET = 0, -20000 # au sol : 0 = vers le plafond ; -20000 ~ 82 deg = vers le public (tools/set_badboy_tilt.py)

APC = {"blanc": (3, 1), "rouge": (5, 6), "orange": (8, 61), "jaune": (11, 18), "vert": (21, 23),
       "bleu": (3, 1), "violet": (49, 50), "rose": (53, 54), "magenta": (53, 54), "cyan": (37, 39),
       "ambre": (8, 61), "cto": (8, 61)}
LINE_LED = {1: APC["blanc"], 2: APC["bleu"], 3: APC["violet"], 4: APC["rose"], 5: APC["blanc"]}


def die(msg):
    sys.exit("add_badboy : " + msg)


def fixtures():
    txt = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    fx = []
    for _, b in re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == MODEL:
            fx.append((int(kv.get("address", 0)), int(kv["id"]), kv["name"]))
    return sorted(fx)


def ini_blocks(text):
    return re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", text)


def patch_fixtures():
    """Remplace les fixtures MODEL de fixtures.ini par les BB_ADDR (cf add_krypton.update_fixtures) ;
    garde l'id et les reglages d'une machine deja presente (meme nom). Vue 2D : 2 rangees de 7."""
    p = os.path.join(BASE, "fixtures.ini")
    raw = open(p, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    old = {}
    for _, b in ini_blocks(txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == MODEL: old[kv["name"]] = b
    keep = [(sec, b) for sec, b in ini_blocks(txt) if "model = %s\n" % MODEL not in b]
    for addr in BB_ADDR:
        for sec, b in keep:
            a = re.search(r"(?m)^address = (\d+)", b)
            n = 0
            if a and b and re.search(r"(?m)^model = (.*)$", b):
                m = re.search(r"(?m)^model = (.*)$", b).group(1)
                f = os.path.join(BASE, "fixtures", m + ".txt")
                n = sum(1 for l in open(f, encoding="utf-8-sig") if l.startswith("Channel")) if os.path.isfile(f) else 1
                if int(a.group(1)) < addr + 42 and addr < int(a.group(1)) + n:
                    die("adresse %d deja occupee par %s" % (addr, re.search(r"(?m)^name = (.*)$", b).group(1)))
    ids = [int(x) for x in re.findall(r"(?m)^id = (\d+)", txt)]
    next_id = max(ids) + 1
    out, n = [], 0
    for sec, b in keep:
        if re.fullmatch(r"Fixture\d+", sec):
            n += 1; out.append("[Fixture%d]\n%s" % (n, b))
        else:
            out.append("[%s]\n%s" % (sec, b))
    for addr, name, old_name in zip(BB_ADDR, BB_NAMES, BB_OLD_NAMES):
        n += 1
        prev = old.get(name) or old.get(old_name)
        if prev:                                     # meme machine : on garde id, offsets, artnet_ip...
            b = re.sub(r"(?m)^address = \d+", "address = %d" % addr, prev)
            b = re.sub(r"(?m)^name = .*$", "name = %s" % name, b)
        else:
            b = ("address = %d\nname = %s\nmodel = %s\nquantity = 1\ngroup = \nid = %d\noffset_pan = 0\n"
                 "offset_tilt = 0\nzoom_pan = 0\nzoom_tilt = 0\n" % (addr, name, MODEL, next_id)); next_id += 1
        if not re.search(r"(?m)^artnet_ip = ", b):
            b += "artnet_ip = %s\n" % BB_ARTNET_IP
        out.append("[Fixture%d]\n%s" % (n, b))
    first = re.search(r"(?m)^\[", txt)
    open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + ((txt[:first.start()] if first else "") + "".join(out)).encode("utf-8"))
    v2 = os.path.join(BASE, "Editor", "2DView", "fixtures.ini")
    if os.path.isfile(v2):
        r2 = open(v2, "rb").read(); bom2 = r2.startswith(b"\xef\xbb\xbf")
        t = r2.decode("utf-8-sig")
        for name, old_name in zip(BB_NAMES, BB_OLD_NAMES):   # renommage : la position suit la machine
            if "[%s]\n" % name not in t:
                t = re.sub(r"(?m)^\[%s\]$" % re.escape(old_name), "[%s]" % name, t)
        have = set(re.findall(r"(?m)^\[([^\]\n]+)\]$", t))  # positions deja placees (a la main) : gardees
        t = t.rstrip("\n") + "\n" + "".join("[%s]\nPosition = %d,%d\n" % (nm, 60 + 100 * (k % 7), 730 + 70 * (k // 7))
                                             for k, nm in enumerate(BB_NAMES) if nm not in have)
        open(v2, "wb").write((b"\xef\xbb\xbf" if bom2 else b"") + t.encode("utf-8"))


def set_universes(path):
    """Nombre d'univers logiciels (param.ini, cle UNIVERSE) : jamais diminue."""
    if not os.path.isfile(path): return
    raw = open(path, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig")
    m = re.search(r"(?m)^UNIVERSE = (\d+)", t)
    if m and int(m.group(1)) < UNIVERSES:
        t = t[:m.start(1)] + str(UNIVERSES) + t[m.end(1):]
        open(path, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))


def write_scene(fname, ids, steps):
    """steps = [(duree_ms, canaux, fondu)] ; canaux = [(canal, valeur)] (toutes les machines) ou
    fonction(i) -> [(canal, valeur)] pour la i-eme machine (chenillards, allumage echelonne)."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, MODEL) for _, fid, nm in ids]
    out += ['  </Fixtures>', '  <Steps>']
    for length, chans, fade in steps:
        out.append('    <Step length="%d">' % length)
        for i, (_, fid, _) in enumerate(ids):
            out.append('      <Fixture id="%d">' % fid)
            out += ['        <Channel index="%d" name="%s" value="%d"%s/>' % (IDX[n], n, v, ' fade="1"' if fade else "")
                    for n, v in (chans(i) if callable(chans) else chans)]
            out.append('      </Fixture>')
        out.append('    </Step>')
    out += ['  </Steps>', '</Scene>']
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


def scene(fname, ids, chans):
    return write_scene(fname, ids, [(500, chans, False)])


def cmy(c, m, y, designer=0):
    return [("cyan", c), ("ucyan", 0), ("Cyan Control", 0), ("magenta", m), ("umagenta", 0),
            ("Magenta Control", 0), ("yellow", y), ("uyellow", 0), ("Yellow Control", 0),
            ("color", designer), ("ucolor", 0), ("Designer Control", 0)]


def col(name):
    return cmy(*CMY[name])


def rgb_of(name):
    """Couleur du bouton a l'ecran ~ ce que donnent les peignes (synthese soustractive)."""
    c, m, y = CMY[name]
    return ((255 - c) << 16) | ((255 - m) << 8) | (255 - y)


def parse_gcv(path):
    d = {"Transition": "0", "Duration": "50", "Shift": "0.0"}; pts = []
    for line in open(path, encoding="utf-8", errors="replace").read().splitlines():
        if "=" not in line: continue
        k, v = [x.strip() for x in line.split("=", 1)]
        if k.startswith("Point_"): pts.append((k, v))
        elif k in d: d[k] = v
    return d, pts


def write_gpj(curve, out_name, ids, amp=1):
    """= add_krypton.write_gpj, avec les canaux du Bad Boy ; amp = facteur d'amplitude."""
    d, pts = parse_gcv(os.path.join(CURVES, curve + ".gcv"))
    sc = []
    for k, v in pts:
        x, y = (int(a) for a in v.split(","))
        sc.append((k, "%d,%d" % (min(max(round(32768 + (x - 32768) * PAN_SCALE * amp), 0), 65535),
                                 min(max(round(32768 + (y - 32768) * TILT_SCALE * amp), 0), 65535))))
    L = ["[Params]", "PanTiltShift = 0.0", "ExplodePanTilt = 0", "GroupRGB = 0", "FanPanOffset = 0", "FanTiltOffset = 0"]
    for n, (addr, fid, name) in enumerate(ids):
        L += ["[Fixture_%d]" % n, "ID = %d" % fid, "Name = %s" % name, "DMX = %d" % (addr - 1), "Channels = %s" % CH,
              "ReversePan = 0", "ReverseTilt = 0", "OffsetPan = %d" % BB_PAN_OFFSET,
              "OffsetTilt = %d" % BB_TILT_OFFSET, "ZoomPan = 0", "ZoomTilt = 0", "ExplodeIndex = 0"]
    L += ["[Pan/Tilt/uPan/uTilt]", "Selected = 1", "CurveName = %s" % curve, "Transition = %s" % d["Transition"],
          "Duration = %s" % d["Duration"], "Shift = %s" % d["Shift"]] + ["%s = %s" % p for p in sc]
    for ch in OTHER:
        L += ["[%s]" % ch, "Selected = 0", "CurveName = Default Curve", "Transition = 0", "Duration = 50",
              "Shift = 0.0", "Point_0 = 0,65535", "Point_1 = 65535,65535"]
    os.makedirs(GEN, exist_ok=True)
    open(os.path.join(GEN, out_name + ".gpj"), "w", encoding="utf-8").write("﻿\n" + "\n".join(L) + "\n")
    return out_name + ".gpj"


def button(line, col_, fname, title, rgb=None, img=None, speed=False, flash=False, shown=None):
    """shown = texte affiche sur le bouton ("" = image seule, comme generate_page.py : sinon le
    titre recouvre l'image, qui ne s'affiche qu'en fond pale)."""
    L = ["line = %d" % line, "column = %d" % col_, "name = %s" % fname,
         "title = %s" % (title if shown is None else shown)]
    if img: L.append("imgpath = %s" % img)
    if img and shown == "" and rgb is None:
        rgb = 0                           # image seule : fond noir (le gris par defaut delave l'image)
    if rgb is not None: L.append("color = %d" % rgb)
    if title in KNOB:                     # bouton-curseur pilote par un knob de l'APC40 (cf KR_FOCUS)
        cc = KNOB[title]
        L += ["trigger_midi_device = %d" % APC_DEVICE, "trigger_midi_channel = 1", "trigger_midi_type = 1",
              "trigger_midi_note = %d" % cc, "trigger_midi_control = 0", "trigger_midiout_device = %d" % APC_DEVICE,
              "trigger_midiout_channel = 1", "trigger_midiout_type = 1", "trigger_midiout_note = %d" % cc,
              "trigger_midiout_data = -1", "trigger_midiout_data_off = -1", "fade_in = yes", "fader = yes",
              "preset_step = 128"]
        return "\n".join(L) + "\n"
    L.append("masterspeedfader = %d" % (1 if speed else 0))
    if line <= APC_LINES:                 # pad de l'APC40 : note = (5-ligne)*8 + colonne-1
        note = (5 - line) * 8 + (col_ - 1)
        word = next((w for w in APC if w in title.lower()), None)
        on, off = APC[word] if word else LINE_LED[line]
        L += ["trigger_midi_device = %d" % SL_DEVICE, "trigger_midi_channel = 1", "trigger_midi_type = 0",
              "trigger_midi_note = %d" % note, "trigger_midi_control = 0", "trigger_midiout_device = %d" % SL_DEVICE,
              "trigger_midiout_channel = 1", "trigger_midiout_type = 0", "trigger_midiout_note = %d" % note,
              "trigger_midiout_data = %d" % on, "trigger_midiout_data_off = %d" % off]
    if speed: L += ["speed_slider = yes", "preset_step = 5"]
    if flash: L.append("flash = yes")
    return "\n".join(L) + "\n"


def put_page(buttons):
    """= add_couleur_plus.put_page + bouton d'onglet (buttonstabN) sur l'APC40."""
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % re.escape(PAGE), t)
    if m:                                              # page deja creee : on la remplace
        pn = int(m.group(1))
        nxt = re.compile(r"(?m)^\[(?!page%d_button)" % pn).search(t, m.end())
        start, end = m.start(), (nxt.start() if nxt else len(t))
    else:                                              # nouvelle page, juste avant [board]
        pn = max(int(x) for x in re.findall(r"(?m)^\[page(\d+)\]$", t)) + 1
        start = end = re.search(r"(?m)^\[board\]$", t).start()
    block = "[page%d]\nname = %s\nnb_buttons = %d\n" % (pn, PAGE, len(buttons))
    block += "".join("[page%d_button%d]\n%s" % (pn, k, b) for k, b in enumerate(buttons, 1))
    t = t[:start] + block + t[end:]
    if not m:
        n = len(re.findall(r"(?m)^\[page\d+\]$", t))
        t = re.sub(r"(?m)^(\[page\]\nnumber = )\d+", r"\g<1>%d" % n, t, count=1)
        nb = int(re.search(r"(?m)^\[board\]\nnumber = (\d+)", t).group(1)) + 1
        if nb > 10: die("Sweetlight est limite a 10 onglets")
        t = re.sub(r"(?m)^(\[board\]\nnumber = )\d+", r"\g<1>%d" % nb, t, count=1)
        s0 = re.search(r"(?m)^\[screen0\]$", t).start()           # boardN avant les [screenX]
        t = t[:s0] + "[board%d]\nscreen = %d\npage = %d\n" % (nb, nb - 1, pn) + t[s0:]
        t = t.rstrip("\n") + "\n[screen%d]\ntitle = %s\nwindow = no\n" % (nb - 1, PAGE)
        # Onglet sur l'APC40 (Scene Launch 1), seulement s'il n'a pas deja un MIDI (appris a la main)
        if not re.search(r"(?m)^buttonstab%d_midi_" % nb, t):
            tab = "".join("buttonstab%d_%s = %s\n" % (nb, k, v) for k, v in [
                ("midi_device", APC_DEVICE), ("midi_channel", TAB_CH), ("midi_type", 0), ("midi_note", TAB_NOTE),
                ("midi_control", 0), ("midiout_device", APC_DEVICE), ("midiout_channel", TAB_CH),
                ("midiout_type", 0), ("midiout_note", TAB_NOTE), ("midiout_data", TAB_LED_ON), ("midiout_data_off", 0)])
            last = list(re.finditer(r"(?m)^buttonstab\d+_\w+ = .*\n", t))[-1]
            t = t[:last.end()] + tab + t[last.end():]
    # Affichage : sans ce reglage Sweetlight voile les images des boutons en mode "off" (~30 %
    # d'opacite mesure). Case "Image du bouton plus sombre en mode 'off'" (Live > reglages des
    # boutons > Divers), que Sweetlight range dans [live]. (Un essai precedent l'avait mise dans
    # [display], sans effet : on la retire de la.)
    t = re.sub(r"(?m)^\[display\]\nno_button_overlay = yes\n", "[display]\n", t)
    t = re.sub(r"(?m)^\[display\]\n(?=\[)", "", t)
    live = re.search(r"(?ms)^\[live\]\n(.*?)(?=^\[)", t)
    if not re.search(r"(?m)^no_button_overlay = ", live.group(1)):
        t = t[:live.end()] + "no_button_overlay = yes\n" + t[live.end():]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    return pn, not m


def add_midi_device():
    """Declare le port du pont dans param.ini (11e peripherique MIDI d'entree et de sortie)."""
    if not os.path.isfile(PARAM): return
    raw = open(PARAM, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig")
    if re.search(r"(?m)^MIDIINDEVICE#\d+ = %s$" % re.escape(PORT), t): return
    ins = re.findall(r"(?m)^MIDIINDEVICE(?:#(\d+))? = ", t)
    if len(ins) != SL_DEVICE: die("param.ini a %d peripheriques MIDI (attendu %d) : SL_DEVICE a revoir" % (len(ins), SL_DEVICE))
    k = SL_DEVICE + 1
    last_in = list(re.finditer(r"(?m)^MIDIINTYPE#\d+ = .*\n", t))[-1]
    t = t[:last_in.end()] + "MIDIINDEVICE#%d = %s\nMIDIINTYPE#%d = 1\n" % (k, PORT, k) + t[last_in.end():]
    last_out = list(re.finditer(r"(?m)^MIDIOUTDEVICE(?:#\d+)? = .*\n", t))[-1]
    t = t[:last_out.end()] + "MIDIOUTDEVICE#%d = %s-Out\n" % (k, PORT) + t[last_out.end():]
    open(PARAM, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))


def add_bridge_page():
    """Ajoute la page au pont APC40 (10e page -> port P10). Le pont doit etre relance."""
    cfg = json.load(open(BRIDGE_PAGES, encoding="utf-8"))
    if any(p["name"] == PAGE for p in cfg["pages"]): return False
    cfg["pages"].append({"name": PAGE, "note": TAB_NOTE, "channel": TAB_CH, "data_on": TAB_LED_ON,
                         "data_off": 0, "sl_device": SL_DEVICE})
    open(BRIDGE_PAGES, "w", encoding="utf-8").write(json.dumps(cfg, indent=2, ensure_ascii=False))
    return True


def check_gaps(buttons):
    """Sweetlight affiche une page en 2 blocs de 4 colonnes ; une ligne vide dans un bloc cache les
    lignes du dessous (cf add_krypton.check_gaps)."""
    cells = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
             for b in buttons}
    if len(cells) != len(buttons): die("deux boutons sur la meme case")
    for blk in (range(1, 5), range(5, 9)):
        ls = {l for l, c in cells if c in blk}
        holes = [l for l in range(1, max(ls)) if l not in ls]
        if holes: die("ligne(s) %s vide(s) dans les colonnes %d-%d" % (holes, blk[0], blk[-1]))


SWEETLIGHT_APP = "/Applications/SweetLight/TheLightingController.app"


def sweetlight_running():
    return subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0


def sweetlight_quit():
    """Ferme Sweetlight PROPREMENT (il enregistre live.ini en quittant) et attend sa fermeture.
    Renvoie True s'il etait ouvert (pour le relancer a la fin)."""
    if not sweetlight_running(): return False
    print("add_badboy : fermeture de Sweetlight...")
    subprocess.run(["osascript", "-e", 'tell application "%s" to quit' % SWEETLIGHT_APP], capture_output=True)
    for _ in range(60):
        if not sweetlight_running(): return True
        time.sleep(1)
    die("Sweetlight ne se ferme pas (fenetre de dialogue ouverte ?) : rien n'a ete modifie")


def commit_show():
    """Historique git propre au show (cf CLAUDE.md)."""
    if os.path.isdir(os.path.join(BASE, ".git")):
        subprocess.run(["git", "add", "-A"], cwd=BASE)
        subprocess.run(["git", "commit", "-qm", "Page %s regeneree (tools/add_badboy.py)" % PAGE], cwd=BASE)


def main():
    if not os.path.isfile(LIVE): die("introuvable : " + LIVE)
    real = os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep)
    reopen = False
    if real:
        reopen = sweetlight_quit()          # arret -> application -> redemarrage
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_badboy.py"]) != 0:
            die("sauvegarde impossible : rien n'a ete modifie")
    patch_fixtures()
    if real: set_universes(PARAM)
    ids = fixtures()
    if not ids: die("aucune fixture '%s' dans fixtures.ini" % MODEL)
    for d in (SCENES, GEN):
        for f in os.listdir(d) if os.path.isdir(d) else []:
            if f.startswith("BB_"): os.remove(os.path.join(d, f))
    icon = lambda n: os.path.join(ICONS, n)
    B = []
    color_file = {nm: scene("BB_%s.scex" % nm, ids, ON + col(nm)) for nm in CMY}

    def color_btn(line, c, nm):
        B.append(button(line, c, color_file[nm], "BB_%s" % nm, rgb_of(nm)))

    # ---------- APC40 ----------
    for c, nm in enumerate(FAVORITES, start=1):                     # L5 favorites, collees a la palette L6-L9
        color_btn(5, c, nm)
    for line, wheel, names, (g, ug, ctl) in ((1, 1, W1, ("gobo", "ugobo", "Gobo1 Control")),
                                              (2, 2, W2, ("gobo2", "ugobo2", "Gobo2 Control"))):
        f = scene("BB_R%d_OUVERT.scex" % wheel, ids, ON + [(g, 0), (ug, 0), (ctl, 0)])
        B.append(button(line, 1, f, "BB_R%d_OUVERT" % wheel, img=icon("open.png"), shown=""))
        for k, (nm, v) in enumerate(zip(names, GOBO_POS), start=1):
            f = scene("BB_R%d_%s.scex" % (wheel, nm), ids, ON + [(g, v >> 8), (ug, v & 255), (ctl, 0)])
            B.append(button(line, k + 1, f, "BB_R%d_%s" % (wheel, nm), img=os.path.join(GOBO_IMG, "bb_w%d_g%d.png" % (wheel, k)), shown=""))

    def rot(wheel, nm):
        ctl, idx = ROT[nm]
        r, ur, ic = ("gobo_rotate", "gobo_urotate", "Index1 Control") if wheel == 1 else \
                    ("gobo_rotate2", "gobo_urotate2", "Index2 Control")
        return scene("BB_ROT%d_%s.scex" % (wheel, nm), ids, [(r, idx), (ur, 255 if idx == 127 else 0), (ic, ctl)])

    for c, (wheel, nm) in enumerate([(1, "DROITE"), (1, "GAUCHE"), (1, "STOP"), (2, "DROITE"), (2, "GAUCHE"), (2, "STOP")], start=1):
        B.append(button(3, c, rot(wheel, nm), "BB_ROT%d_%s" % (wheel, nm), img=icon("rotate.png")))
    rainbow = [(1500, ON + col(nm), True) for nm in ["ROUGE", "ORANGE", "JAUNE", "VERT", "CYAN", "BLEU", "VIOLET", "MAGENTA"]]
    rainbow_file = write_scene("BB_ARC_EN_CIEL.scex", ids, rainbow)
    B.append(button(3, 7, rainbow_file, "BB_ARC_EN_CIEL", 0xFF00C8, speed=True))
    B.append(button(3, 8, scene("BB_FROST_ON.scex", ids, [("frost", 255)]), "BB_FROST_ON", img=icon("beam.png")))
    f = scene("BB_ALLUMER.scex", ids, ON + [("pan", 128), ("upan", 0), ("tilt", 128), ("utilt", 0),
                                             ("zoom", 128), ("uzoom", 0), ("focus", 128), ("ufocus", 0)])
    B.append(button(4, 1, f, "BB_ALLUMER", 0xFFFFFF))
    for c, (curve, nm) in enumerate(MOVES, start=2):
        img = os.path.join(MOVES_IMG, curve + ".png")
        B.append(button(4, c, write_gpj(curve, "BB_" + nm, ids), "BB_" + nm, img=img if os.path.exists(img) else None,
                        speed=True, shown="" if os.path.exists(img) else None))
    strobe = lambda nm: scene("BB_%s.scex" % nm, ids, ON[:4] + [("shutter", STROBE[nm])])
    for c, nm in enumerate(["STROBE_MOYEN", "STROBE_RAPIDE", "PULSE"], start=5):
        B.append(button(4, c, strobe(nm), "BB_" + nm, img=icon("strobe.png")))
    B.append(button(4, 8, scene("BB_NOIR.scex", ids, [("dimmer", 0), ("udimmer", 0), ("shutter", 10)]), "BB_NOIR", 0))

    # ---------- ecran seul ----------
    for line, row in enumerate(ROWS_CMY, start=6):                  # L6-L9 palette CMY par familles
        for c, nm in enumerate(row, start=1):
            color_btn(line, c, nm)
    for c, (nm, v, rgb) in enumerate(DESIGNER, start=1):           # L10 roue de couleurs d'origine
        B.append(button(10, c, scene("BB_RC_%s.scex" % nm, ids, ON + cmy(0, 0, 0, designer=v)), "BB_RC_%s" % nm, rgb))
    f = scene("BB_RC_DEFILE.scex", ids, ON + [("color", 0), ("ucolor", 0), ("Designer Control", 33)])
    B.append(button(10, 8, f, "BB_RC_DEFILE", 0xFF00C8))
    # L11 effets couleur (suivent le fader Vitesse) ; controles CMY en mode flash = chaque peigne
    # passe de la couleur en cours au blanc (doc PRG)
    flash = lambda v: [("Cyan Control", v), ("Magenta Control", v), ("Yellow Control", v)]
    fx = [
        ("ARC_PASTEL", [(2000, ON + cmy(*(v * 2 // 5 for v in CMY[nm])), True)
                        for nm in ["ROUGE", "AMBRE", "JAUNE", "VERT", "CYAN", "BLEU", "LAVANDE", "MAGENTA"]], 0xFFB0E0),
        ("COUCHER_SOLEIL", [(3000, ON + col(nm), True) for nm in ["PAILLE", "AMBRE", "ORANGE", "FLAMME", "ROSE", "VIOLET", "BLEU_CONGO"]], 0xFF7030),
        ("CHAUD_FROID", [(4000, ON + col("CTO_3200K"), True), (4000, ON + col("CTB"), True)], 0xFFE0C0),
        ("POLICE", [(300, ON + col("ROUGE"), False), (300, ON + col("BLEU"), False)], 0x4040FF),
    ]
    B.append(button(11, 1, rainbow_file, "BB_ARC_EN_CIEL", 0xFF00C8, speed=True))
    for c, (nm, steps, rgb) in enumerate(fx, start=2):
        B.append(button(11, c, write_scene("BB_%s.scex" % nm, ids, steps), "BB_" + nm, rgb, speed=True))
    B.append(button(11, 6, scene("BB_SCINTILLE.scex", ids, flash(45)), "BB_SCINTILLE"))
    B.append(button(11, 7, scene("BB_FLASH_BLANC.scex", ids, flash(150)), "BB_FLASH_BLANC"))
    f = scene("BB_COULEUR_STOP.scex", ids, flash(0) + [("Designer Control", 0)])
    B.append(button(11, 8, f, "BB_COULEUR_STOP"))
    # L12 faisceau : curseurs (2 pas, le curseur glisse de l'un a l'autre) + frost/centre/roues
    sliders = [("ZOOM", "zoom", "uzoom", 0, 255), ("NETTETE", "focus", "ufocus", 0, 255),
               ("IRIS", "iris", "uiris", 255, 20), ("FROST", "frost", None, 0, 255)]
    for c, (nm, ch, uch, a, b) in enumerate(sliders, start=1):
        st = [(500, [(ch, a)] + ([(uch, a)] if uch else []), False), (500, [(ch, b)] + ([(uch, b)] if uch else []), False)]
        B.append(button(12, c, write_scene("BB_%s.scex" % nm, ids, st), "BB_" + nm))
    B.append(button(12, 5, scene("BB_FROST_OFF.scex", ids, [("frost", 0)]), "BB_FROST_OFF"))
    f = scene("BB_CENTRE.scex", ids, [("pan", 128), ("upan", 0), ("tilt", 128), ("utilt", 0)])
    B.append(button(12, 6, f, "BB_CENTRE"))
    for c, w in enumerate((1, 2), start=7):                        # roue de gobos qui defile
        f = scene("BB_R%d_DEFILE.scex" % w, ids, ON + [("Gobo%d Control" % w, 33)])
        B.append(button(12, c, f, "BB_R%d_DEFILE" % w, img=os.path.join(GOBO_IMG, "bb_defile_r%d.png" % w), shown=""))
    # L13 strobe lent/aleatoire, rotations rapides, lampe, reset
    B.append(button(13, 1, strobe("STROBE_LENT"), "BB_STROBE_LENT", img=icon("strobe.png")))
    B.append(button(13, 2, strobe("STROBE_ALEATOIRE"), "BB_STROBE_ALEATOIRE", img=icon("strobe.png")))
    B.append(button(13, 3, rot(1, "DROITE_RAPIDE"), "BB_ROT1_DROITE_RAPIDE", img=icon("rotate.png")))
    B.append(button(13, 4, rot(2, "DROITE_RAPIDE"), "BB_ROT2_DROITE_RAPIDE", img=icon("rotate.png")))
    # Lampe ON : une lampe toutes les LAMP_STEP_MS (14 x 1,7 kW : jamais toutes a la fois), chaque
    # machine tient 30 >= 3 s puis 0 ; un appui suffit, le dernier pas tres long evite de relancer en boucle
    steps = [(LAMP_STEP_MS, (lambda k: lambda i: [("control", 30 if i == k else 0)])(k), False) for k in range(len(ids))]
    steps.append((1800000, [("control", 0)], False))
    f = write_scene("BB_LAMPE_ON.scex", ids, steps)
    B.append(button(13, 5, f, "BB_LAMPE_ON", img=icon("lamp_on.png")))
    # Lampe OFF / reset : boutons flash -> on TIENT le bouton 3 s, au relache le canal repasse a 0
    B.append(button(13, 6, scene("BB_LAMPE_OFF.scex", ids, [("control", 20)]), "BB_LAMPE_OFF_3s",
                    img=icon("lamp_off.png"), flash=True))
    B.append(button(13, 7, scene("BB_RESET.scex", ids, [("control", 10)]), "BB_RESET_3s", flash=True))
    B.append(button(13, 8, rot(1, "GAUCHE_RAPIDE"), "BB_ROT1_GAUCHE_RAPIDE", img=icon("rotate.png")))

    # L14-L16 : mouvements (suivent le fader Vitesse) ; GRAND_* = vignette marquee "x2"
    for k, (curve, nm, amp) in enumerate(MOVES_MORE):
        img = os.path.join(MOVES_IMG, ("bb_%s_x2.png" if amp > 1 else "%s.png") % curve)
        B.append(button(14 + k // 8, 1 + k % 8, write_gpj(curve, "BB_" + nm, ids, amp), "BB_" + nm,
                        img=img if os.path.exists(img) else None, speed=True,
                        shown="" if os.path.exists(img) else None))

    check_gaps(B)
    pn, created = put_page(B)
    bridge = False
    if real:
        add_midi_device()
        bridge = add_bridge_page()
        commit_show()
        if reopen:
            subprocess.run(["open", "-a", SWEETLIGHT_APP])
    print("add_badboy : page %s (page%d, %s), %d boutons, %d Bad Boy (adresses %s)%s" %
          (PAGE, pn, "creee" if created else "mise a jour", len(B), len(ids), ", ".join(str(a) for a, _, _ in ids),
           " ; page ajoutee au pont APC40 (a relancer)" if bridge else ""))


if __name__ == "__main__":
    main()
