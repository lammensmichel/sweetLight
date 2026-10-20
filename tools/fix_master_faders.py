#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Corrige les master faders du show (faders 1, 2 et 4 de l'APC40) - re-executable.

  - "Puissance faisceau" : l'intensite de TOUTES les machines a faisceau, Krypton et PAR ADJ compris
  - "Vitesse"            : + la vitesse pan/tilt des Krypton (a tester : chez Martin, valeur haute = lent)
  - "Hazer Fan"          : liste videe - le bouton HAZER_FAN_STEP, sur le meme fader physique, fait le
                           travail (sinon double commande : la ventilation montait au carre), comme Fog
Le reste de live.ini n'est pas touche. Usage : python3 tools/fix_master_faders.py [dossier_du_show]
"""
import os, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(SCRIPT_DIR), "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
POWER = {"Lyre Ali express": "dimmer", "JB systems Accu-Compact": "dimmer", "minibeamstpotled": "dimmer",
         "MAC250_KRYPTON": "dimmer", "par adj ": "dimmer"}
SPEED = {"Lyre Ali express": "motor speed", "minibeamstpotled": "pantilt_speed", "MAC250_KRYPTON": "pantilt_speed"}
TETES = {"Lyre Ali express": "dimmer", "MAC250_KRYPTON": "dimmer", "minibeamstpotled": "dimmer"}  # tetes mobiles
PARCOMPACT = {"JB systems Accu-Compact": "dimmer", "par adj ": "dimmer"}                            # projecteurs fixes
# Faders en PLUS (knobs de l'APC40, les 8 faders etant pris) : (nom, {modele: canal}, CC du knob)
ROTCOULEUR = {"MAC250_KRYPTON": "color", "minibeamstpotled": "rainbow_color"}  # defile la couleur (Krypton+minibeam)
STROBE_G = {"JB systems Accu-Compact": "strobe_dimmer", "Lyre Ali express": "strobe_speed",
            "minibeamstpotled": "strobe_speed", "par adj ": "strobe_effect"}
# Les 8 faders physiques de l'APC40 envoient CC7 sur les canaux 1..8. Les faders 1..6 sont pris par
# Puissance..Intensite PAR+Compact ; on relie les 2 EXTRA aux 2 DERNIERS faders physiques (canal 7 et 8).
# (nom, {modele: canal_dmx}, canal_midi, CC)
EXTRA = [("Rotation couleur", ROTCOULEUR, 7, 7), ("Strobe global", STROBE_G, 8, 7)]
APC_DEVICE = 7


def ids_by_model():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = {}
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if "model" in kv: out.setdefault(kv["model"], []).append((int(kv["address"]), kv["id"]))
    return {m: [i for _, i in sorted(v)] for m, v in out.items()}


def main():
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("fix_master_faders : Sweetlight est ouvert : ferme-le d'abord")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant fix_master_faders.py"]) != 0:
            sys.exit("fix_master_faders : sauvegarde impossible")
    ids = ids_by_model()
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")

    def build(table):
        return "".join("%s,%s|" % (i, ch) for model, ch in table.items() for i in ids.get(model, []))

    # ===== PANNEAU DE FADERS RECONSTRUIT ENTIEREMENT, ordre fixe =====
    # L'ordre d'affichage (gauche->droite) du panneau de droite de Sweetlight colle a l'ordre physique
    # des faders de l'APC40 : les 8 faders de piste envoient CC7 sur les canaux 1..8, le GROS fader
    # Master envoie CC14 (canal 1) et pilote l'allumage general (place en dernier, a droite, comme sur
    # l'APC40). Reconstruction complete -> re-executable et toujours dans le meme ordre.
    #   (titre, type_fader [1=vitesse, 0=normal], liste de canaux, canal MIDI, CC)
    ORDER = [("Intensite tetes",       0, build(TETES),      1, 7),    # fader 1
             ("Intensite PAR+Compact", 0, build(PARCOMPACT), 2, 7),    # fader 2
             ("Vitesse",               1, build(SPEED),      3, 7),    # fader 3
             ("Rotation couleur",      0, build(ROTCOULEUR), 4, 7),    # fader 4
             ("Strobe global",         0, build(STROBE_G),   5, 7),    # fader 5
             ("Rotation Lyre",         0, "",                6, 7),    # fader 6 (bouton associe)
             ("Hazer Fog",             0, "",                7, 7),    # fader 7 (bouton associe)
             ("Hazer Fan",             0, "",                8, 7),    # fader 8 (bouton associe)
             ("Allumage general",      0, build(POWER),      1, 14)]   # GROS MASTER = toutes machines
    N = len(ORDER)

    # 1) section [master_faders] reecrite de zero
    sec = ["[master_faders]"]
    for i, (cap, typ, v8, ch, cc) in enumerate(ORDER):
        sec += ["type_fader%d = %d" % (i, typ), "caption_fader%d = %s" % (i, cap),
                "v8_master_fader%d = %s" % (i, v8)]
    sec += ["live_mobile_fader%d = 1" % i for i in range(N)]
    t = re.sub(r"(?ms)^\[master_faders\]\n.*?(?=^\[|\Z)", "\n".join(sec) + "\n", t, count=1)

    # 2) [live] : nombre de faders + liaisons MIDI (on efface toutes les anciennes, on reecrit en ordre)
    t = re.sub(r"(?m)^master_faders = \d+", "master_faders = %d" % N, t, count=1)
    t = re.sub(r"(?m)^fader\d+_midi_\w+ = .*\n", "", t)
    binds = "".join(
        "fader%d_midi_device = %d\nfader%d_midi_channel = %d\nfader%d_midi_type = 1\n"
        "fader%d_midi_note = %d\nfader%d_midi_control = 0\n" % (i, APC_DEVICE, i, ch, i, i, cc, i)
        for i, (cap, typ, v8, ch, cc) in enumerate(ORDER))
    t = re.sub(r"(?m)^(master_faders = \d+\n)", r"\1" + binds, t, count=1)

    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("fix_master_faders : panneau reconstruit (%d faders), ordre physique APC40 :" % N)
    for i, (cap, typ, v8, ch, cc) in enumerate(ORDER):
        print("  %-12s -> %s" % ("GROS MASTER" if cc == 14 else "fader %d" % ch, cap))


if __name__ == "__main__":
    main()
