#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ajoute les 6 lyres SHEHDS LED Beam 12x12W RGBW (mode 16 canaux) a un show EXISTANT, en "miroir"
des lyres Ali Express : elles font les MEMES mouvements, effets et strobes que les lyres, et leurs
couleurs sont sur les MEMES BOUTONS que les Krypton.

Pourquoi un miroir : une dizaine de scripts (add_mouvements_tout, add_fx, add_positions, ...)
fabriquent les scenes famille par famille. Au lieu de les modifier tous, ce script repasse sur le
show apres eux et :
  1. ecrit la fiche fixtures/<MODEL>.txt (manuel SHEHDS, mode 16 canaux) et patche les 6 lyres
     (fixtures.ini + vue 2D) ;
  2. dans chaque scene .scex et chaque generateur .gpj qui contient des lyres Ali Express, ajoute les
     SHEHDS avec les valeurs de la lyre correspondante (SHEHDS k <- lyre k modulo 4) : pan/tilt,
     dimmer, RVBB, strobe, couleurs auto. Dans les .gpj, elles reprennent aussi les decalages
     (visee public, croise) de la lyre.
     SAUF les boutons couleur propres aux lyres (LYRE_COULEUR_*, CP_LYRE_*, ..._NOIR, arc-en-ciel) :
  3. les couleurs SHEHDS sont sur les boutons Krypton (KR_COULEUR_*, CP_KR_*, KR_NOIR, defilement
     CDEF_*), avec la meme teinte RVBB que les lyres (tables de add_couleur_plus.py) ; elles suivent
     aussi les strobes Krypton (KR_STROBE_*) et les chenillards Krypton (chase, paires) ;
  4. master faders : les SHEHDS suivent les lyres (dimmer, strobe) ; les Bad Boy (prg) suivent le
     dimmer des Krypton (sinon le gros master "Allumage general" ne les baisserait pas).

Re-executable : il retire d'abord toutes les SHEHDS du show puis les remet. A RELANCER apres tout
autre script qui regenere des scenes de lyres ou de Krypton (sinon les SHEHDS en disparaissent).
Sur le show reel : ferme Sweetlight proprement, sauvegarde, applique, commite le show, le relance.

Usage : python3 tools/add_shehds.py [dossier_du_show]   (defaut : copie de test v2/)
"""
import os, re, sys, subprocess, time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
LIVE = os.path.join(BASE, "Live", "live.ini")
SCENES = os.path.join(BASE, "scenes")
GEN = os.path.join(BASE, "Editor", "Generator", "projects")
SWEETLIGHT_APP = "/Applications/SweetLight/TheLightingController.app"

MODEL = "SHEHDS Beam 12x12 (16ch)"
ADDR = [379 + 16 * k for k in range(6)]          # univers 1 (DMX) : 379-474, les 6 a la suite
# Machines deplacees pour laisser les SHEHDS a la suite (adresse a changer aussi SUR la machine)
MOVE = {"7R230WBeam_(20ch)": 475}                  # etait en 468
NAMES = [MODEL] + ["%s #%d" % (MODEL, k) for k in range(2, len(ADDR) + 1)]
LYRE, KR, BB = "Lyre Ali express", "MAC250_KRYPTON", "prg"

# Mode 16 canaux (manuel SHEHDS "LED Beam 12x12W RGBW Moving Head") ; noms = ceux des lyres Ali Express
# quand la fonction est la meme (le miroir copie par nom).
CH = ["pan", "tilt", "dimmer", "red", "green", "blue", "white", "strobe_speed", "pantilt_speed",
      "color_macro", "color_speed", "program", "program_speed", "upan", "utilt", "reset"]
IDX = {n: i for i, n in enumerate(CH)}
LABELS = {
    "strobe_speed": " no_function,0,0 strobe,1,255 ",
    "color_macro": " no_function,0,7 color_combination,8,230 color_jump_gradient_auto,231,255 ",
    "reset": " no_function,0,149 reset,150,200 no_function,201,255 ",
}
PROFILE_HEAD = ("ViewType = VIEW_TYPE_HEAD\nViewPower = VIEW_POWER_LED60W\nViewAnglePan = 540\n"
                "ViewAngleTilt = 180\nViewAngleBeam = 8\nViewReversePan = FALSE\nViewReverseTilt = FALSE\n"
                "ViewReverseDimmer = FALSE\nViewReverseIris = FALSE\nViewColor = 16777215\n2DViewImage = \n")


def color_jump(v):
    """Lyre Ali 'color jump' (128-255 = saut/degrades) -> SHEHDS CH10 (231-255 = saut/degrades auto)."""
    return 0 if v < 128 else 231 + (v - 128) * 24 // 127


# canal de la lyre Ali Express -> (canal SHEHDS, conversion)
MAP = {"pan": ("pan", None), "upan": ("upan", None), "tilt": ("tilt", None), "utilt": ("utilt", None),
       "dimmer": ("dimmer", None), "red": ("red", None), "green": ("green", None), "blue": ("blue", None),
       "white": ("white", None), "strobe_speed": ("strobe_speed", None),
       "color jump": ("color_macro", color_jump), "sped adjust": ("color_speed", None)}
# Scenes couleur propres aux lyres : pas de miroir (les couleurs SHEHDS sont sur les boutons Krypton)
LYRE_ONLY_SKIP = re.compile(r"COULEUR|^CP_LYRE_|NOIR|ARC_EN_CIEL|ROTATION")

# Couleurs sur les boutons Krypton : RVBB des lyres (add_couleur_plus.BASE8 / EXTRA)
LYRE_RGBW = {"BLANC": (255, 255, 255, 255), "ROUGE": (255, 0, 0, 0), "ORANGE": (255, 45, 0, 0),
             "JAUNE": (255, 255, 0, 0), "VERT": (0, 255, 0, 0), "BLEU": (0, 0, 255, 0),
             "VIOLET": (130, 0, 255, 0), "ROSE": (255, 0, 120, 0), "CTC": (255, 140, 30, 180),
             "BLEU_CLAIR": (0, 140, 255, 60), "BLEU_MOYEN": (0, 50, 255, 0), "MAGENTA": (255, 0, 255, 0),
             "VERT_FONCE": (0, 110, 10, 0)}


def kr_color_chans(fname):
    """Canaux SHEHDS pour une scene couleur Krypton, ou None si ce n'en est pas une."""
    stem = fname[:-5]
    m = re.fullmatch(r"KR_COULEUR_(\w+)|CP_KR_(\w+)", stem)
    if m:
        nm = m.group(1) or m.group(2)
        if nm == "AUTO":                          # roue Krypton qui tourne -> couleurs auto SHEHDS
            return [("dimmer", 255), ("color_macro", 240), ("color_speed", 128), ("strobe_speed", 0)]
        if nm in LYRE_RGBW:
            r, g, b, w = LYRE_RGBW[nm]
            return [("dimmer", 255), ("red", r), ("green", g), ("blue", b), ("white", w),
                    ("color_macro", 0), ("strobe_speed", 0)]
    if stem == "KR_NOIR":
        return [("dimmer", 0)]
    m = re.fullmatch(r"KR_STROBE_(LENT|MOYEN|RAPIDE)", stem)  # memes vitesses que LYRE_STROBE_*
    if m:
        return [("dimmer", 255), ("strobe_speed", {"LENT": 40, "MOYEN": 120, "RAPIDE": 220}[m.group(1)])]
    m = re.fullmatch(r"CDEF_(STOP|LENT|MOYEN|RAPIDE)", stem)  # defilement couleur (roue Krypton)
    if m:
        if m.group(1) == "STOP":                  # Krypton : roue arretee sur le blanc
            return [("dimmer", 255), ("red", 255), ("green", 255), ("blue", 255), ("white", 255),
                    ("color_macro", 0), ("strobe_speed", 0)]
        return [("dimmer", 255), ("color_macro", 240), ("strobe_speed", 0),
                ("color_speed", {"LENT": 60, "MOYEN": 140, "RAPIDE": 230}[m.group(1)])]
    if stem in KR_MIRROR:
        return "MIROIR"
    return None


# Chenillards Krypton : la SHEHDS k suit le Krypton k (meme nombre de machines)
KR_MIRROR = {"FXT_CHASE_KRYPTON", "FXT_PAIRES_KRYPTON"}


def mirror_kr(text, kr_ids, sh):
    order = [fid for fid in kr_ids if '<Fixture id="%d"' % fid in text]

    def per_step(body):
        blocks = {int(m.group(2)): m.group(3) for m in BLOCK.finditer(body)}
        res = []
        for i in range(len(sh)):
            vals = {n: int(v) for n, v, _ in CHAN.findall(blocks.get(order[i % len(order)], ""))}
            if "dimmer" in vals: res.append([("dimmer", vals["dimmer"], "")])
            elif vals.get("shutter") == 0: res.append([("dimmer", 0, "")])     # obturateur ferme
            else: res.append([])
        return res
    return add_to_scene(text, sh, per_step)


def die(msg):
    sys.exit("add_shehds : " + msg)


# ---------- Sweetlight : arret -> application -> redemarrage (cf add_badboy.py) ----------
def sweetlight_running():
    return subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0


def sweetlight_quit():
    if not sweetlight_running(): return False
    print("add_shehds : fermeture de Sweetlight...")
    subprocess.run(["osascript", "-e", 'tell application "%s" to quit' % SWEETLIGHT_APP], capture_output=True)
    for _ in range(60):
        if not sweetlight_running(): return True
        time.sleep(1)
    die("Sweetlight ne se ferme pas (fenetre de dialogue ouverte ?) : rien n'a ete modifie")


# ---------- fixtures ----------
def ini_blocks(text):
    return re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", text)


def nb_channels(model):
    f = os.path.join(BASE, "fixtures", model + ".txt")
    return sum(1 for l in open(f, encoding="utf-8-sig") if l.startswith("Channel")) if os.path.isfile(f) else 1


def write_profile():
    body = "\n\n".join("Channel = %s" % n + ("\n" + LABELS[n] if n in LABELS else "") for n in CH)
    os.makedirs(os.path.join(BASE, "fixtures"), exist_ok=True)
    open(os.path.join(BASE, "fixtures", MODEL + ".txt"), "w", encoding="utf-8-sig").write(PROFILE_HEAD + "\n" + body + "\n\n")


def patch_fixtures():
    """= add_badboy.patch_fixtures pour MODEL / ADDR (garde l'id d'une machine deja presente)."""
    p = os.path.join(BASE, "fixtures.ini")
    raw = open(p, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    old = {}
    for _, b in ini_blocks(txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if kv.get("model") == MODEL: old[kv["name"]] = b
    keep = [(sec, b) for sec, b in ini_blocks(txt) if "model = %s\n" % MODEL not in b]
    for k, (sec, b) in enumerate(keep):
        nm = re.search(r"(?m)^name = (.*)$", b)
        if nm and nm.group(1) in MOVE:
            keep[k] = (sec, re.sub(r"(?m)^address = \d+", "address = %d" % MOVE[nm.group(1)], b))
    for addr in ADDR:
        for sec, b in keep:
            a, m = re.search(r"(?m)^address = (\d+)", b), re.search(r"(?m)^model = (.*)$", b)
            if a and m and int(a.group(1)) < addr + len(CH) and addr < int(a.group(1)) + nb_channels(m.group(1)):
                die("adresse %d deja occupee par %s" % (addr, re.search(r"(?m)^name = (.*)$", b).group(1)))
    next_id = max(int(x) for x in re.findall(r"(?m)^id = (\d+)", txt)) + 1
    out, n = [], 0
    for sec, b in keep:
        if re.fullmatch(r"Fixture\d+", sec):
            n += 1; out.append("[Fixture%d]\n%s" % (n, b))
        else:
            out.append("[%s]\n%s" % (sec, b))
    for addr, name in zip(ADDR, NAMES):
        n += 1
        if name in old:
            b = re.sub(r"(?m)^address = \d+", "address = %d" % addr, old[name])
        else:
            b = ("address = %d\nname = %s\nmodel = %s\nquantity = 1\ngroup = \nid = %d\noffset_pan = 0\n"
                 "offset_tilt = 0\nzoom_pan = 0\nzoom_tilt = 0\n" % (addr, name, MODEL, next_id)); next_id += 1
        out.append("[Fixture%d]\n%s" % (n, b))
    first = re.search(r"(?m)^\[", txt)
    open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + ((txt[:first.start()] if first else "") + "".join(out)).encode("utf-8"))
    v2 = os.path.join(BASE, "Editor", "2DView", "fixtures.ini")
    if os.path.isfile(v2):
        r2 = open(v2, "rb").read(); bom2 = r2.startswith(b"\xef\xbb\xbf")
        t = r2.decode("utf-8-sig")
        have = set(re.findall(r"(?m)^\[([^\]\n]+)\]$", t))  # positions deja placees (a la main) : gardees
        t = t.rstrip("\n") + "\n" + "".join("[%s]\nPosition = %d,%d\n" % (nm, 60 + 100 * k, 870)
                                             for k, nm in enumerate(NAMES) if nm not in have)
        open(v2, "wb").write((b"\xef\xbb\xbf" if bom2 else b"") + t.encode("utf-8"))


def fixtures_by_model():
    txt = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = {}
    for _, b in ini_blocks(txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if "model" in kv and "id" in kv:
            out.setdefault(kv["model"], []).append((int(kv["address"]), int(kv["id"]), kv["name"]))
    return {m: sorted(v) for m, v in out.items()}


# ---------- scenes .scex ----------
FIX_DECL = re.compile(r'(?m)^[ \t]*<Fixture id="(\d+)" name="([^"]*)" model="([^"]*)"/>\r?\n')
STEP = re.compile(r'(?s)(<Step[^>]*>)(.*?)([ \t]*</Step>)')
BLOCK = re.compile(r'(?s)([ \t]*)<Fixture id="(\d+)">\r?\n(.*?)[ \t]*</Fixture>\r?\n')
CHAN = re.compile(r'<Channel index="\d+" name="([^"]*)" value="(\d+)"([^/]*)/>')


def strip_model(text, ids):
    """Retire d'une scene toutes les fixtures dont l'id est dans ids."""
    text = FIX_DECL.sub(lambda m: "" if int(m.group(1)) in ids else m.group(0), text)
    return BLOCK.sub(lambda m: "" if int(m.group(2)) in ids else m.group(0), text)


def chan_lines(indent, chans):
    return "".join('%s  <Channel index="%d" name="%s" value="%d"%s/>\n' % (indent, IDX[n], n, v, extra)
                   for n, v, extra in chans)


def add_to_scene(text, sh, per_step):
    """Declare les SHEHDS sh = [(addr, id, nom)] et ajoute dans chaque pas les blocs per_step(i, corps_du_pas)
    -> [(canaux de la SHEHDS 0), ...] (liste vide = pas de bloc)."""
    decls = list(FIX_DECL.finditer(text))
    indent = re.match(r"[ \t]*", decls[-1].group(0)).group(0)
    nl = "\r\n" if "\r\n" in text else "\n"
    add = "".join('%s<Fixture id="%d" name="%s" model="%s"/>%s' % (indent, fid, nm, MODEL, nl) for _, fid, nm in sh)
    text = text[:decls[-1].end()] + add + text[decls[-1].end():]

    def step(m):
        body = m.group(2)
        bi = BLOCK.search(body)
        ind = bi.group(1) if bi else "      "
        blocks = ""
        for (_, fid, _), chans in zip(sh, per_step(body)):
            if chans:
                blocks += '%s<Fixture id="%d">\n%s%s</Fixture>\n' % (ind, fid, chan_lines(ind, chans), ind)
        if nl == "\r\n": blocks = blocks.replace("\n", "\r\n")
        return m.group(1) + body + blocks + m.group(3)
    return STEP.sub(step, text)


def mirror_scene(text, lyres, sh):
    present = [fid for fid, _, model in ((int(a), b, c) for a, b, c in FIX_DECL.findall(text)) if fid in lyres]
    order = [fid for fid in lyres if fid in present]          # lyres dans l'ordre des adresses

    def per_step(body):
        blocks = {int(m.group(2)): m.group(3) for m in BLOCK.finditer(body)}
        res = []
        for i in range(len(sh)):
            src = blocks.get(order[i % len(order)], "")
            chans = []
            for name, val, extra in CHAN.findall(src):
                if name in MAP:
                    dst, conv = MAP[name]
                    chans.append((dst, conv(int(val)) if conv else int(val), extra.rstrip()))
            chans.sort(key=lambda c: IDX[c[0]])
            res.append([(n, v, (" " + e.strip()) if e.strip() else "") for n, v, e in chans])
        return res
    return add_to_scene(text, sh, per_step)


def process_scenes(fx, sh, strip_ids):
    lyres = [fid for _, fid, _ in fx.get(LYRE, [])]
    sh_ids = {fid for _, fid, _ in sh}
    stats = {"miroir": 0, "couleur_kr": 0}
    for f in sorted(os.listdir(SCENES)):
        if not f.endswith(".scex"): continue
        p = os.path.join(SCENES, f)
        raw = open(p, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig")
        new = strip_model(text, strip_ids)
        decl = [(int(a), c) for a, _, c in FIX_DECL.findall(new)]
        models = {c for _, c in decl}
        has_lyre = any(fid in lyres for fid, _ in decl)
        kr = kr_color_chans(f)
        if has_lyre and not (models == {LYRE} and LYRE_ONLY_SKIP.search(f)):
            cand = mirror_scene(new, lyres, sh)
            if cand.count("model=\"%s\"" % MODEL) and re.search(r'<Fixture id="(%s)">' % "|".join(map(str, sh_ids)), cand):
                new = cand; stats["miroir"] += 1
        elif kr == "MIROIR" and KR in models:
            new = mirror_kr(new, [fid for _, fid, _ in fx.get(KR, [])], sh); stats["couleur_kr"] += 1
        elif kr is not None and KR in models:
            chans = [(n, v, "") for n, v in sorted(kr, key=lambda c: IDX[c[0]])]
            new = add_to_scene(new, sh, lambda body: [chans] * len(sh)); stats["couleur_kr"] += 1
        if new != text:
            open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
    return stats


# ---------- generateurs .gpj ----------
def process_gpj(fx, sh):
    lyres = {fid for _, fid, _ in fx.get(LYRE, [])}
    lyre_order = [fid for _, fid, _ in fx.get(LYRE, [])]
    sh_ids = {fid for _, fid, _ in sh}
    n = 0
    for f in sorted(os.listdir(GEN)) if os.path.isdir(GEN) else []:
        if not f.endswith(".gpj"): continue
        p = os.path.join(GEN, f)
        raw = open(p, "rb").read()
        text = raw.decode("utf-8", errors="replace")
        nl = "\r\n" if "\r\n" in text else "\n"
        secs = re.findall(r"(?ms)^\[([^\]\r\n]+)\]\r?\n(.*?)(?=^\[|\Z)", text)
        pre = text[:re.search(r"(?m)^\[", text).start()] if secs else text
        fixs = [(s, b) for s, b in secs if re.fullmatch(r"Fixture_\d+", s)]
        others = [(s, b) for s, b in secs if not re.fullmatch(r"Fixture_\d+", s)]
        fixs = [(s, b) for s, b in fixs if int(re.search(r"(?m)^ID = (\d+)", b).group(1)) not in sh_ids]
        by_id = {int(re.search(r"(?m)^ID = (\d+)", b).group(1)): b for _, b in fixs}
        present = [fid for fid in lyre_order if fid in by_id]
        if present:
            for i, (addr, fid, name) in enumerate(sh):
                src = by_id[present[i % len(present)]]
                b = re.sub(r"(?m)^ID = .*$", "ID = %d" % fid, src)
                b = re.sub(r"(?m)^Name = .*$", "Name = %s" % name, b)
                b = re.sub(r"(?m)^DMX = .*$", "DMX = %d" % (addr - 1), b)
                b = re.sub(r"(?m)^Channels = .*$", "Channels = %s" % ",".join(CH), b)
                fixs.append(("Fixture_x", b))
            names = {s for s, _ in others}
            for ch in CH:                          # sections des canaux absents des autres machines
                if ch not in ("pan", "tilt", "upan", "utilt") and ch not in names:
                    others.append((ch, nl.join(["Selected = 0", "CurveName = Default Curve", "Transition = 0",
                                                "Duration = 50", "Shift = 0.0", "Point_0 = 0,65535",
                                                "Point_1 = 65535,65535"]) + nl))
            n += 1
        params = [(s, b) for s, b in others if s == "Params"]
        rest = [(s, b) for s, b in others if s != "Params"]
        out = pre + "".join("[%s]%s%s" % (s, nl, b) for s, b in params)
        out += "".join("[Fixture_%d]%s%s" % (k, nl, b) for k, (_, b) in enumerate(fixs))
        out += "".join("[%s]%s%s" % (s, nl, b) for s, b in rest)
        if out != text:
            open(p, "wb").write(out.encode("utf-8"))
    return n


# ---------- master faders ----------
def process_faders(fx, sh):
    lyre_ids = [str(fid) for _, fid, _ in fx.get(LYRE, [])]
    kr_ids = {str(fid) for _, fid, _ in fx.get(KR, [])}
    bb_ids = [str(fid) for _, fid, _ in fx.get(BB, [])]
    sh_ids = [str(fid) for _, fid, _ in sh]
    raw = open(LIVE, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig", errors="replace")

    def fader(m):
        items = [x for x in m.group(2).split("|") if x and x.split(",")[0] not in sh_ids
                 and not (x.split(",")[0] in bb_ids and x.endswith(",dimmer"))]
        chans = {x.split(",", 1)[1] for x in items if x.split(",")[0] in lyre_ids}
        for ch in ("dimmer", "strobe_speed"):
            if ch in chans: items += ["%s,%s" % (fid, ch) for fid in sh_ids]
        if any(x.split(",")[0] in kr_ids and x.endswith(",dimmer") for x in items):
            items += ["%s,dimmer" % fid for fid in bb_ids]
        return m.group(1) + "".join(x + "|" for x in items)
    t = re.sub(r"(?m)^(v8_master_fader\d+ = )(.*)$", fader, t)
    open(LIVE, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))


def commit_show():
    if os.path.isdir(os.path.join(BASE, ".git")):
        subprocess.run(["git", "add", "-A"], cwd=BASE)
        subprocess.run(["git", "commit", "-qm", "SHEHDS en miroir des lyres (tools/add_shehds.py)"], cwd=BASE)


def main():
    for p in (LIVE, SCENES, os.path.join(BASE, "fixtures.ini")):
        if not os.path.exists(p): die("introuvable : " + p)
    real = os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep)
    reopen = False
    if real:
        reopen = sweetlight_quit()
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_shehds.py"]) != 0:
            die("sauvegarde impossible : rien n'a ete modifie")
    old_ids = {fid for _, fid, _ in fixtures_by_model().get(MODEL, [])}
    write_profile()
    patch_fixtures()
    fx = fixtures_by_model()
    sh = fx[MODEL]
    if not fx.get(LYRE): die("aucune lyre '%s' a copier" % LYRE)
    # retire aussi les SHEHDS d'une version precedente qui ne seraient plus patchees
    stats = process_scenes(fx, sh, old_ids | {fid for _, fid, _ in sh})
    ngpj = process_gpj(fx, sh)
    process_faders(fx, sh)
    print("add_shehds : %d SHEHDS (adresses %s) ; %d scenes en miroir des lyres, %d boutons Krypton, %d generateurs"
          % (len(sh), ", ".join(str(a) for a, _, _ in sh), stats["miroir"], stats["couleur_kr"], ngpj))
    if real:
        commit_show()
        if reopen: subprocess.run(["open", "-a", SWEETLIGHT_APP])


if __name__ == "__main__":
    main()
