#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page COULEUR+ : les couleurs en plus pour TOUTES les machines, ajoutee a un show EXISTANT.

La page COULEUR (8 couleurs par machine) est pleine. COULEUR+ ajoute, sans rien toucher d'autre :
  colonnes 1-5 = CTC (blanc chaud), BLEU_CLAIR, BLEU_MOYEN, MAGENTA, VERT_FONCE
     ligne 1 Accu-Compact | ligne 2 Lyres | ligne 3 Minibeams (couleur la plus proche de leur roue)
     ligne 4 Krypton (filtres exacts de la roue) | ligne 5 TOUTES les machines
  colonnes 6-8, lignes 1-3 = les 8 couleurs de base sur TOUTES les machines a la fois

Script additif et re-executable (comme tools/add_krypton.py) : il ne gere que la page nommee
"COULEUR+" et les scenes CP_*.scex ; tout le reste du show est conserve tel quel. Les fixtures sont
lues dans fixtures.ini (par modele), donc a lancer APRES add_krypton.py.

MIDI : boutons sur le device PAGE_DEVICE (port "SweetLight-P9-COULEUR+" du pont APC40, 9e
peripherique MIDI de Sweetlight) ; note = (5-ligne)*8 + colonne-1, LED APC40 comme les autres pages.
L'onglet n'a pas de bouton Clip Stop (l'APC40 n'en a que 8) : bouton a "apprendre".

Usage : python3 tools/add_couleur_plus.py [dossier_du_show]   (Sweetlight ferme)
"""
import os, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
PAGE = "COULEUR+"
PAGE_DEVICE = 8          # 9e peripherique MIDI de Sweetlight (P1..P7 = 0..6, APC40 = 7)

COMPACT, LYRE, MINIBEAM, KR = "JB systems Accu-Compact", "Lyre Ali express", "minibeamstpotled", "MAC250_KRYPTON"
ADJ = "par adj "                         # PAR ADJ : seulement dans les boutons TOUT_* (leur page ADJ a ses couleurs)

# (nom, Compact RGBWA, Lyre RGBW, Minibeam (rainbow_color, dimmer), Krypton color, couleur bouton)
# Minibeam : roue a positions fixes (generate_page.MINIBEAM_COLOR_VAL) -> la plus proche.
EXTRA = [
    ("CTC",        (255, 140, 30, 200, 255), (255, 140, 30, 180), (1, 255),  11,  0xFFC882),
    ("BLEU_CLAIR", (0, 140, 255, 60, 0),     (0, 140, 255, 60),   (52, 255), 33,  0x64B4FF),
    ("BLEU_MOYEN", (0, 50, 255, 0, 0),       (0, 50, 255, 0),     (52, 200), 66,  0x2864FF),
    ("MAGENTA",    (255, 0, 255, 0, 0),      (255, 0, 255, 0),    (61, 255), 88,  0xFF00FF),
    ("VERT_FONCE", (0, 110, 10, 0, 0),       (0, 110, 10, 0),     (41, 140), 121, 0x008C28),
]
# 8 couleurs de base (= generate_page.COLORS, MINIBEAM_COLOR_VAL, add_krypton.COLORS)
BASE8 = [
    ("BLANC",  (255, 255, 255, 0, 0), (255, 255, 255, 255), (1, 255),  0,   0xFFFFFF),
    ("ROUGE",  (255, 0, 0, 0, 0),     (255, 0, 0, 0),       (10, 255), 77,  0xFF0000),
    ("ORANGE", (255, 45, 0, 0, 0),    (255, 45, 0, 0),      (28, 255), 110, 0xFF2D00),
    ("JAUNE",  (255, 255, 0, 0, 0),   (255, 255, 0, 0),     (31, 255), 22,  0xFFFF00),
    ("VERT",   (0, 255, 0, 0, 0),     (0, 255, 0, 0),       (41, 255), 55,  0x00FF00),
    ("BLEU",   (0, 0, 255, 0, 0),     (0, 0, 255, 0),       (52, 255), 99,  0x0000FF),
    ("VIOLET", (130, 0, 255, 0, 0),   (130, 0, 255, 0),     (71, 255), 132, 0x8200FF),
    ("ROSE",   (255, 0, 120, 0, 0),   (255, 0, 120, 0),     (61, 255), 44,  0xFF0078),
]

APC = {"blanc": (3, 1), "rouge": (5, 6), "orange": (8, 61), "jaune": (11, 18), "vert": (21, 23),
       "bleu": (3, 1), "violet": (49, 50), "rose": (53, 54), "magenta": (53, 54), "ctc": (8, 61)}
LINE_LED = {1: APC["blanc"], 2: APC["bleu"], 3: APC["violet"], 4: APC["rose"], 5: APC["blanc"]}


def die(msg):
    sys.exit("add_couleur_plus : " + msg)


def ch(i, name, v):
    return '        <Channel index="%d" name="%s" value="%d"/>' % (i, name, v)


def compact_c(c):
    r, g, b, w, a = c
    return [ch(0, "dimmer", 255), ch(1, "red", r), ch(2, "green", g), ch(3, "blue", b), ch(4, "white", w), ch(5, "amber", a)]


def lyre_c(c):
    r, g, b, w = c
    return [ch(6, "dimmer", 255), ch(7, "red", r), ch(8, "green", g), ch(9, "blue", b), ch(10, "white", w), ch(12, "color jump", 0)]


def minibeam_c(c):
    val, dim = c
    return [ch(5, "dimmer", dim), ch(7, "rainbow_color", val), ch(8, "gobo", 0)]


def adj_c(c):  # meme melange que le Compact (R, V, B, ambre ; pas de blanc)
    r, g, b, w, a = c
    return [ch(0, "red", r), ch(1, "green", g), ch(2, "blue", b), ch(3, "amber", a), ch(4, "dimmer", 255),
            ch(5, "strobe_effect", 0)]


def kr_c(v):  # canaux 16-bit Extended (cf add_krypton.py)
    return [ch(0, "shutter", 35), ch(1, "dimmer", 255), ch(2, "dimmer_fine", 0), ch(3, "color", v), ch(4, "color_fine", 0)]


def fixtures_by_model():
    txt = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = {}
    for _, b in re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if "model" in kv and "id" in kv:
            out.setdefault(kv["model"], []).append((int(kv.get("address", 0)), int(kv["id"]), kv["name"]))
    return {m: [(fid, nm) for _, fid, nm in sorted(v)] for m, v in out.items()}


def write_scene(fname, groups):
    """groups = [(model, fixtures[(id, nom)], canaux)] - une scene, un pas, plusieurs familles."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    for model, fx, _ in groups:
        out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, model) for fid, nm in fx]
    out += ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
    for _, fx, chans in groups:
        for fid, _ in fx:
            out += ['      <Fixture id="%d">' % fid] + chans + ['      </Fixture>']
    out += ['    </Step>', '  </Steps>', '</Scene>']
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


def button(line, col, fname, title, rgb):
    note = (5 - line) * 8 + (col - 1)
    word = next((w for w in APC if w in title.lower()), None)
    on, off = APC[word] if word else LINE_LED[line]
    d = PAGE_DEVICE
    return ("line = %d\ncolumn = %d\nname = %s\ntitle = %s\ncolor = %d\nmasterspeedfader = 0\n"
            "trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
            "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
            "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = %d\n"
            "trigger_midiout_data_off = %d\n" % (line, col, fname, title, rgb, d, note, d, note, on, off))


def put_page(buttons):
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
        t = re.sub(r"(?m)^(\[board\]\nnumber = )\d+", r"\g<1>%d" % nb, t, count=1)
        s0 = re.search(r"(?m)^\[screen0\]$", t).start()           # boardN avant les [screenX]
        t = t[:s0] + "[board%d]\nscreen = %d\npage = %d\n" % (nb, nb - 1, pn) + t[s0:]
        t = t.rstrip("\n") + "\n[screen%d]\ntitle = %s\nwindow = no\n" % (nb - 1, PAGE)
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    return pn, not m


def main():
    if not os.path.isfile(LIVE): die("introuvable : " + LIVE)
    real = os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep)
    if real:
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            die("Sweetlight est ouvert : ferme-le d'abord (il reecrit live.ini en quittant)")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_couleur_plus.py"]) != 0:
            die("sauvegarde impossible : rien n'a ete modifie")
    fx = fixtures_by_model()
    fam = [(COMPACT, compact_c, 1), (LYRE, lyre_c, 2), (MINIBEAM, minibeam_c, 3), (KR, kr_c, 4), (ADJ, adj_c, None)]
    present = [(m, f, ln) for m, f, ln in fam if fx.get(m)]
    for m, _, _ in fam:
        if not fx.get(m): print("  (pas de %s dans ce show : ligne laissee vide)" % m)
    for f in os.listdir(SCENES):
        if f.startswith("CP_"): os.remove(os.path.join(SCENES, f))

    idx = {COMPACT: 1, LYRE: 2, MINIBEAM: 3, KR: 4, ADJ: 1}       # ADJ : couleur du Compact
    btns = []
    # colonnes 1-5 : couleurs en plus, une ligne par machine + ligne 5 = toutes
    for c, row in enumerate(EXTRA, start=1):
        nm, rgb = row[0], row[5]
        for m, func, ln in present:
            if ln is None: continue                      # pas de ligne a part (ADJ) : seulement TOUT_*
            short = {COMPACT: "COMPACT", LYRE: "LYRE", MINIBEAM: "MINIBEAM", KR: "KR"}[m]
            f = write_scene("CP_%s_%s.scex" % (short, nm), [(m, fx[m], func(row[idx[m]]))])
            btns.append(button(ln, c, f, "%s_%s" % (short, nm), rgb))
        f = write_scene("CP_TOUT_%s.scex" % nm, [(m, fx[m], func(row[idx[m]])) for m, func, _ in present])
        btns.append(button(5, c, f, "TOUT_%s" % nm, rgb))
    # colonnes 6-8, lignes 1-3 : les 8 couleurs de base sur toutes les machines
    for k, row in enumerate(BASE8):
        nm, rgb = row[0], row[5]
        f = write_scene("CP_TOUT_%s.scex" % nm, [(m, fx[m], func(row[idx[m]])) for m, func, _ in present])
        btns.append(button(1 + k // 3, 6 + k % 3, f, "TOUT_%s" % nm, rgb))
    pn, created = put_page(btns)
    print("add_couleur_plus : page %s (page%d, %s), %d boutons, machines : %s" %
          (PAGE, pn, "creee" if created else "mise a jour", len(btns), ", ".join(m for m, _, _ in present)))


if __name__ == "__main__":
    main()
