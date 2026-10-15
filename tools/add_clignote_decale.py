#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Page STROBE : clignotements DECALES - les machines s'allument/s'eteignent en decalage, jamais
toutes ensemble. Deux blocs dans les cases libres de la page STROBE :

  Colonne 5 - DECALE par GROUPE (motif "rotatif" : la moitie allumee tourne) :
     L1 TOUT | L2 LYRES | L3 TOUTES_TETES | L4 KRYPTON | L5 PAR_COMPACT
  Colonnes 6-8 - plusieurs MOTIFS decales sur TOUTES les machines (ordre des adresses DMX) :
     chenillard, deux/trois par deux/trois, pair-impair, inverse (trou qui tourne), aller-retour,
     remplissage, aleatoire, vague, quarts, centre->exterieur

Dimmer seul (garde la couleur choisie : presser une couleur d'abord). Suivent le fader Vitesse.
Script additif re-executable : ne gere que les scenes CD_*.scex et leurs boutons sur STROBE.
Usage : python3 tools/add_clignote_decale.py [dossier_du_show]   (Sweetlight ferme)
"""
import math, os, random, re, sys, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
ICON = os.path.join(REPO, "assets", "icons", "strobe.png")
PAGE, DEVICE = "STROBE", 4
random.seed(5)
LYRE, COMPACT, MINIBEAM, KR, PAR = "Lyre Ali express", "JB systems Accu-Compact", "minibeamstpotled", "MAC250_KRYPTON", "par adj "
DIMMER = {LYRE: 6, COMPACT: 0, MINIBEAM: 5, KR: 1, PAR: 4}
ALL = [COMPACT, LYRE, MINIBEAM, KR, PAR]

# col 5 : un "rotatif" par groupe
GROUPS = [(1, "DECALE_TOUT", ALL), (2, "DECALE_LYRES", [LYRE]), (3, "DECALE_TOUTES_TETES", [LYRE, KR, MINIBEAM]),
          (4, "DECALE_KRYPTON", [KR]), (5, "DECALE_PAR_COMPACT", [PAR, COMPACT])]


# --- motifs : (nom, fonction(N) -> liste de pas ; un pas = liste de N niveaux 0..255) ---
def rotatif(n):      # moitie allumee qui tourne
    w = max(1, n // 2); return [[255 if ((i - s) % n) < w else 0 for i in range(n)] for s in range(n)]
def chenillard(n):   return [[255 if i == s else 0 for i in range(n)] for s in range(n)]
def deux(n):         return [[255 if i // 2 == s else 0 for i in range(n)] for s in range((n + 1) // 2)]
def trois(n):        return [[255 if i // 3 == s else 0 for i in range(n)] for s in range((n + 2) // 3)]
def pair_impair(n):  return [[255 if i % 2 == s else 0 for i in range(n)] for s in (0, 1)]
def inverse(n):      return [[0 if i == s else 255 for i in range(n)] for s in range(n)]      # trou qui tourne
def aller_retour(n): seq = list(range(n)) + list(range(n - 2, 0, -1)); return [[255 if i == s else 0 for i in range(n)] for s in seq]
def remplissage(n):  return [[255 if i <= s else 0 for i in range(n)] for s in range(n)] + [[0] * n]
def aleatoire(n):    return [[255 if i in set(random.sample(range(n), max(1, n // 3))) else 0 for i in range(n)] for _ in range(16)]
def vague(n):        return [[int(127 + 128 * math.cos(2 * math.pi * (i / n - s / 12))) for i in range(n)] for s in range(12)]
def quarts(n):       return [[255 if (i * 4) // n == s else 0 for i in range(n)] for s in range(4)]
def centre_ext(n):   # du milieu vers l'exterieur
    c = (n - 1) / 2; order = sorted(range(n), key=lambda i: abs(i - c)); rings = []
    for d in range((n + 1) // 2 + 1):
        on = [i for i in range(n) if round(abs(i - c)) == d]
        if on: rings.append([255 if i in on else 0 for i in range(n)])
    return rings or [[255] * n]

# colonnes 6-8 : motifs sur TOUTES les machines
PATTERNS = [(1, 6, "CHASE_TOUT", chenillard), (2, 6, "DEUX_PAR_DEUX", deux), (3, 6, "TROIS_PAR_TROIS", trois),
            (4, 6, "PAIR_IMPAIR", pair_impair), (5, 6, "REMPLISSAGE", remplissage),
            (1, 7, "TROU_TOURNANT", inverse), (2, 7, "ALLER_RETOUR", aller_retour), (3, 7, "VAGUE_DECALEE", vague),
            (4, 7, "QUARTS", quarts), (5, 7, "CENTRE_EXT", centre_ext),
            (1, 8, "ALEATOIRE", aleatoire)]


def fixtures(models):
    t = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = []
    for b in re.findall(r"(?ms)^\[[^\]\n]+\]\n(.*?)(?=^\[|\Z)", t):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") in models:
            out.append((int(kv["address"]), int(kv["id"]), kv["name"], kv["model"]))
    return [(fid, nm, mdl) for _, fid, nm, mdl in sorted(out)]       # ordre des adresses DMX


def write_scene(fname, fx, steps):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % (fid, nm, mdl) for fid, nm, mdl in fx]
    out += ['  </Fixtures>', '  <Steps>']
    for levels in steps:
        out.append('    <Step length="140">')
        for (fid, _, mdl), v in zip(fx, levels):
            out += ['      <Fixture id="%d">' % fid,
                    '        <Channel index="%d" name="dimmer" value="%d"/>' % (DIMMER[mdl], max(0, min(255, int(v)))),
                    '      </Fixture>']
        out.append('    </Step>')
    out += ['  </Steps>', '</Scene>']
    os.makedirs(SCENES, exist_ok=True)
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


def button(line, col, fname, title):
    note = (5 - line) * 8 + (col - 1)
    return ("line = %d\ncolumn = %d\nname = %s\ntitle = %s\nimgpath = %s\nmasterspeedfader = 1\n"
            "trigger_midi_device = %d\ntrigger_midi_channel = 1\ntrigger_midi_type = 0\ntrigger_midi_note = %d\n"
            "trigger_midi_control = 0\ntrigger_midiout_device = %d\ntrigger_midiout_channel = 1\n"
            "trigger_midiout_type = 0\ntrigger_midiout_note = %d\ntrigger_midiout_data = 5\ntrigger_midiout_data_off = 6\n"
            "speed_slider = yes\npreset_step = 5\n" % (line, col, fname, title, ICON, DEVICE, note, DEVICE, note))


def main():
    if not os.path.isfile(LIVE): sys.exit("add_clignote_decale : introuvable : " + LIVE)
    if os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep):
        if subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0:
            sys.exit("add_clignote_decale : Sweetlight est ouvert : ferme-le d'abord")
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_clignote_decale.py"]) != 0:
            sys.exit("add_clignote_decale : sauvegarde impossible")
    for f in os.listdir(SCENES):
        if f.startswith("CD_"): os.remove(os.path.join(SCENES, f))
    allfx = fixtures(ALL)
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % PAGE, t)
    if not m: sys.exit("add_clignote_decale : page %s introuvable" % PAGE)
    pn = m.group(1)
    nxt = re.compile(r"(?m)^\[(?!page%s_button)" % pn).search(t, m.end())
    start, end = m.start(), (nxt.start() if nxt else len(t))
    seg = t[start:end]
    head = re.match(r"(?ms)^\[page%s\]\n(.*?)(?=^\[page%s_button|\Z)" % (pn, pn), seg).group(1)
    keep = [b for b in re.findall(r"(?ms)^\[page%s_button\d+\]\n(.*?)(?=^\[|\Z)" % pn, seg)
            if not re.search(r"(?m)^name = CD_", b)]
    busy = {(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
            for b in keep}
    new = []
    for line, title, models in GROUPS:                         # col 5 : rotatif par groupe
        fx = fixtures(models)
        if not fx or (line, 5) in busy: continue
        new.append(button(line, 5, write_scene("CD_%s.scex" % title, fx, rotatif(len(fx))), title))
    for line, col, title, fn in PATTERNS:                       # col 6-8 : motifs sur toutes les machines
        if (line, col) in busy or not allfx: continue
        new.append(button(line, col, write_scene("CD_%s.scex" % title, allfx, fn(len(allfx))), title))
    allb = keep + new
    head = re.sub(r"(?m)^nb_buttons = \d+", "nb_buttons = %d" % len(allb), head)
    t = t[:start] + "[page%s]\n%s" % (pn, head) + "".join(
        "[page%s_button%d]\n%s" % (pn, k, b) for k, b in enumerate(allb, 1)) + t[end:]
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    print("add_clignote_decale : %d clignotements decales (page STROBE) sur %d machines" % (len(new), len(allfx)))


if __name__ == "__main__":
    main()
