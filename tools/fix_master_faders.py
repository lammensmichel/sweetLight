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
EXTRA = [("Rotation couleur", ROTCOULEUR, 48), ("Strobe global", STROBE_G, 49)]   # knobs du haut CC 48, 49 (canal 1)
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

    def fader_index(caption):
        m = re.search(r"(?m)^caption_fader(\d+) = %s$" % re.escape(caption), t)
        if not m: sys.exit("fix_master_faders : fader '%s' introuvable" % caption)
        return m.group(1)

    def rename(old, new):
        nonlocal t
        t = re.sub(r"(?m)^(caption_fader\d+ = )%s$" % re.escape(old), r"\g<1>%s" % new, t, count=1)

    def set_list(n, value):
        nonlocal t
        t = re.sub(r"(?m)^(v8_master_fader%s = ).*$" % n, lambda m: m.group(1) + value, t, count=1)

    def build(table):
        return "".join("%s,%s|" % (i, ch) for model, ch in table.items() for i in ids.get(model, []))

    def add_or_update_extra_fader(name, value, knob_cc):
        nonlocal t
        m = re.search(r"(?m)^caption_fader(\d+) = %s$" % re.escape(name), t)
        if m:                                          # existe deja -> maj de la liste de canaux
            set_list(m.group(1), value); return
        n = int(re.search(r"(?m)^master_faders = (\d+)", t).group(1))   # prochain index = nb actuel
        # 1) section [master_faders] : ajouter type/caption/v8/live_mobile a la fin de la section
        ms = re.search(r"(?ms)^\[master_faders\]\n(.*?)(?=^\[)", t)
        block = ms.group(1).rstrip("\n")
        block += ("\ntype_fader%d = 0\ncaption_fader%d = %s\nv8_master_fader%d = %s\nlive_mobile_fader%d = 1\n"
                  % (n, n, name, n, value, n))
        t = t[:ms.start(1)] + block + "\n" + t[ms.end(1):]
        # 2) [live] : incrementer master_faders et ajouter la liaison MIDI faderN+1 sur le knob
        t = re.sub(r"(?m)^master_faders = \d+", "master_faders = %d" % (n + 1), t, count=1)
        bind = ("fader%d_midi_device = %d\nfader%d_midi_channel = 1\nfader%d_midi_type = 1\n"
                "fader%d_midi_note = %d\nfader%d_midi_control = 0\n"
                % (n + 1, APC_DEVICE, n + 1, n + 1, n + 1, knob_cc, n + 1))
        t = re.sub(r"(?m)^(master_faders = \d+\n)", r"\1" + bind, t, count=1)

    set_list(fader_index("Puissance faisceau"), build(POWER))
    set_list(fader_index("Vitesse"), build(SPEED))
    set_list(fader_index("Hazer Fan"), "")
    # Faders 6 et 7 (ex "Change Couleur" vides) -> deux gradateurs de groupe
    rename("Change Couleur LYRES", "Intensite tetes")
    set_list(fader_index("Intensite tetes"), build(TETES))
    rename("Change Couleur PAR", "Intensite PAR+Compact")
    set_list(fader_index("Intensite PAR+Compact"), build(PARCOMPACT))

    # Faders en plus, relies aux knobs de l'APC40 (re-executable : met a jour s'ils existent deja)
    for name, table, cc in EXTRA:
        add_or_update_extra_fader(name, build(table), cc)
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("fix_master_faders : Puissance=%d, Vitesse=%d, Intensite tetes=%d, Intensite PAR+Compact=%d, Hazer Fan=bouton" %
          (sum(len(ids.get(m, [])) for m in POWER), sum(len(ids.get(m, [])) for m in SPEED),
           sum(len(ids.get(m, [])) for m in TETES), sum(len(ids.get(m, [])) for m in PARCOMPACT)))


if __name__ == "__main__":
    main()
