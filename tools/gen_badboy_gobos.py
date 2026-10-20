#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Vignettes des 14 gobos du PRG Bad Boy (assets/gobos/bb_w<roue>_g<n>.png) pour tools/add_badboy.py.

Source : images extraites (pdfimages) de la fiche PRG "Bad Boy CMY Spot Gobo Wheels" (Color Gobo Guide),
rangees dans assets/gobos/_source_badboy/. Retouche pour la lisibilite a 72 px : recadrage, motifs fins
epaissis, verre (rubberband, droplets, prisme) contraste. Format = tools/gen_thumbs.save_icon.

Usage : python3 tools/gen_badboy_gobos.py   (necessite Pillow)
"""
import os
from PIL import Image, ImageOps, ImageFilter, ImageEnhance, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src, out = os.path.join(ROOT, "assets", "gobos", "_source_badboy"), os.path.join(ROOT, "assets", "gobos")
S = 72
MAP = {"bb_w1_g1": 1, "bb_w1_g2": 2, "bb_w1_g3": 3, "bb_w1_g4": 4, "bb_w1_g5": 5, "bb_w1_g6": 6, "bb_w1_g7": 7,
       "bb_w2_g1": 9, "bb_w2_g2": 10, "bb_w2_g3": 11, "bb_w2_g4": 12, "bb_w2_g5": 13, "bb_w2_g6": 14, "bb_w2_g7": 15}
GLASS = {5, 13, 15}                      # rubberband, droplets, prisme : photos de verre
THIN = {2: 5, 3: 7, 7: 3, 9: 3, 6: 3}    # motifs fins : epaississement (taille du filtre max)
def save_icon(im, path):                 # = tools/gen_thumbs.save_icon
    content = im.convert("RGB").resize((S - 4, S - 4), Image.LANCZOS)
    rgba = Image.new("RGBA", (S, S), (0, 0, 0, 0)); rgba.paste(content.convert("RGBA"), (2, 2))
    rgba.quantize(colors=255, method=2).save(path, optimize=True)
def tight(im, thr=40):
    """recadre sur la partie claire (le motif) avec une petite marge, carre"""
    g = im.convert("L").point(lambda v: 255 if v > thr else 0)
    box = g.getbbox() or (0, 0) + im.size
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    r = max(box[2] - box[0], box[3] - box[1]) / 2 * 1.06
    return im.crop((int(cx - r), int(cy - r), int(cx + r), int(cy + r)))
for name, k in MAP.items():
    im = Image.open(os.path.join(src, "i-%03d.png" % k)).convert("RGB")
    w, h = im.size
    b = int(w * 0.04); im = im.crop((b, b, w - b, h - b)); w, h = im.size   # retire le cadre de la source
    if k == 5:
        m = int(w * 0.15); im = im.crop((m, m, w - m, h - m))
    if k in GLASS:
        im = tight(im, 25)
        if k == 15:                      # prisme : facettes presque du meme gris -> egalisation dans le disque
            m = Image.new("L", im.size, 0); ImageDraw.Draw(m).ellipse((im.width * .08, im.height * .08, im.width * .92, im.height * .92), fill=255)
            im = ImageOps.equalize(im.convert("L"), mask=m).convert("RGB")
        im = ImageOps.autocontrast(im, cutoff=1 if k != 15 else 0)
        im = ImageEnhance.Contrast(im).enhance(1.0 if k == 15 else 1.5)
        if k == 5: im = ImageEnhance.Color(im).enhance(1.6)
        im = ImageEnhance.Brightness(im).enhance(1.0 if k == 15 else 1.25)
        im = im.resize((S - 4, S - 4), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.5, 120, 2))
        # masque rond : fond noir autour du verre
        mask = Image.new("L", im.size, 0); ImageDraw.Draw(mask).ellipse((0, 0) + im.size, fill=255)
        bg = Image.new("RGB", im.size, (0, 0, 0)); bg.paste(im, (0, 0), mask); im = bg
    else:
        im = (tight(im.convert("L")) if k in THIN or k in (1, 4) else im).convert("L")
        if k in THIN:
            im = im.resize((360, 360), Image.LANCZOS).filter(ImageFilter.MaxFilter(THIN[k]))
        im = im.point(lambda v: 255 if v > 90 else 0).convert("RGB")
    save_icon(im, os.path.join(out, name + ".png"))


# ---------- vignettes avec repere (le titre Sweetlight serait illisible sur une image contrastee) ----------
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


def badge(base, text, path, arrow=False):
    """Image de base assombrie + texte blanc cerne de noir (+ fleche de rotation)."""
    from PIL import ImageFont
    im = Image.new("RGB", base.size, (0, 0, 0))
    im.paste(base.convert("RGB"), (0, 0), base.convert("RGBA"))
    im = ImageEnhance.Brightness(im).enhance(0.45).resize((288, 288), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    if arrow:                             # arc de cercle + pointe = "ca tourne"
        d.arc((28, 28, 260, 260), 200, 160, fill=(255, 210, 0), width=22)
        d.polygon([(232, 70), (282, 100), (222, 128)], fill=(255, 210, 0))
    f = ImageFont.truetype(FONT, 150 if len(text) <= 2 else 110)
    d.text((144, 150), text, font=f, fill="white", anchor="mm", stroke_width=10, stroke_fill="black")
    save_icon(im, path)


MOVES_DIR = os.path.join(ROOT, "assets", "moves")
for curve in ("circle_cw", "eight", "sweep_h", "ballyhoo", "wave"):          # mouvements GRAND_*
    badge(Image.open(os.path.join(MOVES_DIR, curve + ".png")), "x2", os.path.join(MOVES_DIR, "bb_%s_x2.png" % curve))
for w in (1, 2):                                                             # roues de gobos qui defilent
    badge(Image.open(os.path.join(out, "bb_w%d_g1.png" % w)), "R%d" % w, os.path.join(out, "bb_defile_r%d.png" % w), arrow=True)
