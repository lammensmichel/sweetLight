#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fiabilite + rendu "pro" du show Generaliste, applique a un show EXISTANT (comme add_shehds.py).

  1. Machines manquantes dans les scenes "tout le rig" : chaque Krypton / PAR ADJ / Bad Boy recopie,
     pas par pas, l'Accu-Compact correspondant (machine k <- Compact k modulo 12) : intensite,
     couleur (PAR = RVBA, Krypton = couleur de roue la plus proche, Bad Boy = peignes CMY) et strobe.
       - DJ LIVE (effets L3, impacts L5) et FX (blackout, power, allumage) : + Krypton, PAR, Bad Boy
       - couleurs/looks DJ LIVE, FXT_TOUT_*, CP_TOUT_*, clignotements CD_* : + Bad Boy
     Les blackouts (DJ_HIT_BLACKOUT, FX_BLACKOUT, FXT_TOUT_NOIR) ferment aussi l'obturateur des
     Bad Boy et coupent la machine a etincelles : NOIR = vraiment tout eteint.
  2. Mouvements : les Bad Boy rejoignent tous les mouvements "TOUT" (MV_TOUT_*.gpj, meme echelle de
     courbe que leurs propres mouvements) et les mouvements de DJ LIVE (L2) utilisent ces MV_TOUT_*
     (Krypton + Bad Boy en plus). Nouveaux mouvements ONDE_* : meme forme, machines decalees dans le
     temps (curseur "Decalage" du generateur, Shift = delai entre machines) = vague / eventail.
  3. MIDI APC40 : supprime les doubles commandes sur un meme fader physique (cf FADER_FIX), recale
     l'onglet COULEUR+ sur le bouton que le pont attend (note 81), impacts L5 blinders / etincelles en
     mode flash (actifs tant que le pad est tenu). Chaque correction ne s'applique que si le reglage
     est encore l'ancien : un MIDI-learn fait ensuite dans Sweetlight est respecte.
  4. Page MANUEL (cases libres) : moments de soiree SHOW_* (look complet = couleurs + positions),
     ONDE_*, TEST_PATCH (chaque famille en blanc a tour de role), LAMPES_ON (Krypton puis Bad Boy,
     une lampe a la fois), LAMPES_OFF_5s (flash : tenir 5 s), NOIR_TOTAL.

A RELANCER apres tout script qui regenere ces scenes ou ces mouvements (add_fx, add_mouvements_tout,
add_dj_krypton_par, add_couleur_plus, add_clignote_decale...) puis add_shehds.py. Re-executable : retire
d'abord ses propres ajouts.
Sur le show reel : ferme Sweetlight proprement, sauvegarde, applique, commite le show, le relance.

Usage : python3 tools/add_pro_show.py [dossier_du_show]   (defaut : copie de test v2/)
"""
import os, re, sys, subprocess, time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
GEN = os.path.join(BASE, "Editor", "Generator", "projects")
SWEETLIGHT_APP = "/Applications/SweetLight/TheLightingController.app"

CMP, PAR, KR, BB = "JB systems Accu-Compact", "par adj ", "MAC250_KRYPTON", "prg"
LYRE, SHE, MB, SPK = "Lyre Ali express", "SHEHDS Beam 12x12 (16ch)", "minibeamstpotled", "machine étincelles"

# Scenes qui ne contiennent que Compact/lyres/minibeam/SHEHDS : on ajoute Krypton + PAR + Bad Boy
ALL3 = re.compile(r"^(DJ_FX_\w+|DJ_HIT_(BLANC|ROUGE|BLEU|BLINDERS|STROBE|BLACKOUT)|FX_BLACKOUT|FX_POWER|FX_ALLUMAGE_PROGRESSIF)\.scex$")
BLACKOUT = {"DJ_HIT_BLACKOUT.scex", "FX_BLACKOUT.scex", "FXT_TOUT_NOIR.scex"}
# Krypton : couleur de roue la plus proche (= add_dj_krypton_par.KR_COLORS)
KR_COLORS = [((255, 255, 255), 0), ((255, 0, 0), 77), ((255, 100, 0), 110), ((255, 255, 0), 22), ((0, 255, 0), 55),
             ((0, 0, 255), 99), ((128, 0, 255), 132), ((255, 0, 200), 44), ((255, 0, 255), 88), ((60, 160, 255), 33),
             ((0, 140, 30), 121)]
KR_OPEN = 35                                       # obturateur Krypton ouvert (fiche : open 35)

# MIDI : (titre du bouton-curseur, ancien canal, nouveau canal) sur CC7 de l'APC40 (fader physique =
# canal). Le master fader d'ecran au-dessus porte le nom de l'action (liste vide) : Rotation Lyre = 5,
# Hazer Fog = 6, Hazer Fan = 7. Avant : Fog sur le fader de Rotation couleur, Fan sur Strobe global.
FADER_FIX = [("ALI_ROTATION", 7, 5), ("HAZER_FOG_STEP", 3, 6), ("HAZER_FAN_STEP", 4, 7)]
MASTER_CC = 14                                     # gros fader Master de l'APC40 (CC14, canal 1)
TAB_FIX = ("COULEUR+", (7, 7), (1, 81))            # onglet : (canal, note) appris -> attendu par le pont
FLASH = {"DJ_HIT_BLINDERS", "DJ_HIT_ETINCELLES"}  # impacts : actifs tant que le pad est tenu

APC_DEVICE = 7
APC = {"blanc": (3, 1), "rouge": (5, 6), "orange": (8, 61), "jaune": (11, 18), "vert": (21, 23),
       "violet": (49, 50), "rose": (53, 54), "cyan": (37, 39)}
# Moments de soiree : (titre, scene couleur, scene position, intensite, LED)
SHOW = [("SHOW_ACCUEIL", "DJ_LOOK_WARM", "POS_HAUT", 0.6, "orange"),
        ("SHOW_MONTEE", "DJ_LOOK_COLD", "POS_EVENTAIL", 0.85, "cyan"),
        ("SHOW_DROP", "DJ_LOOK_FESTIVAL", "POS_CROISE", 1.0, "rouge"),
        ("SHOW_SLOW", "DJ_LOOK_UV", "POS_CENTRE", 0.5, "violet"),
        ("SHOW_FIN", "DJ_LOOK_WARM", "POS_PUBLIC", 0.8, "jaune"),
        ("SHOW_ANNONCE", "DJ_COL_BLANC", "POS_CENTRE", 1.0, "blanc")]
ONDE = [("CERCLE", 3, 5), ("HUIT", 3, 6), ("BALAYAGE", 3, 7), ("BALLYHOO", 3, 8), ("VAGUE", 4, 8)]
ONDE_SHIFT = "10.0"                                # delai entre machines (valeur de la demo Sweetlight)
TEST_ORDER = [CMP, PAR, LYRE, SHE, MB, KR, BB]
MANUEL = "MANUEL"
OURS = re.compile(r"^(SHOW_|ONDE_|TEST_PATCH$|LAMPES_ON$|LAMPES_OFF_5s$|NOIR_TOTAL$)")


def die(msg):
    sys.exit("add_pro_show : " + msg)


def rd(p):
    raw = open(p, "rb").read()
    return raw.decode("utf-8-sig"), raw.startswith(b"\xef\xbb\xbf")


def wr(p, text, bom):
    open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))


# ---------- Sweetlight : arret -> application -> redemarrage (cf add_shehds.py) ----------
def sweetlight_running():
    return subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0


def sweetlight_quit():
    if not sweetlight_running(): return False
    print("add_pro_show : fermeture de Sweetlight...")
    subprocess.run(["osascript", "-e", 'tell application "%s" to quit' % SWEETLIGHT_APP], capture_output=True)
    for _ in range(60):
        if not sweetlight_running(): return True
        time.sleep(1)
    die("Sweetlight ne se ferme pas (fenetre de dialogue ouverte ?) : rien n'a ete modifie")


# ---------- fixtures ----------
def ini_blocks(text):
    return re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", text)


def fixtures_by_model():
    out = {}
    for _, b in ini_blocks(rd(os.path.join(BASE, "fixtures.ini"))[0]):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if "model" in kv and "id" in kv:
            out.setdefault(kv["model"], []).append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return {m: sorted(v) for m, v in out.items()}


def channel_index(model):
    """{canal: index} d'apres fixtures/<model>.txt (index = rang de la ligne Channel, 1re occurrence d'un nom)."""
    idx, n = {}, 0
    for l in open(os.path.join(BASE, "fixtures", model + ".txt"), encoding="utf-8-sig"):
        if l.startswith("Channel = "):
            idx.setdefault(l[10:].rstrip("\r\n"), n); n += 1
    return idx


# ---------- scenes .scex (memes motifs que add_shehds.py) ----------
FIX_DECL = re.compile(r'(?m)^[ \t]*<Fixture id="(\d+)" name="([^"]*)" model="([^"]*)"/>\r?\n')
STEP = re.compile(r'(?s)(<Step[^>]*>)(.*?)([ \t]*</Step>)')
BLOCK = re.compile(r'(?s)([ \t]*)<Fixture id="(\d+)">\r?\n(.*?)[ \t]*</Fixture>\r?\n')
CHAN = re.compile(r'<Channel index="\d+" name="([^"]*)" value="(\d+)"([^/]*)/>')


def strip_ids(text, ids):
    text = FIX_DECL.sub(lambda m: "" if int(m.group(1)) in ids else m.group(0), text)
    return BLOCK.sub(lambda m: "" if int(m.group(2)) in ids else m.group(0), text)


def add_fixtures(text, targets, per_step):
    """targets = [(id, nom, modele, idx)] ; per_step(corps_du_pas) -> [canaux de la cible i] avec
    canaux = [(canal, valeur, extra)] (liste vide = pas de bloc dans ce pas)."""
    decls = list(FIX_DECL.finditer(text))
    indent = re.match(r"[ \t]*", decls[-1].group(0)).group(0)
    add = "".join('%s<Fixture id="%d" name="%s" model="%s"/>\n' % (indent, fid, nm, mo) for fid, nm, mo, _ in targets)
    text = text[:decls[-1].end()] + add + text[decls[-1].end():]

    def step(m):
        body = m.group(2)
        bi = BLOCK.search(body)
        ind = bi.group(1) if bi else "      "
        blocks = ""
        for (fid, _, _, idx), chans in zip(targets, per_step(body)):
            if chans:
                blocks += '%s<Fixture id="%d">\n%s%s</Fixture>\n' % (ind, fid, "".join(
                    '%s  <Channel index="%d" name="%s" value="%d"%s/>\n' % (ind, idx[n], n, v, e) for n, v, e in chans), ind)
        return m.group(1) + body + blocks + m.group(3)
    return STEP.sub(step, text)


def eff_rgb(v):
    """Couleur percue d'un Accu-Compact (RVB + blanc + ambre), ou None s'il n'a pas de canal couleur."""
    if not any(k in v for k in ("red", "green", "blue", "white", "amber")): return None
    w, a = v.get("white", 0), v.get("amber", 0)
    return tuple(min(255, int(x)) for x in (v.get("red", 0) + w + a, v.get("green", 0) + w + a * 0.75, v.get("blue", 0) + w))


def strobe_level(v):
    """Strobe de l'Accu-Compact (strobe_dimmer : 0-14 ouvert, 15-255 lent->rapide) -> 0..1, None = absent."""
    if "strobe_dimmer" not in v: return None
    s = v["strobe_dimmer"]
    return 0.0 if s < 15 else (s - 15) / 240.0


def mirror_chans(model, v, extra, blackout):
    """Canaux d'une machine `model` qui reproduit l'etat v (canaux de l'Accu-Compact)."""
    d, rgb, st = v.get("dimmer"), eff_rgb(v), strobe_level(v)
    out = []
    if model == PAR:
        if rgb: out += [("red", v.get("red", 0) + 0, extra), ("green", v.get("green", 0), extra),
                        ("blue", v.get("blue", 0), extra), ("amber", v.get("amber", 0), extra)]
        if d is not None: out.append(("dimmer", d, extra))
        if st is not None: out.append(("strobe_effect", 0 if st == 0 else 16 + round(st * 239), ""))
        if rgb and v.get("white", 0):           # blanc du Compact -> RVB du PAR
            w = v["white"]
            out = [(n, min(255, val + w) if n in ("red", "green", "blue") else val, e) for n, val, e in out]
    elif model == KR:
        if st:                                  # strobe 50 (rapide) .. 72 (lent)
            out.append(("shutter", 72 - round(st * 22), ""))
        elif st is not None or d is not None:
            out.append(("shutter", KR_OPEN, ""))
        if d is not None: out.append(("dimmer", d, extra))
        if rgb and max(rgb): out.append(("color", min(KR_COLORS, key=lambda e: sum((a - b) ** 2 for a, b in zip(rgb, e[0])))[1], ""))
    elif model == BB:
        if d is not None:
            out += [("dimmer", d, extra), ("udimmer", 255 if d == 255 else 0, extra)]
            if d: out += [("iris", 255, ""), ("uiris", 255, "")]
        if blackout and not d:
            out.append(("shutter", 10, ""))      # obturateur ferme
        elif st:
            out.append(("shutter", 110 + round(st * 145), ""))
        elif st is not None or d:
            out.append(("shutter", 0, ""))       # 0-9 ouvert
        if rgb and max(rgb):
            mx = max(rgb)
            c, m, y = (255 - round(x * 255 / mx) for x in rgb)
            out += [("cyan", c, extra), ("ucyan", 0, ""), ("Cyan Control", 0, ""), ("magenta", m, extra),
                    ("umagenta", 0, ""), ("Magenta Control", 0, ""), ("yellow", y, extra), ("uyellow", 0, ""),
                    ("Yellow Control", 0, ""), ("color", 0, ""), ("ucolor", 0, ""), ("Designer Control", 0, "")]
    return out


def process_scenes(fx, idx):
    cmp_ids = [fid for _, fid, _ in fx.get(CMP, [])]
    kr_ids = {fid for _, fid, _ in fx.get(KR, [])}
    par_ids = {fid for _, fid, _ in fx.get(PAR, [])}
    bb_ids = {fid for _, fid, _ in fx.get(BB, [])}
    spk = fx.get(SPK, [])
    spk_ids = {fid for _, fid, _ in spk}
    stats = {"all3": 0, "bb": 0}
    for f in sorted(os.listdir(SCENES)):
        if not f.endswith(".scex") or f.startswith("BB_"): continue
        p = os.path.join(SCENES, f)
        text, bom = rd(p)
        all3 = bool(ALL3.match(f))
        new = strip_ids(text, (kr_ids | par_ids | bb_ids | (spk_ids if f in BLACKOUT else set())) if all3
                        else bb_ids | (spk_ids if f in BLACKOUT else set()))
        decl = {int(a) for a, _, _ in FIX_DECL.findall(new)}
        if not set(cmp_ids) <= decl:
            continue                             # pas une scene "tout le rig"
        if all3:
            models = [KR, PAR, BB]
        elif kr_ids <= decl and par_ids <= decl:
            models = [BB]
        else:
            continue
        targets = [(fid, nm, mo, idx[mo]) for mo in models for _, fid, nm in fx.get(mo, [])]
        blackout = f in BLACKOUT

        def per_step(body):
            blocks = {int(m.group(2)): m.group(3) for m in BLOCK.finditer(body)}
            res, k = [], {}
            for fid, _, mo, _ in targets:
                i = k[mo] = k.get(mo, -1) + 1
                src = blocks.get(cmp_ids[i % len(cmp_ids)])
                if src is None: res.append([]); continue
                ch = CHAN.findall(src)
                v = {n: int(x) for n, x, _ in ch}
                extra = next((e.rstrip() for n, _, e in ch if n == "dimmer"), "")
                res.append(mirror_chans(mo, v, (" " + extra.strip()) if extra.strip() else "", blackout))
            return res
        new = add_fixtures(new, targets, per_step)
        if blackout and spk:                     # etincelles coupees (prechauffage non touche)
            t = [(fid, nm, SPK, idx[SPK]) for _, fid, nm in spk]
            new = add_fixtures(new, t, lambda body: [[("dimmer", 0, ""), ("Function", 0, "")]] * len(t))
        if new != text:
            wr(p, new, bom)
        stats["all3" if all3 else "bb"] += 1
    return stats


# ---------- scenes ecrites de toutes pieces ----------
def read_first_step(fname):
    """{id: {canal: valeur}} du 1er pas d'une scene + declarations [(id, nom, modele)]."""
    text = rd(os.path.join(SCENES, fname))[0]
    decl = [(int(a), b, c) for a, b, c in FIX_DECL.findall(text)]
    m = STEP.search(text)
    vals = {int(b.group(2)): {n: int(x) for n, x, _ in CHAN.findall(b.group(3))} for b in BLOCK.finditer(m.group(2))} if m else {}
    return decl, vals


def write_scene(fname, decl, steps, idx):
    """decl = [(id, nom, modele)] ; steps = [(duree_ms, {id: [(canal, valeur)]})]."""
    model = {fid: mo for fid, _, mo in decl}
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
    out += ['    <Fixture id="%d" name="%s" model="%s"/>' % d for d in decl]
    out += ['  </Fixtures>', '  <Steps>']
    for length, chans in steps:
        out.append('    <Step length="%d">' % length)
        for fid, _, _ in decl:
            if not chans.get(fid): continue
            out.append('      <Fixture id="%d">' % fid)
            out += ['        <Channel index="%d" name="%s" value="%d"/>' % (idx[model[fid]][n], n, v)
                    for n, v in sorted(chans[fid], key=lambda c: idx[model[fid]][c[0]])]
            out.append('      </Fixture>')
        out.append('    </Step>')
    out += ['  </Steps>', '</Scene>']
    open(os.path.join(SCENES, fname), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return fname


PANTILT = ("pan", "upan", "tilt", "utilt")


def show_scene(title, look, pos, level, idx):
    """Look complet : couleurs/intensites de `look` (x level) + positions pan/tilt de `pos`."""
    d1, v1 = read_first_step(look + ".scex")
    d2, v2 = read_first_step(pos + ".scex")
    decl = d1 + [d for d in d2 if d[0] not in {x[0] for x in d1}]
    chans = {}
    for fid, _, _ in decl:
        c = {n: (round(v * level) if n in ("dimmer", "udimmer") else v) for n, v in v1.get(fid, {}).items()}
        c.update({n: v for n, v in v2.get(fid, {}).items() if n in PANTILT})
        chans[fid] = list(c.items())
    return write_scene(title + ".scex", decl, [(500, chans)], idx)


def test_patch(fx, idx):
    """Chaque famille en blanc plein 2 s, a tour de role (verifier patch et adresses avant le show)."""
    _, white = read_first_step("DJ_COL_BLANC.scex")
    fams = [(mo, fx.get(mo, [])) for mo in TEST_ORDER if fx.get(mo)]
    decl = [(fid, nm, mo) for mo, lst in fams for _, fid, nm in lst]
    off = lambda mo: [("dimmer", 0)] + ([("udimmer", 0)] if mo == BB else [])
    steps = []
    for mo_on, _ in fams:
        steps.append((2000, {fid: (list(white.get(fid, {}).items()) or [("dimmer", 255)]) if mo == mo_on else off(mo)
                             for fid, _, mo in decl}))
    return write_scene("TEST_PATCH.scex", decl, steps, idx)


def lamps(fx, idx):
    """Lampes a decharge : Krypton une par une (5 s, shutter 232), puis Bad Boy une par une (3 s,
    control 30 tenu >= 3 s) - jamais toutes ensemble (pic de courant). Le dernier pas tient 30 min."""
    kr, bb = fx.get(KR, []), fx.get(BB, [])
    decl = [(fid, nm, KR) for _, fid, nm in kr] + [(fid, nm, BB) for _, fid, nm in bb]
    rest = lambda: {**{fid: [("shutter", KR_OPEN)] for _, fid, _ in kr}, **{fid: [("control", 0)] for _, fid, _ in bb}}
    steps = []
    for _, fid, _ in kr:
        s = rest(); s[fid] = [("shutter", 232)]; steps.append((5000, s))
    for _, fid, _ in bb:
        s = rest(); s[fid] = [("control", 30)]; steps.append((3000, s))
    steps.append((1800000, rest()))
    on = write_scene("LAMPES_ON.scex", decl, steps, idx)
    off = write_scene("LAMPES_OFF.scex", decl, [(500, {**{fid: [("shutter", 252)] for _, fid, _ in kr},
                                                       **{fid: [("control", 20)] for _, fid, _ in bb}})], idx)
    return on, off


# ---------- generateurs .gpj ----------
def gpj_sections(text):
    secs = re.findall(r"(?ms)^\[([^\]\r\n]+)\]\r?\n(.*?)(?=^\[|\Z)", text)
    pre = text[:re.search(r"(?m)^\[", text).start()] if secs else text
    return pre, secs


def gpj_id(body):
    return int(re.search(r"(?m)^ID = (\d+)", body).group(1))


def bb_gpj_blocks(bb_ids):
    """Blocs [Fixture_N] des Bad Boy pris dans un mouvement de la page BAD BOY (garde leurs reglages
    d'orientation faits dans Sweetlight)."""
    for f in sorted(os.listdir(GEN)):
        if f.startswith("BB_") and f.endswith(".gpj"):
            _, secs = gpj_sections(rd(os.path.join(GEN, f))[0])
            blocks = [b for s, b in secs if re.fullmatch(r"Fixture_\d+", s) and gpj_id(b) in bb_ids]
            if len(blocks) == len(bb_ids):
                chans = re.search(r"(?m)^Channels = (.*)$", blocks[0]).group(1).split(",")
                return blocks, chans
    return None, None


def rewrite_gpj(text, bb_ids, blocks, chans, shift=None):
    nl = "\r\n" if "\r\n" in text else "\n"
    pre, secs = gpj_sections(text)
    fixs = [(s, b) for s, b in secs if re.fullmatch(r"Fixture_\d+", s) and gpj_id(b) not in bb_ids]
    others = [(s, b) for s, b in secs if not re.fullmatch(r"Fixture_\d+", s)]
    fixs += [("Fixture_x", b.replace("\r\n", "\n").replace("\n", nl)) for b in blocks]
    names = {s for s, _ in others}
    for ch in chans:                               # sections des canaux Bad Boy absents (non pilotes)
        if ch not in PANTILT and ch not in names:
            others.append((ch, nl.join(["Selected = 0", "CurveName = Default Curve", "Transition = 0", "Duration = 50",
                                        "Shift = 0.0", "Point_0 = 0,65535", "Point_1 = 65535,65535"]) + nl))
    if shift is not None:
        others = [(s, re.sub(r"(?m)^Shift = .*$", "Shift = %s" % shift, b) if s == "Pan/Tilt/uPan/uTilt" else b)
                  for s, b in others]
    params = [(s, b) for s, b in others if s == "Params"]
    rest = [(s, b) for s, b in others if s != "Params"]
    out = pre + "".join("[%s]%s%s" % (s, nl, b) for s, b in params)
    out += "".join("[Fixture_%d]%s%s" % (k, nl, b) for k, (_, b) in enumerate(fixs))
    return out + "".join("[%s]%s%s" % (s, nl, b) for s, b in rest)


def process_gpj(fx):
    kr_ids = {fid for _, fid, _ in fx.get(KR, [])}
    bb_ids = {fid for _, fid, _ in fx.get(BB, [])}
    blocks, chans = bb_gpj_blocks(bb_ids)
    if not blocks:
        print("add_pro_show : aucun mouvement BB_*.gpj complet -> Bad Boy pas ajoutes aux mouvements")
    n, onde = 0, 0
    for f in sorted(os.listdir(GEN)):
        if not (f.startswith("MV_TOUT_") and f.endswith(".gpj")): continue
        p = os.path.join(GEN, f)
        text = open(p, "rb").read().decode("utf-8", errors="replace")
        _, secs = gpj_sections(text)
        if not any(re.fullmatch(r"Fixture_\d+", s) and gpj_id(b) in kr_ids for s, b in secs): continue
        new = rewrite_gpj(text, bb_ids, blocks or [], chans or [])
        if new != text: open(p, "wb").write(new.encode("utf-8"))
        n += 1
    for shape, _, _ in ONDE:
        src = os.path.join(GEN, "MV_TOUT_%s.gpj" % shape)
        if not os.path.isfile(src): die("mouvement introuvable : " + src)
        text = open(src, "rb").read().decode("utf-8", errors="replace")
        open(os.path.join(GEN, "ONDE_%s.gpj" % shape), "wb").write(
            rewrite_gpj(text, bb_ids, blocks or [], chans or [], shift=ONDE_SHIFT).encode("utf-8"))
        onde += 1
    return n, onde


# ---------- live.ini ----------
def page_span(t, name):
    m = re.search(r"(?m)^\[page(\d+)\]\nname = %s\n" % re.escape(name), t)
    if not m: die("page %s introuvable" % name)
    pn = int(m.group(1))
    nxt = re.compile(r"(?m)^\[(?!page%d_button)" % pn).search(t, m.end())
    return pn, m.start(), (nxt.start() if nxt else len(t))


BTN = re.compile(r"(?ms)^\[page(\d+)_button(\d+)\]\n(.*?)(?=^\[|\Z)")


def set_key(body, key, val):
    if re.search(r"(?m)^%s = " % key, body):
        return re.sub(r"(?m)^%s = .*$" % key, "%s = %s" % (key, val), body)
    return body + "%s = %s\n" % (key, val)


def button(line, col, fname, title, device, led, speed=False, flash=False):
    note = (5 - line) * 8 + (col - 1)
    on, off = APC[led]
    L = ["line = %d" % line, "column = %d" % col, "name = %s" % fname, "title = %s" % title,
         "masterspeedfader = %d" % (1 if speed else 0),
         "trigger_midi_device = %d" % device, "trigger_midi_channel = 1", "trigger_midi_type = 0",
         "trigger_midi_note = %d" % note, "trigger_midi_control = 0", "trigger_midiout_device = %d" % device,
         "trigger_midiout_channel = 1", "trigger_midiout_type = 0", "trigger_midiout_note = %d" % note,
         "trigger_midiout_data = %d" % on, "trigger_midiout_data_off = %d" % off]
    if speed: L += ["speed_slider = yes", "preset_step = 5"]
    if flash: L.append("flash = yes")
    return "\n".join(L) + "\n"


def check_gaps(bodies):
    """Sweetlight affiche une page en 2 blocs de 4 colonnes ; une ligne vide dans un bloc cache les
    lignes du dessous (cf add_badboy.check_gaps)."""
    cells = [(int(re.search(r"(?m)^line = (\d+)", b).group(1)), int(re.search(r"(?m)^column = (\d+)", b).group(1)))
             for b in bodies]
    if len(set(cells)) != len(cells): die("page %s : deux boutons sur la meme case" % MANUEL)
    for blk in (range(1, 5), range(5, 9)):
        ls = {l for l, c in cells if c in blk}
        holes = [l for l in range(1, max(ls)) if l not in ls] if ls else []
        if holes: die("page %s : ligne(s) %s vide(s) dans les colonnes %d-%d" % (MANUEL, holes, blk[0], blk[-1]))


def process_live(new_buttons):
    t, bom = rd(LIVE)
    log = []
    # DJ LIVE L2 : mouvements "TOUT" (Krypton + Bad Boy en plus)
    pn, a, b = page_span(t, "DJ LIVE")

    def dj(m):
        body = m.group(3)
        nm = re.search(r"(?m)^name = (.*\.gpj)$", body)
        if int(m.group(1)) == pn and nm and not nm.group(1).startswith("MV_TOUT_") and \
                os.path.isfile(os.path.join(GEN, "MV_TOUT_" + nm.group(1))):
            body = set_key(body, "name", "MV_TOUT_" + nm.group(1)); log.append("DJ LIVE " + nm.group(1))
        title = re.search(r"(?m)^title = (.*)$", body)
        if title and title.group(1) in FLASH and not re.search(r"(?m)^flash = yes$", body):
            body = set_key(body, "flash", "yes"); log.append("flash " + title.group(1))
        return "[page%s_button%s]\n%s" % (m.group(1), m.group(2), body)
    t = BTN.sub(dj, t)
    # boutons-curseurs sur le bon fader physique
    for title, old, new in FADER_FIX:
        def fix(m, title=title, old=old, new=new):
            body = m.group(3)
            if re.search(r"(?m)^title = %s$" % re.escape(title), body) and \
                    re.search(r"(?m)^trigger_midi_device = %d$" % APC_DEVICE, body) and \
                    re.search(r"(?m)^trigger_midi_type = 1$", body) and re.search(r"(?m)^trigger_midi_note = 7$", body) and \
                    re.search(r"(?m)^trigger_midi_channel = %d$" % old, body):
                body = set_key(set_key(body, "trigger_midi_channel", new), "trigger_midiout_channel", new)
                log.append("%s : fader %d -> %d" % (title, old, new))
            return "[page%s_button%s]\n%s" % (m.group(1), m.group(2), body)
        t = BTN.sub(fix, t)
    # master fader 0 en double avec le 1 (meme CC7 canal 1) -> gros fader Master de l'APC40
    g = lambda k: (re.search(r"(?m)^%s = (.*)$" % k, t) or [None, None])[1]
    if (g("fader0_midi_channel"), g("fader0_midi_note"), g("fader0_midi_type")) == \
            (g("fader1_midi_channel"), g("fader1_midi_note"), g("fader1_midi_type")) == ("1", "7", "1"):
        t = re.sub(r"(?m)^fader0_midi_note = 7$", "fader0_midi_note = %d" % MASTER_CC, t)
        log.append("fader 0 (%s) -> Master CC%d" % ((g("caption_fader0") or "").strip(), MASTER_CC))
    # onglet COULEUR+ : bouton attendu par le pont APC40
    page_of = {int(p): n for p, n in re.findall(r"(?m)^\[page(\d+)\]\nname = (.*)$", t)}
    for k, p in re.findall(r"(?m)^\[board(\d+)\]\n(?:screen = \d+\n)?page = (\d+)$", t):
        if page_of.get(int(p)) != TAB_FIX[0]: continue
        (oc, on), (nc, nn) = TAB_FIX[1], TAB_FIX[2]
        if g("buttonstab%s_midi_channel" % k) == str(oc) and g("buttonstab%s_midi_note" % k) == str(on):
            for key, val in [("midi_channel", nc), ("midi_note", nn), ("midiout_device", APC_DEVICE), ("midiout_channel", nc),
                             ("midiout_type", 0), ("midiout_note", nn), ("midiout_data", 1), ("midiout_data_off", 0)]:
                full = "buttonstab%s_%s" % (k, key)
                if re.search(r"(?m)^%s = " % full, t):
                    t = re.sub(r"(?m)^%s = .*$" % full, "%s = %s" % (full, val), t)
                else:
                    last = list(re.finditer(r"(?m)^buttonstab%s_\w+ = .*\n" % k, t))[-1]
                    t = t[:last.end()] + "%s = %s\n" % (full, val) + t[last.end():]
            log.append("onglet %s : note %d canal %d" % (TAB_FIX[0], nn, nc))
    # page MANUEL : nos boutons dans les cases libres
    pn, a, b = page_span(t, MANUEL)
    bodies = [bb for p, _, bb in BTN.findall(t[a:b]) if int(p) == pn]
    keep = [bb for bb in bodies if not OURS.match(re.search(r"(?m)^title = (.*)$", bb).group(1))]
    used = {(re.search(r"(?m)^line = (\d+)", bb).group(1), re.search(r"(?m)^column = (\d+)", bb).group(1)) for bb in keep}
    dev = next(int(x) for bb in keep for x in re.findall(r"(?m)^trigger_midi_device = (\d+)$", bb) if int(x) != APC_DEVICE)
    for line, col, fname, title, led, speed, flash in new_buttons:
        if (str(line), str(col)) in used: die("page %s : case L%d C%d deja prise" % (MANUEL, line, col))
        keep.append(button(line, col, fname, title, dev, led, speed, flash))
    check_gaps(keep)
    block = "[page%d]\nname = %s\nnb_buttons = %d\n" % (pn, MANUEL, len(keep))
    block += "".join("[page%d_button%d]\n%s" % (pn, k, bb) for k, bb in enumerate(keep, 1))
    t = t[:a] + block + t[b:]
    wr(LIVE, t, bom)
    return log


def commit_show():
    if os.path.isdir(os.path.join(BASE, ".git")):
        subprocess.run(["git", "add", "-A"], cwd=BASE)
        subprocess.run(["git", "commit", "-qm", "Show pro : machines completes, MIDI, page MANUEL (tools/add_pro_show.py)"], cwd=BASE)


def main():
    for p in (LIVE, SCENES, GEN, os.path.join(BASE, "fixtures.ini")):
        if not os.path.exists(p): die("introuvable : " + p)
    real = os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep)
    reopen = False
    if real:
        reopen = sweetlight_quit()
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_pro_show.py"]) != 0:
            die("sauvegarde impossible : rien n'a ete modifie")
    fx = fixtures_by_model()
    for mo in (CMP, KR, PAR, BB):
        if not fx.get(mo): die("aucune machine '%s' dans fixtures.ini" % mo)
    idx = {mo: channel_index(mo) for mo in fx}
    stats = process_scenes(fx, idx)
    ngpj, nonde = process_gpj(fx)
    B = []                                       # (ligne, colonne, fichier, titre, LED, vitesse, flash)
    for c, (title, look, pos, level, led) in enumerate(SHOW[:5], start=2):
        B.append((4, c, show_scene(title, look, pos, level, idx), title, led, False, False))
    B.append((4, 7, show_scene(*SHOW[5][:4], idx=idx), SHOW[5][0], SHOW[5][4], False, False))
    for shape, line, col in ONDE:
        B.append((line, col, "ONDE_%s.gpj" % shape, "ONDE_" + shape, "vert", True, False))
    on, off = lamps(fx, idx)
    B += [(5, 4, test_patch(fx, idx), "TEST_PATCH", "blanc", False, False),
          (5, 5, on, "LAMPES_ON", "jaune", False, False),
          (5, 6, off, "LAMPES_OFF_5s", "rouge", False, True),
          (5, 7, "DJ_HIT_BLACKOUT.scex", "NOIR_TOTAL", "rouge", False, False)]
    log = process_live(B)
    print("add_pro_show : %d scenes + Krypton/PAR/Bad Boy, %d scenes + Bad Boy, %d mouvements + Bad Boy, "
          "%d ONDE, %d boutons en page %s" % (stats["all3"], stats["bb"], ngpj, nonde, len(B), MANUEL))
    for l in log: print("  - " + l)
    if real:
        commit_show()
        if reopen: subprocess.run(["open", "-a", SWEETLIGHT_APP])


if __name__ == "__main__":
    main()
