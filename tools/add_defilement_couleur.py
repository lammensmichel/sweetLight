#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page COULEUR+ : boutons de DEFILEMENT des couleurs a vitesse fixe (STOP / LENT / MOYEN / RAPIDE)
sur les 6 Krypton (roue de couleur en rotation continue) et les 2 minibeams (rainbow_color).
Remplace le knob "Rotation couleur" (un master fader ne sait pas se limiter a la petite plage de
rotation 208-226 du Krypton -> inutilisable en progressif). Chaque bouton ouvre shutter+dimmer pour
etre visible tout de suite. Scenes CDEF_*.scex, re-executable.
Usage : python3 tools/add_defilement_couleur.py [dossier_du_show]   (Sweetlight ferme)

Valeurs Krypton = plage "clock" (rotation horaire) 208-226 du manuel Martin (220 = KR_COULEUR_AUTO).
Valeurs minibeam rainbow_color = AUTOUR de 200 (= MINIBEAM_ARC_EN_CIEL) : A VERIFIER (profil custom,
la vraie plage de vitesse n'est pas documentee ; si lent/moyen/rapide ne changent rien, me le dire)."""
import os, re, sys, subprocess
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini"); SCENES = os.path.join(BASE, "scenes")
ICON = os.path.join(REPO, "assets", "icons", "rotate.png")
PAGE, DEVICE = "COULEUR+", 8
KR, MB = "MAC250_KRYPTON", "minibeamstpotled"
# canaux : Krypton shutter0 dimmer1 color3 ; minibeam dimmer5 rainbow_color7
# (titre, krypton_color, minibeam_rainbow)
VITESSES = [("CDEF_STOP",   0,   1),     # couleur fixe (blanc Krypton / 1ere couleur minibeam)
            ("CDEF_LENT",   210, 160),
            ("CDEF_MOYEN",  218, 200),
            ("CDEF_RAPIDE", 226, 240)]
CELLS = [(4, 8), (5, 6), (5, 7), (5, 8)]   # cases libres de COULEUR+

def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    byf = {KR: [], MB: []}
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") in byf: byf[kv["model"]].append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return {m: [(fid, nm) for _, fid, nm in sorted(v)] for m, v in byf.items() if v}

def write_scene(fname, byf, kr_col, mb_rb):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    for m, lst in byf.items():
        out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, m) for fid, nm in lst]
    out += ['  </Fixtures>', '  <Steps>', '    <Step length="500">']
    for fid, _ in byf.get(KR, []):
        out += ['      <Fixture id="%d">' % fid,
                '        <Channel index="0" name="shutter" value="35"/>',
                '        <Channel index="1" name="dimmer" value="255"/>',
                '        <Channel index="3" name="color" value="%d"/>' % kr_col,
                '      </Fixture>']
    for fid, _ in byf.get(MB, []):
        out += ['      <Fixture id="%d">' % fid,
                '        <Channel index="5" name="dimmer" value="255"/>',
                '        <Channel index="7" name="rainbow_color" value="%d"/>' % mb_rb,
                '      </Fixture>']
    out += ['    </Step>', '  </Steps>', '</Scene>']
    os.makedirs(SCENES, exist_ok=True)
    open(os.path.join(SCENES, fname + ".scex"), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname + ".scex"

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
            sys.exit("add_defilement_couleur : Sweetlight est ouvert")
        subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_defilement_couleur.py"])
    for f in os.listdir(SCENES):
        if f.startswith("CDEF_"): os.remove(os.path.join(SCENES, f))
    byf = fixtures()
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf"); t = raw.decode("utf-8-sig")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % re.escape(PAGE), t); pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t)); seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = CDEF_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1))) for b in keep}
    new = []
    for (title, kr, mb), (line, col) in zip(VITESSES, CELLS):
        if (line, col) in busy: continue
        new.append(button(line, col, write_scene(title, byf, kr, mb), title))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join("[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_defilement_couleur : %d boutons (STOP/LENT/MOYEN/RAPIDE) sur page %s, Krypton:%d minibeam:%d" %
          (len(new), PAGE, len(byf.get(KR, [])), len(byf.get(MB, []))))

if __name__ == "__main__":
    main()
