#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page COULEUR+ : teintes chaudes pour les decors OR & NOIR (OR / CHAMPAGNE / AMBRE) sur TOUTES les
machines a la fois, dans les 3 cases libres de COULEUR+ : (3,8), (4,6), (4,7).
Le blanc chaud (TOUT_CTC) et le bleu nuit de contraste (TOUT_BLEU_MOYEN / TOUT_BLEU) existent deja.

Script additif et re-executable (comme tools/add_defilement_couleur.py) : il ne gere que les boutons
ON_* de la page COULEUR+ et les scenes ON_*.scex ; tout le reste du show est conserve.
A relancer APRES add_couleur_plus.py (qui reecrit toute la page COULEUR+).
Usage : python3 tools/add_or_noir.py [dossier_du_show]   (Sweetlight ferme)

Valeurs a affiner a l'oeil (sur LED, l'or demande peu de vert ; l'ambre du Compact/PAR le rechauffe)."""
import os, re, sys, subprocess
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini"); SCENES = os.path.join(BASE, "scenes")
PAGE, DEVICE = "COULEUR+", 8
COMPACT, LYRE, MINIBEAM, KR = "JB systems Accu-Compact", "Lyre Ali express", "minibeamstpotled", "MAC250_KRYPTON"
ADJ, SHEHDS, BB = "par adj ", "SHEHDS Beam 12x12 (16ch)", "prg"

# (titre, Compact RGBWA, Lyre/SHEHDS RGBW, Minibeam rainbow_color, Krypton color, Bad Boy CMY, couleur bouton, LED APC)
# Minibeam : 1 blanc, 28 orange, 31 jaune (generate_page.MINIBEAM_COLOR_VAL) ; Krypton : 11 CTC, 22 jaune,
# 110 orange (add_krypton.COLORS) ; Bad Boy : OR / CTO_DEMI / AMBRE de add_badboy.CMY.
COLORS = [
    ("ON_TOUT_OR",        (255, 100, 0, 0, 200),  (255, 110, 0, 0),   31, 22,  (0, 70, 255),  0xFFB000, (8, 61)),
    ("ON_TOUT_CHAMPAGNE", (255, 150, 50, 150, 150), (255, 160, 60, 140), 1, 11, (0, 22, 80),   0xFFDCA0, (3, 1)),
    ("ON_TOUT_AMBRE",     (255, 50, 0, 0, 255),   (255, 55, 0, 0),    28, 110, (0, 110, 255), 0xFF7800, (8, 61)),
]
CELLS = [(3, 8), (4, 6), (4, 7)]   # cases libres de COULEUR+


def ch(i, name, v):
    return '        <Channel index="%d" name="%s" value="%d"/>' % (i, name, v)


def chans(model, row):
    _, (r, g, b, w, a), (lr, lg, lb, lw), mb, kr, (c, m, y), _, _ = row
    if model == COMPACT:
        return [ch(0, "dimmer", 255), ch(1, "red", r), ch(2, "green", g), ch(3, "blue", b), ch(4, "white", w), ch(5, "amber", a)]
    if model == LYRE:
        return [ch(6, "dimmer", 255), ch(7, "red", lr), ch(8, "green", lg), ch(9, "blue", lb), ch(10, "white", lw), ch(12, "color jump", 0)]
    if model == SHEHDS:
        return [ch(2, "dimmer", 255), ch(3, "red", lr), ch(4, "green", lg), ch(5, "blue", lb), ch(6, "white", lw), ch(9, "color_macro", 0)]
    if model == ADJ:
        return [ch(0, "red", r), ch(1, "green", g), ch(2, "blue", b), ch(3, "amber", a), ch(4, "dimmer", 255), ch(5, "strobe_effect", 0)]
    if model == MINIBEAM:
        return [ch(5, "dimmer", 255), ch(7, "rainbow_color", mb), ch(8, "gobo", 0)]
    if model == KR:  # canaux 16-bit Extended (cf add_krypton.py)
        return [ch(0, "shutter", 35), ch(1, "dimmer", 255), ch(2, "dimmer_fine", 0), ch(3, "color", kr), ch(4, "color_fine", 0)]
    if model == BB:  # meme ouverture que les CP_TOUT_* (add_pro_show.py)
        return [ch(0, "dimmer", 255), ch(1, "udimmer", 255), ch(34, "iris", 255), ch(35, "uiris", 255), ch(36, "shutter", 0),
                ch(6, "cyan", c), ch(7, "ucyan", 0), ch(8, "Cyan Control", 0), ch(12, "magenta", m), ch(13, "umagenta", 0),
                ch(14, "Magenta Control", 0), ch(9, "yellow", y), ch(10, "uyellow", 0), ch(11, "Yellow Control", 0),
                ch(15, "color", 0), ch(16, "ucolor", 0), ch(17, "Designer Control", 0)]
    return None


def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    byf = {}
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if "model" in kv and "id" in kv and chans(kv["model"], COLORS[0]) is not None:
            byf.setdefault(kv["model"], []).append((int(kv.get("address", 0)), int(kv["id"]), kv["name"]))
    return {m: [(fid, nm) for _, fid, nm in sorted(v)] for m, v in byf.items()}


def write_scene(row, byf):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    for m, lst in byf.items():
        out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, m) for fid, nm in lst]
    out += ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
    for m, lst in byf.items():
        for fid, _ in lst:
            out += ['      <Fixture id="%d">' % fid] + chans(m, row) + ['      </Fixture>']
    out += ['    </Step>', '  </Steps>', '</Scene>']
    open(os.path.join(SCENES, row[0] + ".scex"), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return row[0] + ".scex"


def button(line, col, fname, title, rgb, led):
    note = (5 - line) * 8 + (col - 1)
    return ("line = %d\ncolumn = %d\nname = %s\ntitle = %s\ncolor = %d\nmasterspeedfader = 0\n"
            "trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
            "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
            "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = %d\n"
            "trigger_midiout_data_off = %d\n" % (line, col, fname, title, rgb, DEVICE, note, DEVICE, note, led[0], led[1]))


def main():
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_or_noir : Sweetlight est ouvert : ferme-le d'abord (il reecrit live.ini en quittant)")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_or_noir.py"]) != 0:
            sys.exit("add_or_noir : sauvegarde impossible : rien n'a ete modifie")
    for f in os.listdir(SCENES):
        if f.startswith("ON_"): os.remove(os.path.join(SCENES, f))
    byf = fixtures()
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf"); t = raw.decode("utf-8-sig")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % re.escape(PAGE), t)
    if not m: sys.exit("add_or_noir : pas de page %s (lancer add_couleur_plus.py d'abord)" % PAGE)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t)); seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = ON_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1))) for b in keep}
    new = []
    for row, (line, col) in zip(COLORS, CELLS):
        if (line, col) in busy:
            print("  case (%d,%d) occupee : %s non ajoute" % (line, col, row[0])); continue
        new.append(button(line, col, write_scene(row, byf), row[0][3:], row[6], row[7]))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join("[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_or_noir : %d boutons (%s) sur page %s, machines : %s" %
          (len(new), ", ".join(r[0][3:] for r in COLORS), PAGE, ", ".join("%s x%d" % (k.strip(), len(v)) for k, v in byf.items())))


if __name__ == "__main__":
    main()
