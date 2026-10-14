#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page ADJ (8 PAR ADJ) : plus de couleurs + clignotements, chenillards et effets, rangee comme l'APC40.

Grille 5 x 8 = les 40 pads de l'APC40 (meme case a l'ecran et sur l'APC40) :
  L1  les 8 couleurs existantes (blanc ... rose)              - boutons existants, seulement deplaces
  L2  multicouleur (existant) + 7 couleurs en plus
  L3  clignotements : strobe lent/rapide, clignote, alterne, flash aleatoire, blinder, respiration, noir
  L4  chenillards : un par un, aller-retour, remplissage, centre->ext, ext->centre, deux par deux,
      vague, chenillard arc-en-ciel
  L5  effets de couleur : arc-en-ciel, arc-en-ciel decale, police, feu, disco, etoiles, fondu, aleatoire
+ page STROBE ligne 5 : ADJ_STROBE_LENT / MOYEN / RAPIDE (comme les autres familles)

Lignes 3-4 (sauf blinder / chenillard arc-en-ciel) ne pilotent QUE l'intensite (+ strobe) : elles
prennent la couleur choisie en L1/L2 (ROUGE puis CHENILLARD = chenillard rouge). Les effets animes
suivent le fader Vitesse (masterspeedfader).

Script additif et re-executable : il ne gere que les scenes ADJFX_* et leurs boutons, deplace les 9
boutons ADJ existants (ligne/colonne seulement, leur MIDI est garde) et laisse le reste du show intact.
MIDI : device 9 (port du pont "SweetLight-P8-PAR ADJ"), note = (5-ligne)*8 + colonne-1.

Usage : python3 tools/add_adj_effets.py [dossier_du_show]   (Sweetlight ferme, apres midi_adj.py)
"""
import colorsys, math, os, random, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(SCRIPT_DIR), "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
PAGE, DEVICE, MODEL = "ADJ", 9, "par adj "
CH = {"red": 0, "green": 1, "blue": 2, "amber": 3, "dimmer": 4, "strobe_effect": 5}
random.seed(7)                                    # effets "aleatoires" identiques a chaque generation

# Boutons existants -> nouvelle case (fichier de scene -> (ligne, colonne))
MOVE = {"BLANC_ADJ.scex": (1, 1), "ROUGE_ADJ.scex": (1, 2), "ORANGE_ADJ.scex": (1, 3), "JAUNE_ADJ.scex": (1, 4),
        "VERT_ADJ.scex": (1, 5), "BLEU_ADJ.scex": (1, 6), "VIOLET_ADJ.scex": (1, 7), "ROSE_ADJ.scex": (1, 8),
        "LED_ADJ_MULTICOULEUR.scex": (2, 1)}

APC = {"blanc": (3, 1), "rouge": (5, 6), "orange": (8, 61), "jaune": (11, 18), "vert": (21, 23), "bleu": (3, 1),
       "violet": (49, 50), "rose": (53, 54), "magenta": (53, 54), "cyan": (37, 38), "ambre": (8, 61),
       "lavande": (49, 50)}
LINE_LED = {2: (3, 1), 3: (49, 50), 4: (53, 54), 5: (5, 6)}


def rgba(r, g, b, a=0):
    return {"red": r, "green": g, "blue": b, "amber": a}


COLORS2 = [("CYAN", rgba(0, 255, 255)), ("MAGENTA", rgba(255, 0, 255)), ("AMBRE", rgba(255, 60, 0, 255)),
           ("BLANC_CHAUD", rgba(255, 150, 40, 255)), ("BLEU_CIEL", rgba(60, 160, 255)),
           ("VERT_POMME", rgba(120, 255, 0)), ("LAVANDE", rgba(150, 90, 255))]


def hue(h):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, 1, 1)
    return rgba(int(r * 255), int(g * 255), int(b * 255))


def fixtures():
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    fx = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == MODEL:
            fx.append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return [(fid, nm) for _, fid, nm in sorted(fx)]


def write_scene(fname, fx, steps, fade=False):
    """steps = [(duree_ms, [canaux du PAR 0, canaux du PAR 1, ...])], canaux = {nom: valeur}."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, MODEL) for fid, nm in fx]
    out += ['  </Fixtures>', '  <Steps>']
    for length, per in steps:
        out.append('    <Step length="%d">' % length)
        for (fid, _), chans in zip(fx, per):
            out.append('      <Fixture id="%d">' % fid)
            for name, v in sorted(chans.items(), key=lambda kv: CH[kv[0]]):
                f = ' fade="1"' if fade and name != "strobe_effect" else ""
                out.append('        <Channel index="%d" name="%s" value="%d"%s/>' % (CH[name], name, v, f))
            out.append('      </Fixture>')
        out.append('    </Step>')
    out += ['  </Steps>', '</Scene>']
    os.makedirs(SCENES, exist_ok=True)
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


def build(fx):
    n = len(fx)
    D = lambda v: {"dimmer": v, "strobe_effect": 0}            # intensite seule (garde la couleur)
    same = lambda c: [dict(c) for _ in range(n)]
    lit = lambda on: [D(255 if k in on else 0) for k in range(n)]
    half = n // 2
    centre = [[half - 1 - k, half + k] for k in range(half)]    # 3-4, 2-5, 1-6, 0-7 (8 PAR)
    E = []                                                      # (ligne, col, titre, steps, fade, anime)

    for c, (nm, col) in enumerate(COLORS2, start=2):
        E.append((2, c, nm, [(500, same(dict(col, dimmer=255, strobe_effect=0)))], True, False))

    # L3 : clignotements
    E += [(3, 1, "STROBE_LENT", [(500, same({"dimmer": 255, "strobe_effect": 60}))], False, False),
          (3, 2, "STROBE_RAPIDE", [(500, same({"dimmer": 255, "strobe_effect": 230}))], False, False),
          (3, 3, "CLIGNOTE", [(300, same(D(255))), (300, same(D(0)))], False, True),
          (3, 4, "ALTERNE", [(350, lit(range(0, n, 2))), (350, lit(range(1, n, 2)))], False, True),
          (3, 5, "FLASH_ALEATOIRE", [(90, lit(random.sample(range(n), 2))) for _ in range(16)], False, True),
          (3, 6, "BLINDER", [(80, same(dict(rgba(255, 255, 255, 255), dimmer=255, strobe_effect=0))),
                             (80, same(dict(rgba(255, 255, 255, 255), dimmer=0, strobe_effect=0)))], False, True),
          (3, 7, "RESPIRATION", [(1500, same(D(255))), (1500, same(D(20)))], True, True),
          (3, 8, "NOIR", [(500, same({"dimmer": 0, "strobe_effect": 0}))], False, False)]

    # L4 : chenillards (intensite seule)
    pingpong = list(range(n)) + list(range(n - 2, 0, -1))
    E += [(4, 1, "CHENILLARD", [(150, lit([k])) for k in range(n)], False, True),
          (4, 2, "ALLER_RETOUR", [(120, lit([k])) for k in pingpong], False, True),
          (4, 3, "REMPLISSAGE", [(180, lit(range(k + 1))) for k in range(n)] + [(400, lit(range(n))), (250, lit([]))],
           False, True),
          (4, 4, "CENTRE_EXT", [(200, lit(p)) for p in centre], False, True),
          (4, 5, "EXT_CENTRE", [(200, lit(p)) for p in reversed(centre)], False, True),
          (4, 6, "DEUX_PAR_DEUX", [(200, lit([k, (k + 1) % n])) for k in range(0, n, 2)], False, True),
          (4, 7, "VAGUE", [(140, [D(int(255 * (0.5 + 0.5 * math.cos(2 * 3.14159 * (k - s) / n))))
                                  for k in range(n)]) for s in range(n)], True, True),
          (4, 8, "CHENILLARD_ARC_EN_CIEL", [(160, [dict(hue(k / n), dimmer=255 if k == s else 0, strobe_effect=0)
                                                   for k in range(n)]) for s in range(n)], False, True)]

    # L5 : effets de couleur
    rainbow = [(600, same(dict(hue(s / 12), dimmer=255, strobe_effect=0))) for s in range(12)]
    E += [(5, 1, "ARC_EN_CIEL", rainbow, True, True),
          (5, 2, "ARC_EN_CIEL_DECALE", [(400, [dict(hue((k + s) / n), dimmer=255, strobe_effect=0) for k in range(n)])
                                        for s in range(n)], True, True),
          (5, 3, "POLICE", [(250, [dict(rgba(255, 0, 0) if (k < half) == (s == 0) else rgba(0, 0, 255),
                                        dimmer=255, strobe_effect=0) for k in range(n)]) for s in (0, 1)], False, True),
          (5, 4, "FEU", [(110, [dict(rgba(255, random.randint(20, 90), 0, random.randint(0, 120)),
                                     dimmer=random.randint(120, 255), strobe_effect=0) for _ in range(n)])
                         for _ in range(12)], True, True),
          (5, 5, "DISCO", [(300, [dict(hue(random.random()), dimmer=255, strobe_effect=0) for _ in range(n)])
                           for _ in range(10)], False, True),
          (5, 6, "ETOILES", [(120, [dict(rgba(255, 255, 255, 120), dimmer=255 if k in on else 0, strobe_effect=0)
                                    for k in range(n)]) for on in [random.sample(range(n), 1) for _ in range(14)]],
           False, True),
          (5, 7, "FONDU_COULEURS", [(2500, same(dict(c, dimmer=255, strobe_effect=0)))
                                    for c in (rgba(255, 0, 0), rgba(255, 0, 255), rgba(0, 0, 255), rgba(0, 255, 255),
                                              rgba(0, 255, 0), rgba(255, 200, 0))], True, True),
          (5, 8, "COULEUR_ALEATOIRE", [(700, same(dict(hue(random.random()), dimmer=255, strobe_effect=0)))
                                       for _ in range(10)], False, True)]
    return E


def button(line, col, fname, title, rgb, anim):
    note = (5 - line) * 8 + (col - 1)
    word = next((w for w in APC if w in title.lower()), None)
    on, off = APC[word] if word else LINE_LED.get(line, (3, 1))
    s = "line = %d\ncolumn = %d\nname = %s\ntitle = %s\n" % (line, col, fname, title)
    if rgb is not None: s += "color = %d\n" % rgb
    s += ("masterspeedfader = %d\ntrigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\n"
          "trigger_midi_note = %d\ntrigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
          "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = %d\ntrigger_midiout_data_off = %d\n"
          % (1 if anim else 0, DEVICE, note, DEVICE, note, on, off))
    if anim: s += "speed_slider = yes\npreset_step = 5\n"
    return s


def strobe_page(fx):
    """Page STROBE, ligne 5 : strobe ADJ lent / moyen / rapide (comme les autres familles, L1-L4).
    Intensite + strobe seulement : garde la couleur choisie. MIDI device 4 (page STROBE du pont)."""
    icon = os.path.join(os.path.dirname(SCRIPT_DIR), "assets", "icons", "strobe.png")
    t = open(LIVE, encoding="utf-8-sig").read()
    m = re.search(r"(?m)^\[page(\d+)\]\nname = STROBE\n", t)
    if not m: return
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t))
    seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = ADJFX_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
            for b in keep}
    new = []
    for col, (nm, v) in enumerate([("LENT", 40), ("MOYEN", 120), ("RAPIDE", 220)], start=1):
        if (5, col) in busy: continue
        f = write_scene("ADJFX_ADJ_STROBE_%s.scex" % nm, fx, [(500, [{"dimmer": 255, "strobe_effect": v}] * len(fx))])
        note = col - 1                                    # ligne 5 : notes 0-7
        new.append("line = 5\ncolumn = %d\nname = %s\ntitle = ADJ_STROBE_%s\nimgpath = %s\nmasterspeedfader = 0\n"
                   "trigger_midi_device = 4\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
                   "trigger_midi_control = 0\ntrigger_midiout_device = 4\ntrigger_midiout_channel = 1\n"
                   "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = 3\n"
                   "trigger_midiout_data_off = 1\n" % (col, f, nm, icon, note, note))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("  page STROBE : %d strobes ADJ (ligne 5)" % len(new))


def main():
    if not os.path.isfile(LIVE): sys.exit("add_adj_effets : introuvable : " + LIVE)
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_adj_effets : Sweetlight est ouvert : ferme-le d'abord")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_adj_effets.py"]) != 0:
            sys.exit("add_adj_effets : sauvegarde impossible")
    fx = fixtures()
    if not fx: sys.exit("add_adj_effets : aucun PAR ADJ dans fixtures.ini")
    for f in os.listdir(SCENES):
        if f.startswith("ADJFX_"): os.remove(os.path.join(SCENES, f))

    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    if not m: sys.exit("add_adj_effets : page %s introuvable" % PAGE)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t))
    seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = []
    for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg):
        name = re.search(r"(?m)^name = (.*)$", b).group(1)
        if name.startswith("ADJFX_"): continue
        if name in MOVE:                           # range comme l'APC40 (ligne/colonne seulement)
            l, c = MOVE[name]
            b = re.sub(r"(?m)^line = \d+", "line = %d" % l, b, count=1)
            b = re.sub(r"(?m)^column = \d+", "column = %d" % c, b, count=1)
        keep.append(b)
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
            for b in keep}
    new = []
    for line, col, title, steps, fade, anim in build(fx):
        if (line, col) in busy:
            print("  case L%dC%d occupee : %s non ajoute" % (line, col, title)); continue
        f = write_scene("ADJFX_%s.scex" % title, fx, steps, fade)
        first = steps[0][1][0]
        rgb = (first["red"] << 16 | first["green"] << 8 | first["blue"]) if line == 2 else None
        new.append(button(line, col, f, title, rgb, anim))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    strobe_page(fx)
    print("add_adj_effets : %d PAR ADJ, %d boutons existants ranges, %d couleurs/effets ajoutes" %
          (len(fx), sum(1 for b in keep if re.search(r"(?m)^name = (.*)$", b).group(1) in MOVE), len(new)))


if __name__ == "__main__":
    main()
