#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Vue 2D de Sweetlight : une vraie image par machine, avec son numero en haut a droite.

Sweetlight garde pour chaque machine de la vue 2D (Editor/2DView/fixtures.ini, section [nom]) sa
position et sa propre image (cle "Image", chemin relatif au dossier 2dview_fixtures_pictures de
l'application, comme le 2DViewImage des fiches). L'image d'une fiche etant commune a toutes les
machines du modele, on donne ici a CHAQUE machine sa propre image numerotee.

  - photos : assets/2dview/_source/ (PRG Bad Boy : fiche PRG ; Krypton : photo revendeur ; ADJ Mega Hex
    Par : photo ADJ ; SHEHDS : couverture du manuel) ou bibliotheque Sweetlight (Accu-Compact) ; modeles sans photo = icone
    generique de Sweetlight, eclaircie (a remplacer quand on a une photo : la mettre dans _source/
    et la declarer dans FAMILIES) ;
  - fond blanc/gris detoure, image SxS RGBA (100 px : les 128 px de la bibliotheque se chevauchent) ;
  - numero = rang de la machine dans son modele, par adresse (1, 2, 3...) ;
  - images generees dans assets/2dview/, installees dans <app>/2dview_fixtures_pictures/Generaliste/
    (la synchro du vieux Mac les y recopie aussi).

Les positions de la vue 2D (placees a la main) ne sont pas touchees. Sur le show reel : ferme
Sweetlight proprement, sauvegarde, applique, commite le show et le relance.

Usage : python3 tools/gen_2dview.py [dossier_du_show] [--ranger]   (necessite Pillow ; defaut : copie v2/)
        --ranger : range aussi la vue 2D par familles (LAYOUT) ; sans lui, les positions ne bougent pas.
"""
import os, re, shutil, subprocess, sys, time
from PIL import Image, ImageDraw, ImageFont, ImageOps

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
RANGER = "--ranger" in sys.argv
BASE = os.path.abspath(ARGS[0]) if ARGS else os.path.join(REPO, "v2")
SRC = os.path.join(REPO, "assets", "2dview", "_source")
OUT = os.path.join(REPO, "assets", "2dview")
APP = "/Applications/SweetLight/TheLightingController.app"
LIB = "/Applications/SweetLight/TheLightingController/2dview_fixtures_pictures"
SUB = "Generaliste"                                   # sous-dossier de la bibliotheque Sweetlight
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
S = 120                                               # cote des images (= points de la vue 2D)

# modele -> (prefixe des fichiers, source, traitement) ; source "lib:" = bibliotheque Sweetlight
FAMILIES = {
    "prg":                      ("prg_bad_boy", "prg_bad_boy.png", {"flip": True}),      # photo accrochee
    "MAC250_KRYPTON":           ("mac250_krypton", "mac250_krypton.jpg", {"keep_w": 0.78, "white_holes": True}),  # sans le logo
    "SHEHDS Beam 12x12 (16ch)": ("shehds_beam", "shehds_beam_12x12.jpg", {"white_holes": True}),  # photo SHEHDS
    "JB systems Accu-Compact":  ("accu_compact", "lib:JBSystems/accu-compact.png", {}),
    "par adj ":                 ("par_adj", "adj_mega_hex_par.jpg", {"white_holes": True}),                 # ADJ Mega Hex Par (photo ADJ)
    # pas encore de photo : icone generique
    "Lyre Ali express":         ("lyre_ali", "lyre_bee_eye.jpg", {"white_holes": True}),   # "yeux d'abeille" (bee eye)
    "minibeamstpotled":         ("minibeam", "mini_beam_120w.jpg", {"white_holes": True}),  # mini LED beam/spot 120 W
    "7R230WBeam_(20ch)":        ("beam_7r230", "beam_7r_230.jpg", {"white_holes": True}),  # Beam 7R 230 W type "Sharpy"
    "hazer":                    ("hazer", "hazer_uking.jpg", {"white_holes": True}),       # UKing "Haze Machine"
    "machine étincelles":       ("etincelles", "etincelles_froides.jpg", {}),            # etincelles froides 600 W
}


def die(msg):
    sys.exit("gen_2dview : " + msg)


def cutout(im, tol=38):
    """Fond uni (couleur des bords) -> transparent, par remplissage depuis les bords."""
    im = im.convert("RGBA")
    w, h = im.size
    px = im.load()
    border = [px[x, y][:3] for x in range(w) for y in (0, h - 1)] + [px[x, y][:3] for y in range(h) for x in (0, w - 1)]
    bg = tuple(sorted(c[i] for c in border)[len(border) // 2] for i in range(3))
    close = lambda c: sum(abs(c[i] - bg[i]) for i in range(3)) <= tol
    seen = set(); stack = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    while stack:
        x, y = stack.pop()
        if (x, y) in seen or not (0 <= x < w and 0 <= y < h): continue
        seen.add((x, y))
        if px[x, y][3] and close(px[x, y][:3]):
            px[x, y] = (0, 0, 0, 0)
            stack += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return im


def base_image(src, opt):
    if src.startswith("lib:"):
        im = Image.open(os.path.join(LIB, src[4:])).convert("RGBA")
        if opt.get("generic"):                         # icones grises de Sweetlight : eclaircies
            r, g, b, a = im.split()
            lum = ImageOps.autocontrast(im.convert("L")).point(lambda v: 90 + v * 150 // 255)
            im = Image.merge("RGBA", (lum, lum, lum, a))
    else:
        im = Image.open(os.path.join(SRC, src))
        if opt.get("keep_w"): im = im.crop((0, 0, int(im.width * opt["keep_w"]), im.height))
        im = cutout(im, opt.get("tol", 38))
        if opt.get("white_holes"):                    # fond blanc enferme (entre les bras de la lyre)
            px = im.load()
            for y in range(im.height):
                for x in range(im.width):
                    if px[x, y][3] and min(px[x, y][:3]) > 236: px[x, y] = (0, 0, 0, 0)
        if opt.get("flip"): im = ImageOps.flip(im)
    box = im.getbbox()
    if box: im = im.crop(box)
    im.thumbnail((S - 6, S - 6), Image.LANCZOS)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(im, ((S - im.width) // 2, S - 3 - im.height), im)
    return out


def numbered(base, n):
    im = base.copy()
    d = ImageDraw.Draw(im)
    txt = str(n)
    h = S * 27 // 100                                  # pastille ~27 % du cote
    f = ImageFont.truetype(FONT, h * 8 // 10 if len(txt) == 1 else h * 7 // 10)
    w = max(h, d.textlength(txt, font=f) + h // 3)
    x1, y0 = S - 1, 1
    d.rounded_rectangle((x1 - w, y0, x1, y0 + h), radius=h // 4, fill=(255, 196, 0, 255), outline=(0, 0, 0, 255), width=2)
    d.text((x1 - w / 2, y0 + h / 2), txt, font=f, fill=(0, 0, 0, 255), anchor="mm")
    return im


def fixtures_by_model():
    txt = open(os.path.join(BASE, "fixtures.ini"), encoding="utf-8-sig").read()
    out = {}
    for b in re.findall(r"(?ms)^\[Fixture\d+\]\n(.*?)(?=^\[|\Z)", txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        out.setdefault(kv["model"], []).append((int(kv["address"]), kv["name"]))
    return {m: [nm for _, nm in sorted(v)] for m, v in out.items()}


def set_images(images):
    """images = {nom de machine: chemin relatif} -> cle Image de chaque section de la vue 2D."""
    p = os.path.join(BASE, "Editor", "2DView", "fixtures.ini")
    raw = open(p, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig")
    for name, rel in images.items():
        m = re.search(r"(?ms)^\[%s\]\n(.*?)(?=^\[|\Z)" % re.escape(name), t)
        if not m:
            t = t.rstrip("\n") + "\n[%s]\nImage = %s\n" % (name, rel); continue
        body = m.group(1)
        body = re.sub(r"(?m)^Image = .*\n", "", body) + "Image = %s\n" % rel
        t = t[:m.start(1)] + body + t[m.end(1):]
    open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))


# Rangement (option --ranger) : une rangee par famille, dans l'ordre des numeros. Coordonnees de la
# vue 2D (coin haut-gauche de l'image) ; 1 pixel d'image = 1 point de la vue 2D (mesure sur capture).
DX, DY, X0, Y0 = 124, 127, 14, 5                      # mesure sur capture : ~1018 x 765 points visibles (8 colonnes de 120)
LAYOUT = [  # (univers, [(modele, premier, dernier)] par rangee)
    (1, [[("MAC250_KRYPTON", 1, 6), ("7R230WBeam_(20ch)", 1, 1)],
         [("SHEHDS Beam 12x12 (16ch)", 1, 6), ("minibeamstpotled", 1, 2)],
         [("Lyre Ali express", 1, 4), ("hazer", 1, 1), ("machine étincelles", 1, 2)],
         [("par adj ", 1, 8)],
         [("JB systems Accu-Compact", 1, 6)],
         [("JB systems Accu-Compact", 7, 12)]]),
    (2, [[("prg", 1, 7)]]),
    (3, [[("prg", 8, 14)]]),
]


def arrange(fx):
    """Positions de la vue 2D selon LAYOUT (chaque onglet d'univers a sa propre grille)."""
    pos = {}
    for _, rows in LAYOUT:
        for r, row in enumerate(rows):
            c = 0
            for model, a, b in row:
                for name in fx.get(model, [])[a - 1:b]:
                    pos[name] = (X0 + DX * c, Y0 + DY * r); c += 1
    p = os.path.join(BASE, "Editor", "2DView", "fixtures.ini")
    raw = open(p, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    t = raw.decode("utf-8-sig")
    for name, (x, y) in pos.items():
        m = re.search(r"(?ms)^\[%s\]\n(.*?)(?=^\[|\Z)" % re.escape(name), t)
        if not m:
            t = t.rstrip("\n") + "\n[%s]\nPosition = %d,%d\n" % (name, x, y); continue
        body = re.sub(r"(?m)^Position = .*\n", "", m.group(1))
        t = t[:m.start(1)] + "Position = %d,%d\n" % (x, y) + body + t[m.end(1):]
    open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + t.encode("utf-8"))
    return len(pos)


def sweetlight_running():
    return subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0


def main():
    real = os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep)
    reopen = False
    if real and sweetlight_running():
        print("gen_2dview : fermeture de Sweetlight...")
        subprocess.run(["osascript", "-e", 'tell application "%s" to quit' % APP], capture_output=True)
        for _ in range(60):
            if not sweetlight_running(): break
            time.sleep(1)
        else:
            die("Sweetlight ne se ferme pas : rien n'a ete modifie")
        reopen = True
    if real and subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant gen_2dview.py"]) != 0:
        die("sauvegarde impossible : rien n'a ete modifie")
    fx = fixtures_by_model()
    for f in os.listdir(OUT):
        if f.endswith(".png"): os.remove(os.path.join(OUT, f))
    images = {}
    for model, names in fx.items():
        if model not in FAMILIES:
            print("  (pas d'image prevue pour %s)" % model); continue
        prefix, src, opt = FAMILIES[model]
        base = base_image(src, opt)
        for k, name in enumerate(names, start=1):
            fn = "%s_%02d.png" % (prefix, k)
            numbered(base, k).save(os.path.join(OUT, fn))
            images[name] = "%s/%s" % (SUB, fn)
    dest = os.path.join(LIB, SUB)
    os.makedirs(dest, exist_ok=True)
    for f in os.listdir(dest):
        if f.endswith(".png"): os.remove(os.path.join(dest, f))
    for f in os.listdir(OUT):
        if f.endswith(".png"): shutil.copy(os.path.join(OUT, f), dest)
    set_images(images)
    if RANGER: print("gen_2dview : vue 2D rangee (%d machines)" % arrange(fx))
    print("gen_2dview : %d machines, images dans %s" % (len(images), dest))
    if real:
        subprocess.run(["git", "add", "-A"], cwd=BASE)
        subprocess.run(["git", "commit", "-qm", "Vue 2D : images numerotees par machine (tools/gen_2dview.py)"], cwd=BASE)
        if reopen: subprocess.run(["open", "-a", APP])


if __name__ == "__main__":
    main()
