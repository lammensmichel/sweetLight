#!/usr/bin/env python3
"""Cree / regenere le show « Show laser » (v1 ET TheLightingController II) : 4 lasers RGB d'animation
en mode DMX 22 canaux (« Pro »), 5 pages APC40 (LASER LIVE, COULEUR, MOTIFS, MOUVEMENT, EFFETS).

Deux modeles de laser (bloc CONFIG, MODELES) :
  - lasers 1-2 : fiche « 22-channel model » (notice photographiee le 2026-12-08) ;
    reglage SUR le laser (code HAUT-BAS-HAUT-BAS) : Mode Setting = 0 (DMX), Channel Settings = 22CH ;
  - lasers 3-4 : autre modele, mode « Professional 21-channel » (notice photographiee le 2026-12-09) :
    mettre le laser en DMX 21 canaux. Pas de macros X/Y : remplacees par la trajectoire circulaire (CH17) ;
    pan/tilt : 51-204 = position, en dehors = deplacement auto (les valeurs sont bornees a 51-204).
  Adresses : 1 / 23 / 45 / 67 (le 21CH laisse un canal libre, 66 et 88).
Les scenes sont ecrites avec les valeurs du 22CH puis traduites pour le 21CH (convertir()).

Changer le rig = bloc CONFIG (nombre, adresses) puis relancer. Valeurs DMX = centre des plages de la
notice ; celles marquees « a verifier » sont des estimations (plage non detaillee dans la notice).
⚠️ Regenere tout le show : une retouche faite dans l'appli est ecrasee (elle reste dans l'historique
git du show v1, commite avant chaque regeneration). Ne change jamais le show actif.
Usage : python3 tools/new_laser.py     (refuse si le logiciel est ouvert sur ce show)
"""
import os
import random
import re
import shutil
import subprocess
import sys

# ---------------------------------------------------------------- CONFIG (rig)
NB_LASERS = 4
ADRESSE_DEPART = 1
PAS_ADRESSE = 22
SHOW = 'Show laser'
FICHE = 'laser rgb 22ch'
FICHE_21 = 'laser rgb 21ch'
MODELES = [FICHE, FICHE, FICHE_21, FICHE_21]   # modele de chaque laser, dans l'ordre des adresses
# machine a brouillard (UKing Haze Machine, fiche « hazer » de Generaliste : fog, fan) - meme adresse que Generaliste
HAZER = {'id': 1794000099, 'name': 'hazer', 'model': 'hazer', 'adresse': 205}
HZ = {'LEGER': (60, 60), 'MOYEN': (125, 125), 'FORT': (255, 255), 'STOP': (0, 0)}
NOM = 'laser'
ID_DEPART = 1794000001

# fiche : (nom du canal, role, niveaux [(nom, debut, fin)])
CANAUX = [
    ('dimmer', 'dim', []),
    ('red', 'r', []),
    ('green', 'g', []),
    ('blue', 'b', []),
    ('strobe_speed', 'strobe', [('no strobe', 0, 9), ('strobe slow to fast', 10, 255)]),
    ('color', 'couleur', [('fixed colors white-red-blue-purple-cyan-yellow-green', 0, 34),
                          ('overall color change', 35, 39), ('pattern initial color', 40, 44),
                          ('seven rainbow colors', 45, 46), ('2 segments', 47, 66), ('3 segments', 67, 96),
                          ('4 segments', 97, 126), ('8 segments', 127, 150), ('16 segments', 151, 174),
                          ('32 segments', 175, 214), ('analog color mixing', 215, 247), ('color gradient', 248, 255)]),
    ('color flow speed', 'flux', [('color does not run', 0, 9), ('color flow forward slow to fast', 10, 127),
                                  ('color flow reverse slow to fast', 128, 255)]),
    ('pattern selection', 'motif', []),
    ('pattern group selection', 'groupe', [('static group 1 geometric', 0, 24), ('static group 2 geometric', 25, 49),
                                           ('static group 3 edge highlight', 50, 74), ('static group 4 punched', 75, 99),
                                           ('reserved', 100, 124), ('ILDA animation 1', 125, 149),
                                           ('ILDA animation 2', 150, 174), ('ILDA animation 3 reserved', 175, 199),
                                           ('ILDA animation 4 reserved', 200, 224), ('ILDA animation 5 reserved', 225, 255)]),
    ('pattern size', 'taille', []),
    ('pattern zoom', 'zoom', [('pattern size selection', 0, 15), ('zoom small to large speed', 16, 55),
                              ('zoom large to small speed', 56, 95), ('size zoom speed', 96, 135),
                              ('two-point irregular loop', 136, 175), ('three-quarter irregular loop', 176, 215),
                              ('quadratic irregular loop', 216, 255)]),
    ('pattern rotation around the center', 'rot', [('rotation angle', 0, 127), ('forward rotation speed', 128, 191),
                                                   ('reverse rotation speed', 192, 255)]),
    ('pattern rotation around the X-axis', 'flipx', [('horizontal flip position', 0, 127),
                                                     ('horizontal flip speed', 128, 255)]),
    ('pattern rotation around the Y-axis', 'flipy', [('vertical flip position', 0, 127),
                                                     ('vertical flip speed', 128, 255)]),
    ('pan', 'pan', []),
    ('tilt', 'tilt', []),
    ('x macro', 'macrox', [('no function', 0, 15), ('x macro 1 slow to fast', 16, 95),
                           ('x macro 2 slow to fast', 96, 175), ('x macro 3 slow to fast', 176, 255)]),
    ('y macro', 'macroy', [('no function', 0, 15), ('y macro 1 slow to fast', 16, 95),
                           ('y macro 2 slow to fast', 96, 175), ('y macro 3 slow to fast', 176, 255)]),
    ('x direction wave', 'vague', [('no wave', 0, 1), ('wave amplitude and speed 8 steps', 2, 255)]),
    ('pattern drawing', 'trace', [('no drawing', 0, 1), ('manual drawing 1', 2, 63), ('manual drawing 2', 64, 127),
                                  ('auto drawing increase', 128, 153), ('auto drawing decrease', 154, 179),
                                  ('auto drawing in and out reverse', 180, 205), ('auto drawing in and out', 206, 255)]),
    ('built in dynamic effect', 'fx', [('no function', 0, 1), ('built-in effects selection', 2, 202),
                                       ('line effects', 203, 214), ('animation effects', 215, 224),
                                       ('outdoor landmark effects', 225, 234), ('random all effects', 235, 255)]),
    ('built-in dynamic effect speed', 'fxv', [('default speed', 0, 1), ('effect speed slow to fast', 2, 255)]),
]
assert len(CANAUX) == 22

# 2e modele, mode « Professional 21-channel » : memes noms de canaux que le 22CH quand la fonction existe
# (les faders maitres et les mouvements visent les canaux par leur nom)
CANAUX_21 = [
    ('dimmer', 'dim', []),
    ('red', 'r', []),
    ('green', 'g', []),
    ('blue', 'b', []),
    ('strobe_speed', 'strobe', [('no strobe', 0, 9), ('strobe slow to fast', 10, 255)]),
    ('color', 'couleur', [('fixed colors white-red-blue-pink-cyan-yellow-green', 0, 35),
                          ('overall color change', 36, 39), ('default color', 40, 44), ('colorful colors', 45, 48),
                          ('2 segments', 49, 64), ('3 segments', 65, 84), ('4 segments', 85, 100),
                          ('8 segments', 101, 116), ('16 segments', 117, 164), ('32 segments', 165, 212),
                          ('color dynamic flow 1', 213, 219), ('color dynamic flow 2', 220, 226),
                          ('color dynamic flow 3', 227, 233), ('color dynamic flow 4', 234, 240),
                          ('color dynamic flow 5', 241, 247), ('color dynamic flow 6', 248, 255)]),
    ('color flow speed', 'flux', [('no color flowing', 0, 9), ('color flow forward slow to fast', 10, 127),
                                  ('color flow reverse slow to fast', 128, 255)]),
    ('pattern selection', 'motif', []),
    ('pattern group selection', 'groupe', [('built-in group 1', 0, 24), ('built-in group 2', 25, 49),
                                           ('built-in group 3', 50, 74), ('built-in group 4', 75, 99),
                                           ('built-in group 5', 100, 124), ('ILDA animation 1', 125, 149),
                                           ('ILDA animation 2', 150, 174), ('ILDA animation 3', 175, 199),
                                           ('ILDA animation 4', 200, 224), ('ILDA animation 5', 225, 255)]),
    ('pattern size', 'taille', []),
    ('pattern zoom', 'zoom', [('pattern size selection', 0, 15), ('zoom small to large speed', 16, 55),
                              ('zoom large to small speed', 56, 95), ('zoom speed', 96, 135),
                              ('2-segment irregular cyclic zoom', 136, 175), ('3-segment irregular cyclic zoom', 176, 215),
                              ('4-segment irregular cyclic zoom', 216, 255)]),
    ('pattern rotation around the center', 'rot', [('rotation angle', 0, 127), ('forward rotation speed', 128, 191),
                                                   ('reverse rotation speed', 192, 255)]),
    ('pattern rotation around the X-axis', 'flipx', [('pan rotation position', 0, 127),
                                                     ('pan rotation speed', 128, 255)]),
    ('pattern rotation around the Y-axis', 'flipy', [('tilt rotation position', 0, 127),
                                                     ('tilt rotation speed', 128, 255)]),
    ('pan', 'pan', [('no function', 0, 1), ('pan move forward fast to slow', 2, 50), ('pan position', 51, 204),
                    ('pan move back slow to fast', 205, 255)]),
    ('tilt', 'tilt', [('no function', 0, 1), ('tilt move forward fast to slow', 2, 50), ('tilt position', 51, 204),
                      ('tilt move back slow to fast', 205, 255)]),
    ('circular trajectory', 'cercle', [('no function', 0, 1), ('circle forward speed increasing', 2, 127),
                                       ('circle reverse speed increasing', 128, 255)]),
    ('x direction wave', 'vague', [('no wave', 0, 9), ('wave range and speed', 10, 255)]),
    ('pattern drawing', 'trace', [('no drawing', 0, 1), ('manual drawing 1', 2, 63), ('manual drawing 2', 64, 127),
                                  ('auto drawing increase', 128, 153), ('auto drawing decrease', 154, 179),
                                  ('auto drawing in and out reverse', 180, 205), ('auto drawing in and out', 206, 255)]),
    ('built in dynamic effect', 'fx', [('no function', 0, 1), ('built-in effects selection', 2, 253),
                                       ('random all effects', 254, 255)]),
    ('built-in dynamic effect speed', 'fxv', [('default speed', 0, 1), ('effect speed slow to fast', 2, 255)]),
]
assert len(CANAUX_21) == 21

RGB = {'BLANC': (255, 255, 255), 'ROUGE': (255, 0, 0), 'ORANGE': (255, 80, 0), 'JAUNE': (255, 200, 0),
       'VERT': (0, 255, 0), 'CYAN': (0, 255, 255), 'BLEU': (0, 0, 255), 'VIOLET': (130, 0, 255),
       'ROSE': (255, 0, 110), 'MAGENTA': (255, 0, 255), 'AMBRE': (255, 130, 0), 'BLEU_CIEL': (60, 160, 255),
       'VERT_POMME': (120, 255, 0), 'LAVANDE': (170, 110, 255)}
COULEUR_BLANCHE = 2     # canal color : blanc fixe -> la couleur vient des canaux red/green/blue (a verifier)
MODES = {'CHANGEMENT': 37, 'ORIGINE': 42, 'ARC7': 45, 'SEG2': 56, 'SEG3': 81, 'SEG4': 111, 'SEG8': 138,
         'SEG16': 162, 'SEG32': 194, 'ANALOGIQUE': 231, 'DEGRADE': 251}
FLUX = {'STOP': 0, 'AVANT_LENT': 40, 'AVANT_RAPIDE': 120, 'ARRIERE_LENT': 150, 'ARRIERE_RAPIDE': 250}
GROUPES = {1: 12, 2: 37, 3: 62, 4: 87, 'ILDA1': 137, 'ILDA2': 162}
MOTIF = [16 + 32 * k for k in range(8)]     # 8 motifs repartis sur 0-255 dans chaque groupe
TAILLE = {'PETITE': 50, 'NORMALE': 140, 'GRANDE': 230}   # sens de la plage a verifier
STROBE = {'LENT': 40, 'MOYEN': 130, 'RAPIDE': 240}
CENTRE = 128            # pan/tilt : centre suppose de la plage 0-255 (a verifier)
FX = {'INTERNE_1': 20, 'INTERNE_2': 70, 'INTERNE_3': 120, 'INTERNE_4': 170, 'LIGNES': 208, 'ANIMATIONS': 219,
      'PAYSAGES': 229, 'ALEATOIRE': 245}
# traduction 22CH -> 21CH (centre des plages de la notice 21CH)
MODES_21 = {'CHANGEMENT': 37, 'ORIGINE': 42, 'ARC7': 46, 'SEG2': 56, 'SEG3': 75, 'SEG4': 92, 'SEG8': 108,
            'SEG16': 140, 'SEG32': 188, 'ANALOGIQUE': 230, 'DEGRADE': 251}   # ANALOGIQUE -> flux 3, DEGRADE -> flux 6
FX_21 = {'INTERNE_1': 20, 'INTERNE_2': 70, 'INTERNE_3': 120, 'INTERNE_4': 170, 'LIGNES': 200, 'ANIMATIONS': 225,
         'PAYSAGES': 245, 'ALEATOIRE': 255}   # pas de familles en 21CH : LIGNES/ANIMATIONS/PAYSAGES = effets internes
MACRO_21 = {55: 40, 135: 80, 215: 120}   # macro 1/2/3 -> cercle avant (macro X) ou arriere (+128, macro Y)
POS_21 = (51, 204)                       # pan/tilt : plage « position » du 21CH
# ---------------------------------------------------------------- fin CONFIG

HOME = os.path.expanduser('~')
TOOLS = os.path.dirname(os.path.abspath(__file__))
V1 = f'{HOME}/TheLightingController/LightShows'
V2 = f'{HOME}/TheLightingController_II/LightShows'
SRC, MODELE, DST, DST2 = f'{V1}/Generaliste', f'{V1}/Buddha', f'{V1}/{SHOW}', f'{V2}/{SHOW}'
sys.path.insert(0, TOOLS)
sys.argv = sys.argv[:1]
from convert_tlc2_show import apc_palette, nearest_led  # noqa: E402

N = NB_LASERS
assert len(MODELES) == N
IDS = [ID_DEPART + i for i in range(N)]
NOMS = [NOM if i == 0 else f'{NOM} #{i + 1}' for i in range(N)]
FICHES = {FICHE: CANAUX, FICHE_21: CANAUX_21}
CHANNELS = {m: [c for c, _, _ in FICHES[m]] for m in FICHES}
INDEX = {m: {role: k for k, (_, role, _) in enumerate(FICHES[m])} for m in FICHES}
ADRESSES = []
for _m in MODELES:
    ADRESSES.append(ADRESSE_DEPART if not ADRESSES else ADRESSES[-1] + PAS_ADRESSE)
INV = lambda d: {v: k for k, v in d.items()}   # noqa: E731


def convertir(modele, etat):
    """Etat ecrit en valeurs 22CH -> valeurs du modele du laser ({role: valeur ou (valeur, fondu)}).
    '_look' = nom d'un dessin de LOOKS -> groupe/motif propres au modele."""
    if '_look' in etat:
        etat = dict(etat)
        lk = etat.pop('_look')
        lk = lk[0] if isinstance(lk, tuple) else lk
        etat['groupe'], etat['motif'] = LOOKS[lk][modele]
    if modele == FICHE:
        return etat
    out = {}
    for role, v in etat.items():
        val, fade = v if isinstance(v, tuple) else (v, False)
        if role == 'couleur' and val in INV(MODES):
            val = MODES_21[INV(MODES)[val]]
        elif role == 'fx' and val in INV(FX):
            val = FX_21[INV(FX)[val]]
        elif role == 'vague' and val:
            val = max(val, 10)
        elif role in ('pan', 'tilt'):
            val = min(max(val, POS_21[0]), POS_21[1])
        elif role in ('macrox', 'macroy'):
            autre = etat.get('macroy' if role == 'macrox' else 'macrox', 0)
            if not val and autre:
                continue          # l'autre macro pilote le cercle
            role, val = 'cercle', (MACRO_21.get(val, 80) + (128 if role == 'macroy' else 0) if val else 0)
        if role in INDEX[modele]:
            out[role] = (val, True) if fade else val
    return out
SCENES = {}   # nom -> [(duree_ms, [etat de chaque laser])], etat = {role: valeur ou (valeur, True) = fondu}
FLASH = set()


def scene(name, steps):
    SCENES[name] = [(ms, [dict(e(i)) if callable(e) else dict(e) for i in range(N)]) for ms, e in steps]


def fixe(name, etat):
    scene(name, [(500, etat)])


def col(c, d=255):
    r, g, b = RGB[c]
    return {'dim': d, 'strobe': 0, 'couleur': COULEUR_BLANCHE, 'r': r, 'g': g, 'b': b}


def mode(m, flux=None):
    e = {'dim': 255, 'strobe': 0, 'couleur': MODES[m], 'r': 255, 'g': 255, 'b': 255}
    if flux is not None:
        e['flux'] = flux
    return e


GEO = {'zoom': 0, 'rot': 0, 'flipx': 0, 'flipy': 0, 'pan': CENTRE, 'tilt': CENTRE, 'macrox': 0, 'macroy': 0,
       'vague': 0, 'trace': 0, 'fx': 0}


def look(groupe, motif):
    """Motif complet : groupe + motif + taille normale + geometrie remise a zero (recentre)."""
    return {'groupe': GROUPES[groupe], 'motif': MOTIF[motif], 'taille': TAILLE['NORMALE'], **GEO}


def dims(allumes, extra=None):
    s = set(allumes)
    return lambda i: {'dim': 255 if i in s else 0, **(extra or {})}


def chase(name, ensembles, ms=140, extra=None):
    scene(name, [(ms, dims(s, extra)) for s in ensembles])


def spread(a, b, i):
    return round(a + (b - a) * i / (N - 1)) if N > 1 else round((a + b) / 2)


def build_scenes():
    paires = [i for i in range(N) if i % 2 == 0]
    impaires = [i for i in range(N) if i % 2]
    seul = [[i] for i in range(N)]
    retour = seul + seul[-2:0:-1]
    moitie = (N + 1) // 2
    centre_ext = [[moitie - 1 - k, N - moitie + k] for k in range(moitie)]
    arc = ['ROUGE', 'ORANGE', 'JAUNE', 'VERT', 'CYAN', 'BLEU', 'VIOLET', 'ROSE']

    # --- couleurs (RGB) et modes multicolores du laser
    for c in RGB:
        fixe(f'LZ_COL_{c}', col(c))
    for m in MODES:
        fixe(f'LZ_MODE_{m}', mode(m))
    for f, v in FLUX.items():
        fixe(f'LZ_FLUX_{f}', {'flux': v})
    for a, b in (('ROUGE', 'BLEU'), ('VERT', 'VIOLET'), ('CYAN', 'MAGENTA'), ('JAUNE', 'BLEU')):
        scene(f'LZ_BI_{a}_{b}', [(500, lambda i, a=a, b=b: col(a if i % 2 == 0 else b))])
    fixe('LZ_MULTI', lambda i: col(arc[(i * 2) % len(arc)]))
    for k in range(N):
        scene(f'LZ_SEUL_{k + 1}', [(500, dims([k]))])
    scene('LZ_PAIRES', [(500, dims(paires))])
    scene('LZ_IMPAIRES', [(500, dims(impaires))])
    scene('LZ_GAUCHE', [(500, dims(range(N // 2)))])
    scene('LZ_DROITE', [(500, dims(range(N // 2, N)))])

    # --- motifs
    for g in (1, 2, 3, 4):
        for k in range(8):
            fixe(f'LZ_G{g}_M{k + 1}', look(g, k))
    for g in ('ILDA1', 'ILDA2'):
        for k in range(4):
            fixe(f'LZ_{g}_A{k + 1}', look(g, k * 2))
    for n, (g, k) in enumerate([(1, 0), (1, 3), (2, 1), (2, 5), (3, 2), (3, 6), (4, 1), ('ILDA1', 0)], 1):
        fixe(f'LZ_LOOK_{n}', look(g, k))
    # pads « dessin » : seulement le dessin (+ allume) -> ils ne remettent plus a zero mouvements / effets (13/12)
    for n in [n for n in SCENES if n.startswith(('LZ_G1_', 'LZ_G2_', 'LZ_G3_', 'LZ_G4_', 'LZ_ILDA', 'LZ_LOOK_'))]:
        SCENES[n] = [(ms, [{'dim': 255, **{r: v for r, v in e.items() if r in ROLES_FORME}} for e in etats])
                     for ms, etats in SCENES[n]]

    # --- mouvement (fonctions du laser)
    for n, v in (('ANGLE_0', 0), ('ANGLE_45', 16), ('ANGLE_90', 32), ('ROT_LENT', 140), ('ROT_RAPIDE', 185),
                 ('ROT_INV_LENT', 200), ('ROT_INV_RAPIDE', 250)):
        fixe(f'LZ_{n}', {'rot': v})
    for ax in ('X', 'Y'):
        r = 'flipx' if ax == 'X' else 'flipy'
        fixe(f'LZ_FLIP{ax}_LENT', {r: 150})
        fixe(f'LZ_FLIP{ax}_RAPIDE', {r: 240})
        fixe(f'LZ_FLIP{ax}_90', {r: 32})
    fixe('LZ_FLIP_STOP', {'flipx': 0, 'flipy': 0, 'rot': 0})
    for n, p, t in (('CENTRE', CENTRE, CENTRE), ('GAUCHE', 70, CENTRE), ('DROITE', 186, CENTRE),
                    ('HAUT', CENTRE, 186), ('BAS', CENTRE, 70)):
        fixe(f'LZ_POS_{n}', {'pan': p, 'tilt': t, 'macrox': 0, 'macroy': 0})
    scene('LZ_POS_EVENTAIL', [(500, lambda i: {'pan': spread(70, 186, i), 'tilt': CENTRE, 'macrox': 0, 'macroy': 0})])
    scene('LZ_POS_CROISE', [(500, lambda i: {'pan': spread(186, 70, i), 'tilt': CENTRE, 'macrox': 0, 'macroy': 0})])
    fixe('LZ_RESET', {'taille': TAILLE['NORMALE'], **GEO})
    for ax in ('X', 'Y'):
        r = 'macrox' if ax == 'X' else 'macroy'
        for k, v in ((1, 55), (2, 135), (3, 215)):
            fixe(f'LZ_MACRO_{ax}{k}', {r: v})
    fixe('LZ_VAGUE_LENTE', {'vague': 20})
    fixe('LZ_VAGUE_MOYENNE', {'vague': 115})
    fixe('LZ_VAGUE_RAPIDE', {'vague': 240})
    fixe('LZ_MACRO_STOP', {'macrox': 0, 'macroy': 0, 'vague': 0})

    # --- effets internes, trace, zoom, taille
    for n, v in FX.items():
        fixe(f'LZ_FX_{n}', {'fx': v})   # sans dimmer : ne coupe plus chenillards / SEUL / PAIRES (13/12)
    fixe('LZ_FX_STOP', {'fx': 0})
    fixe('LZ_FX_LENT', {'fxv': 40})
    fixe('LZ_FX_RAPIDE', {'fxv': 220})
    for n, v in (('TRACE_1', 32), ('TRACE_2', 96), ('TRACE_AUTO', 140), ('TRACE_ALLER_RETOUR', 230)):
        fixe(f'LZ_{n}', {'trace': v})
    for n, v in (('ZOOM_PETIT_GRAND', 35), ('ZOOM_VA_VIENT', 115), ('ZOOM_IRREGULIER', 195)):
        fixe(f'LZ_{n}', {'zoom': v})
    fixe('LZ_ZOOM_STOP', {'zoom': 0, 'trace': 0})
    for n, v in TAILLE.items():
        fixe(f'LZ_TAILLE_{n}', {'taille': v, 'zoom': 0})

    # --- strobes, chenillards, effets de couleur entre lasers
    for n, v in STROBE.items():
        fixe(f'LZ_STROBE_{n}', {'strobe': v})
    fixe('LZ_STROBE_STOP', {'strobe': 0})
    scene('LZ_STROBE_PAIRES', [(500, lambda i: {'dim': 255 if i % 2 == 0 else 0, 'strobe': STROBE['MOYEN']})])
    scene('LZ_STROBE_IMPAIRES', [(500, lambda i: {'dim': 255 if i % 2 else 0, 'strobe': STROBE['MOYEN']})])
    scene('LZ_FLASH', [(90, {'dim': 255}), (240, {'dim': 0})])
    r = random.Random('LZ_FLASH_ALEATOIRE')
    scene('LZ_FLASH_ALEATOIRE', [(80, dims(r.sample(range(N), 1))) for _ in range(24)])
    chase('LZ_CHENILLARD', seul, 160)
    chase('LZ_ALLER_RETOUR', retour, 140)
    chase('LZ_PAIR_IMPAIR', [paires, impaires], 250)
    chase('LZ_REMPLISSAGE', [list(range(k + 1)) for k in range(N)] + [list(range(k + 1, N)) for k in range(N)], 120)
    chase('LZ_CENTRE_EXT', centre_ext, 200)
    r = random.Random('LZ_ALEATOIRE')
    chase('LZ_ALEATOIRE', [r.sample(range(N), 2) for _ in range(16)], 150)
    scene('LZ_VAGUE', [(150, lambda i, k=k: {'dim': (255 if (i + k) % N == 0 else 60, True)}) for k in range(N)])
    scene('LZ_RESPIRATION', [(1500, {'dim': (255, True)}), (1500, {'dim': (30, True)})])
    scene('LZ_PULSE', [(260, {'dim': 255}), (260, {'dim': 40})])
    police = lambda a, b: (lambda i: col(a if i % 2 == 0 else b))
    scene('LZ_POLICE', [(200, police('ROUGE', 'BLEU')), (200, police('BLEU', 'ROUGE'))])
    scene('LZ_ARC_EN_CIEL', [(400, col(c)) for c in arc])
    scene('LZ_ARC_DECALE', [(350, lambda i, k=k: col(arc[(i * 2 + k) % len(arc)])) for k in range(len(arc))])
    r = random.Random('LZ_DISCO')
    scene('LZ_DISCO', [(250, lambda i, cs=[r.choice(arc) for _ in range(N)]: col(cs[i])) for _ in range(12)])

    # --- impacts et utilitaires
    fixe('LZ_HIT_BLANC', col('BLANC'))
    fixe('LZ_HIT_ROUGE', col('ROUGE'))
    fixe('LZ_HIT_STROBE', {'dim': 255, 'strobe': STROBE['RAPIDE']})
    FLASH.update({'LZ_HIT_BLANC', 'LZ_HIT_ROUGE', 'LZ_HIT_STROBE'})
    fixe('LZ_LASERS_ON', {**col('VERT'), **look(1, 0)})
    # un laser a la fois, 2 s chacun, motif simple au centre : verifier adresses et ordre
    scene('LZ_TEST_PATCH', [(2000, lambda i, k=k: {**col('BLANC', 255 if i == k else 0), **look(1, 0)})
                            for k in range(N)] + [(2000, {'dim': 0})])
    # couleurs = r/g/b/couleur seulement : plus de dim/strobe qui coupaient strobes, chenillards, SEUL (13/12)
    for n in [n for n in SCENES if n.startswith(COULEUR_PURE)]:
        SCENES[n] = [(ms, [{r: v for r, v in e.items() if r not in ('dim', 'strobe')} for e in etats])
                     for ms, etats in SCENES[n]]
    build_tableaux()
    build_mouvements()
    for n, (fog, fan) in HZ.items():
        SCENES[f'HZ_{n}'] = [(500, [{'fog': fog, 'fan': fan}])]
    SCENES['HZ_SHOT'] = [(500, [{'fog': 255, 'fan': 255}])]
    FLASH.add('HZ_SHOT')
    noir = {'dim': 0, 'strobe': 0, 'fx': 0}
    fixe('LZ_BLACKOUT', noir)
    fixe('LZ_NOIR_TOTAL', noir)


# ---------------------------------------------------------------- tableaux complets (page TABLEAUX)
def tab(groupe, motif, couleur='ARC7', flux=None, taille='NORMALE', **anim):
    """Etat COMPLET d'un laser : tous les canaux poses, donc un pad = un rendu fini, anime par le laser.
    couleur = un mode de MODES (multicolore) ou une couleur de RGB ; anim = roles a animer (rot, vague, ...)."""
    e = {'dim': 255, 'strobe': 0, 'groupe': GROUPES[groupe], 'motif': MOTIF[motif], 'taille': TAILLE[taille],
         'flux': FLUX['AVANT_LENT'] if flux is None else FLUX[flux], 'fxv': 0, **GEO}
    e.update(col(couleur) if couleur in RGB else mode(couleur))
    e.update(anim)
    return e


TABLEAUX = []   # 5 lignes x 8, dans l'ordre de la page


def tableau(nom, etat):
    scene(f'LZ_T_{nom}', [(500, etat)])
    TABLEAUX.append(f'LZ_T_{nom}')


# Dessins reperes a la camera (catalogue 09/12) : (groupe DMX, motif) pour chaque modele -> meme dessin sur les 4 lasers
G = {1: 12, 2: 37, 3: 62, 4: 87, 5: 112}
LOOKS = {
    # ⚠️ 22CH groupe 1 motif 0 = LIGNE horizontale, son cercle est groupe 2 motif 0 (camera 10/12) ; 21CH = l'inverse
    'CERCLE':      {FICHE: (G[2], 0),   FICHE_21: (G[1], 0)},
    'LIGNE':       {FICHE: (G[1], 0),   FICHE_21: (G[2], 0)},
    'CARRE':       {FICHE: (G[1], 64),  FICHE_21: (G[1], 64)},
    'POINTILLES':  {FICHE: (G[4], 128), FICHE_21: (G[2], 128)},   # cercle en pointilles
    'COURBE':      {FICHE: (G[2], 64),  FICHE_21: (G[2], 112)},
    'VAGUE':       {FICHE: (G[2], 128), FICHE_21: (G[1], 16)},
    'ETOILE':      {FICHE: (G[1], 144), FICHE_21: (G[1], 96)},
    'ANNEAUX':     {FICHE: (G[2], 32),  FICHE_21: (G[2], 160)},   # rangee de petits cercles
    'POINTS':      {FICHE: (G[2], 224), FICHE_21: (G[2], 192)},   # points eparpilles
    'FAISCEAUX':   {FICHE: (G[3], 48),  FICHE_21: (G[4], 80)},    # eventail de faisceaux
    'NUAGE':       {FICHE: (G[4], 80),  FICHE_21: (G[5], 160)},   # faisceaux / points partout
    'CROISES':     {FICHE: (G[3], 160), FICHE_21: (G[4], 176)},   # faisceaux croises
}
BPM_REF = 128                        # tempo house : les mouvements durent 1, 2 ou 4 temps
T = 60000 / BPM_REF                  # 1 temps = 469 ms
FORME = {'CERCLE': 0, 'CARRE': 64}   # groupe 1 : identiques sur les 2 modeles (reperage camera 09/12)
A90 = 32                             # rotation X/Y ou angle : 0-127 = un tour -> 32 = 90 deg (cercle -> ligne)


def club(forme='CERCLE', couleur='CYAN', flux='STOP', **anim):
    """Rendu club : dessin de LOOKS (bon groupe/motif selon le modele) + animations."""
    e = tab(1, 0, couleur, flux, **anim)
    e['_look'] = forme
    return e


def nappe(couleur='CYAN', flux='STOP', **anim):
    """Ligne horizontale (vrai motif « ligne » de chaque modele) -> nappe dans la fumee."""
    return club('LIGNE', couleur, flux, **anim)


def rideau(couleur='CYAN', flux='STOP', **anim):
    """Nappe tournee de 90 deg = rideau vertical."""
    return nappe(couleur, flux, **{'rot': A90, **anim})


def tableau_anim(nom, base, pas, temps=4):
    """Tableau anime : base (etat ou fonction(i)) + pas = liste d'ecarts (dict ou fonction(i)) enchaines en fondu
    (la scene boucle ; vitesse = fader Vitesse)."""
    def etape(d):
        def f(i):
            e = dict(base(i) if callable(base) else base)
            for r, v in (d(i) if callable(d) else d).items():
                e[r] = (v, True)
            return e
        return f
    scene(f'LZ_T_{nom}', [(round(temps * T), etape(d)) for d in pas])
    TABLEAUX.append(f'LZ_T_{nom}')


HAUT_BAS = [{'tilt': 100}, {'tilt': 156}]
GAUCHE_DROITE = [{'pan': 90}, {'pan': 166}]
ROND = [{'pan': 128 + dx, 'tilt': 128 + dy} for dx, dy in ((22, 0), (0, 22), (-22, 0), (0, -22))]
BALANCE = [{'rot': 56}, {'rot': 72}]     # ligne : +-22 deg autour de l'horizontale (64 = 180 deg = meme ligne)
TOUR = 127                               # angle 0-127 = un tour (rotation, bascules X/Y)


def anim_pos(nom, base, n, temps, f, tours=()):
    """Tableau anime PAR SWEETLIGHT (fondus de positions) : identique sur les 2 modeles de laser.
    n pas sur `temps` temps ; f(k, i) -> {role: valeur} pour k = 0..n (k = n doit boucler sur k = 0) ;
    `tours` = roles d'angle qui font des tours complets : au bout du tour, saut invisible 127 -> 0 (10 ms)."""
    ms = temps * T / n
    def etape(k, fondu=True):
        def g(i):
            e = dict(base(i) if callable(base) else base)
            for r, v in f(k, i).items():
                e[r] = (v, True) if fondu else v
            return e
        return g
    pas = [(ms, etape(k)) for k in range(1, n + 1)]
    if tours:
        pas.append((10, etape(0, fondu=False)))
    scene(f'LZ_T_{nom}', pas)
    TABLEAUX.append(f'LZ_T_{nom}')


def tour(k, n, sens=1):
    """Angle du pas k sur n pour un tour complet (sens -1 = a l'envers)."""
    a = round(TOUR * k / n)
    return a if sens > 0 else (TOUR - a) % (TOUR + 1)


def sinus(k, n, centre, ampl, phase=0.0):
    import math
    return round(centre + ampl * math.sin(2 * math.pi * k / n + phase))


ARC = ['ROUGE', 'ORANGE', 'JAUNE', 'VERT', 'CYAN', 'BLEU', 'VIOLET', 'MAGENTA']


def rgb(c):
    r, g, b = RGB[c]
    return {'r': r, 'g': g, 'b': b}


def build_tableaux():
    """Tout le mouvement est calcule par Sweetlight (fondus d'angle / taille / pan-tilt / couleur) : les fonctions
    animees internes du laser (zoom cyclique, vague, trace, vitesses) different entre les 2 modeles (camera 09/12).
    Seule la ligne AUTO utilise les effets internes (differents par modele)."""
    TABLEAUX.clear()
    gauche = lambda i: i < N / 2   # noqa: E731
    ouvre = [lambda i: {'pan': 128}, lambda i: {'pan': spread(80, 176, i)}]
    croise = [lambda i: {'pan': spread(80, 176, i)}, lambda i: {'pan': spread(176, 80, i)}]
    # L1 : NAPPES
    tableau_anim('NAPPE_MONTE', nappe('CYAN'), HAUT_BAS, 4)
    anim_pos('NAPPE_ONDULE', nappe('VERT'), 8, 8, lambda k, i: {'tilt': sinus(k, 8, 128, 26), 'pan': sinus(k, 8, 128, 18, 1.57)})
    anim_pos('LIQUID_SKY', nappe('BLEU_CIEL'), 8, 8, lambda k, i: {'tilt': sinus(k, 8, 128, 20), 'rot': sinus(k, 8, 0 + 6, 6, 1.57)})
    anim_pos('NAPPE_VAGUE', nappe('VIOLET'), 8, 4, lambda k, i: {'rot': sinus(k, 8, 64, 9), 'tilt': sinus(k, 8, 128, 22, 1.57)})
    tableau_anim('NAPPE_BALANCE', nappe('ROUGE'), BALANCE, 2)
    anim_pos('NAPPE_ARC', nappe('ROUGE'), 8, 8, lambda k, i: {**rgb(ARC[k % 8]), 'tilt': sinus(k, 8, 128, 24)})
    anim_pos('NAPPE_3D', nappe('CYAN'), 8, 8, lambda k, i: {'rot': sinus(k, 8, 64, 14), 'pan': sinus(k, 8, 128, 20, 1.57)})
    tableau_anim('NAPPE_EVENTAIL', nappe('VERT'), ouvre, 4)
    # L2 : TUNNELS (cercle face au public)
    anim_pos('TUNNEL_ZOOM', club('CERCLE', 'VERT'), 8, 4, lambda k, i: {'taille': 60 + 20 * (k % 8)}, tours=('taille',))
    anim_pos('TUNNEL_RESPIRE', club('CERCLE', 'CYAN'), 8, 8, lambda k, i: {'taille': sinus(k, 8, 140, 70)})
    anim_pos('TUNNEL_SEG', club('CERCLE', 'ROUGE'), 8, 8, lambda k, i: {**rgb(ARC[k % 8]), 'rot': tour(k, 8)}, tours=('rot',))
    anim_pos('TUNNEL_PULSE', club('CERCLE', 'BLEU'), 2, 1, lambda k, i: {'taille': 210 if k % 2 else 110})
    tableau_anim('TUNNEL_VAGUE', club('CERCLE', 'ROUGE'), HAUT_BAS, 4)
    tableau_anim('TUNNEL_ROND', club('CERCLE', 'MAGENTA'), ROND, 1)
    anim_pos('TUNNEL_CARRE', club('CARRE', 'VERT'), 8, 4, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    anim_pos('TUNNEL_3D', club('CERCLE', 'CYAN'), 8, 4, lambda k, i: {'taille': sinus(k, 8, 150, 60), 'pan': sinus(k, 8, 128, 18), 'tilt': sinus(k, 8, 128, 18, 1.57)})
    # L3 : LAMES, RIDEAUX, EVENTAILS
    anim_pos('LAME_ROT', nappe('CYAN'), 8, 4, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    anim_pos('LAME_RAPIDE', nappe('VERT'), 8, 1, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    tableau_anim('RIDEAU_BALAYE', rideau('BLEU'), GAUCHE_DROITE, 4)
    anim_pos('RIDEAU_VAGUE', rideau('VIOLET'), 8, 2, lambda k, i: {'pan': sinus(k, 8, 128, 30)})
    tableau_anim('EVENTAIL', nappe('CYAN'), [lambda i: {'pan': 128, 'tilt': 150},
                                             lambda i: {'pan': spread(80, 176, i), 'tilt': 110}], 4)
    tableau_anim('CROISE', rideau('ROUGE'), croise, 4)
    anim_pos('CISEAUX', nappe('VERT'), 8, 4, lambda k, i: {'rot': tour(k, 8, 1 if gauche(i) else -1)}, tours=('rot',))
    anim_pos('HELICE', nappe('CYAN'), 8, 2, lambda k, i: {'rot': tour(k, 8), 'tilt': sinus(k, 8, 128, 16)}, tours=('rot',))
    # L4 : FAISCEAUX (eventails / nuages de points / croises dans la fumee) ; les effets AUTO internes
    # (differents selon le modele) restent sur la page EFFETS
    fx = lambda lk, c, **a: forme(lk, c, **a)   # noqa: E731
    anim_pos('FAISCEAUX_MONTE', fx('FAISCEAUX', 'VERT'), 2, 4, lambda k, i: {'tilt': 156 if k % 2 else 100})
    anim_pos('FAISCEAUX_ROT', fx('FAISCEAUX', 'CYAN'), 8, 4, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    tableau_anim('FAISCEAUX_EVENTAIL', fx('FAISCEAUX', 'MAGENTA'), ouvre, 4)
    anim_pos('NUAGE_LIQUIDE', fx('NUAGE', 'BLEU_CIEL'), 8, 8, lambda k, i: {'tilt': sinus(k, 8, 128, 24), 'pan': sinus(k, 8, 128, 14, 1.57)})
    anim_pos('NUAGE_COULEURS', fx('NUAGE', 'ROUGE'), 8, 4, lambda k, i: {**rgb(ARC[k % 8]), 'rot': tour(k, 8)}, tours=('rot',))
    anim_pos('CROISES_3D', fx('CROISES', 'VERT'), 8, 4, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    anim_pos('POINTS_PLUIE', fx('POINTS', 'CYAN'), 8, 4, lambda k, i: {'tilt': sinus(k, 8, 128, 26), 'rot': tour(k, 8)}, tours=('rot',))
    anim_pos('NUAGE_STROBE', fx('NUAGE', 'BLANC', strobe=STROBE['MOYEN']), 8, 8, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    # L5 : DROPS / IMPACTS
    tableau_anim('NAPPE_STROBE', nappe('BLANC', strobe=STROBE['RAPIDE']), HAUT_BAS, 1)
    anim_pos('TUNNEL_STROBE', club('CERCLE', 'BLANC', strobe=STROBE['RAPIDE']), 2, 1,
             lambda k, i: {'taille': 210 if k % 2 else 110})
    anim_pos('BUILD', club('CERCLE', 'BLANC', strobe=STROBE['MOYEN']), 16, 16,
             lambda k, i: {'taille': 50 + 11 * (k % 16)}, tours=('taille',))
    anim_pos('DROP_NAPPE', nappe('ROUGE'), 2, 1, lambda k, i: {**rgb(ARC[(k * 3) % 8]), 'tilt': 156 if k % 2 else 100})
    anim_pos('DROP_TUNNEL', club('CERCLE', 'ROUGE'), 8, 2,
             lambda k, i: {**rgb(ARC[k % 8]), 'rot': tour(k, 8), 'taille': 210 if k % 2 else 130}, tours=('rot',))
    anim_pos('DROP_CISEAUX', lambda i: nappe('ROUGE' if gauche(i) else 'BLEU'), 8, 1,
             lambda k, i: {'rot': tour(k, 8, 1 if gauche(i) else -1)}, tours=('rot',))
    tableau_anim('DROP_EVENTAIL', nappe('BLANC'), ouvre, 1)
    tableau('NOIR', {'dim': 0, 'strobe': 0, 'fx': 0})
    assert len(TABLEAUX) == 40, len(TABLEAUX)
    FLASH.update({'LZ_T_NAPPE_STROBE', 'LZ_T_TUNNEL_STROBE'})
    build_formes()
    build_pro()
    sans_couleur()
    couches()
    build_flash()
    build_shows()


FLASHP = []   # page FLASH LIVE : tout est a tenir (flash) pour jouer avec les doigts sur la musique


def build_flash():
    """Page FLASH LIVE : chaque pad n'agit que tant qu'il est tenu, puis on retombe sur le tableau en cours.
    Couleurs = RGB seul ; positions = pan/tilt seul ; formes = dessin seul (garde la couleur) ; impacts."""
    FLASHP.clear()

    def fl(nom, etapes):
        n = f'LZ_FL_{nom}'
        scene(n, etapes)
        FLASHP.append(n)
        FLASH.add(n)

    def fx1(nom, etat):
        fl(nom, [(500, etat)])

    def fondu(d):
        return {r: (v, True) for r, v in d.items()}
    for c in ['ROUGE', 'ORANGE', 'JAUNE', 'VERT', 'CYAN', 'BLEU', 'VIOLET', 'BLANC',
              'MAGENTA', 'ROSE', 'AMBRE', 'BLEU_CIEL', 'VERT_POMME', 'LAVANDE']:
        fx1(c, {'couleur': COULEUR_BLANCHE, **rgb(c)})
    fl('ARC_RAPIDE', [(round(T / 2), {'couleur': COULEUR_BLANCHE, **rgb(c)}) for c in ARC])
    fl('ROUGE_BLEU', [(round(T / 2), lambda i, k=k: {'couleur': COULEUR_BLANCHE,
                                                     **rgb('ROUGE' if (i + k) % 2 == 0 else 'BLEU')}) for k in range(2)])
    for n, p_, t in (('HAUT', CENTRE, 170), ('BAS', CENTRE, 90), ('GAUCHE', 80, CENTRE), ('DROITE', 176, CENTRE),
                     ('CENTRE', CENTRE, CENTRE)):
        fx1(n, {'pan': p_, 'tilt': t})
    fl('EVENTAIL', [(500, lambda i: {'pan': spread(70, 186, i), 'tilt': CENTRE})])
    fl('CROISE', [(500, lambda i: {'pan': spread(186, 70, i), 'tilt': CENTRE})])
    fl('ROND', [(round(T / 4), fondu({'pan': 128 + dx, 'tilt': 128 + dy}))
                for dx, dy in ((26, 0), (0, 26), (-26, 0), (0, -26))])
    for lk, nom in (('LIGNE', 'NAPPE'), ('CERCLE', 'TUNNEL'), ('FAISCEAUX', 'FAISCEAUX'), ('NUAGE', 'NUAGE'),
                    ('ETOILE', 'ETOILE'), ('POINTS', 'POINTS'), ('ANNEAUX', 'ANNEAUX'), ('CROISES', 'CROISES')):
        fx1(nom, {'_look': lk, 'dim': 255})
    fx1('STROBE_LENT', {'dim': 255, 'strobe': STROBE['LENT']})
    fx1('STROBE_RAPIDE', {'dim': 255, 'strobe': STROBE['RAPIDE']})
    fx1('TUNNEL_STROBE', {'_look': 'CERCLE', 'dim': 255, 'strobe': STROBE['RAPIDE'], 'couleur': COULEUR_BLANCHE,
                          **rgb('BLANC'), 'taille': 220})
    fx1('NAPPE_STROBE', {'_look': 'LIGNE', 'dim': 255, 'strobe': STROBE['RAPIDE'], 'couleur': COULEUR_BLANCHE,
                         **rgb('BLANC')})
    fx1('NOIR', {'dim': 0})
    fx1('FLASH_BLANC', {'dim': 255, 'strobe': 0, 'couleur': COULEUR_BLANCHE, **rgb('BLANC'), 'taille': 230})
    fx1('ZOOM_MAX', {'taille': 245})
    fl('ROTATION', [(round(T / 8), fondu({'rot': tour(k, 8)})) for k in range(1, 9)] + [(10, {'rot': 0})])
    assert len(FLASHP) == 40, len(FLASHP)


# pads dont la COULEUR est l'effet : ils gardent leurs couleurs ; tous les autres dessins / mouvements ne touchent
# plus a la couleur -> on garde celle choisie sur la page COULEUR (demande de Michel, 12/12)
COULEUR_EFFET = {'NAPPE_ARC', 'TUNNEL_SEG', 'NUAGE_COULEURS', 'DROP_NAPPE', 'DROP_TUNNEL', 'DROP_CISEAUX',
                 'NAPPE_STROBE', 'TUNNEL_STROBE', 'BUILD', 'DROP_EVENTAIL', 'D_ARC_EN_CIEL', 'A_ROUGE_BLEU',
                 'A_CYAN_MAGENTA', 'A_VERT_BLANC', 'A_STROBE_CHASE', 'M_COULEURS_8', 'M_TUNNEL_8', 'M_STROBE_MONTE',
                 'I_FLASH_NAPPE', 'I_FLASH_TUNNEL', 'I_FLASH_FAISCEAUX', 'I_FLASH_NUAGE', 'I_FLASH_ROUGE',
                 'I_STROBE_8HZ', 'I_FLASH_CROISES', 'D_CHENILLARD'}
ROLES_COULEUR = ('r', 'g', 'b', 'couleur', 'flux')
ROLES_FORME = ('groupe', 'motif', 'taille')
COULEUR_PURE = ('LZ_COL_', 'LZ_MODE_', 'LZ_BI_', 'LZ_MULTI', 'LZ_POLICE', 'LZ_ARC_EN_CIEL', 'LZ_ARC_DECALE', 'LZ_DISCO')
# canaux qu'un tableau ne doit pas figer a leur valeur neutre (sinon il ecrase la page MOUVEMENT / EFFETS)
NEUTRE = {'strobe': 0, 'fx': 0, 'fxv': 0, 'zoom': 0, 'trace': 0, 'rot': 0, 'flipx': 0, 'flipy': 0,
          'macrox': 0, 'macroy': 0, 'vague': 0}


def couches():
    """Calques (demande de Michel 13/12 : « les couleurs / formes / effets / mouvements s'ecrasent ») :
    un canal qu'AUCUN tableau (TABLEAUX/FORMES/PRO/DRAPEAUX, hors flashs) ne met hors neutre est retire de tous
    les tableaux -> changer de tableau ne coupe plus effets internes, trace, zoom, bascules, macros, vagues.
    Les canaux qu'au moins un tableau anime (rot, strobe, pan/tilt...) restent ecrits partout : sinon le tableau
    precedent laisserait sa valeur (meme si Sweetlight ne coupe pas l'ancien bouton de la page)."""
    famille = TABLEAUX + FORMES + PRO + DRAPEAUX
    def valeur(v):
        return v[0] if isinstance(v, tuple) else v
    utilises = {r for n in famille if n not in FLASH for _, etats in SCENES[n] for e in etats
                for r, v in e.items() if r in NEUTRE and valeur(v) != NEUTRE[r]}
    retires = set(NEUTRE) - utilises
    for n in famille:
        SCENES[n] = [(ms, [{r: v for r, v in e.items() if not (r in retires and valeur(v) == NEUTRE[r])}
                           for e in etats]) for ms, etats in SCENES[n]]
    return retires


def sans_couleur():
    for n in TABLEAUX + FORMES + PRO:
        if n[len('LZ_T_'):] in COULEUR_EFFET:
            continue
        SCENES[n] = [(ms, [{r: v for r, v in e.items() if r not in ROLES_COULEUR} for e in etats])
                     for ms, etats in SCENES[n]]
    build_drapeaux()


PRO = []   # page PRO (5 x 8) : techniques de shows pro (decalages, alternances, respirations, impacts, montees)


def build_pro():
    """Techniques relevees dans les guides de shows laser pro (recherche 10/12) :
    effet DECALE d'un laser a l'autre (il « voyage »), alternances pair/impair, respirations apres les gros moments,
    impacts (flash), montees longues. Tout en fondus Sweetlight -> identique sur les 2 modeles."""
    import math
    PRO.clear()
    ph = lambda i: 2 * math.pi * i / N   # noqa: E731
    pair = lambda i: i % 2 == 0           # noqa: E731

    def pro(nom, *a, **k):
        anim_pos(nom, *a, **k)
        PRO.append(TABLEAUX.pop())

    def pro_t(nom, *a):
        tableau_anim(nom, *a)
        PRO.append(TABLEAUX.pop())

    # L1 : DECALES (l'effet traverse les lasers)
    pro('D_VAGUE_NAPPES', nappe('CYAN'), 8, 4, lambda k, i: {'tilt': round(128 + 26 * math.sin(2 * math.pi * k / 8 + ph(i)))})
    pro('D_LAMES_TOURNENT', nappe('VERT'), 8, 4, lambda k, i: {'rot': 16 * i + 8 * k}, tours=('rot',))   # ligne : 1/2 tour (64) = meme ligne
    pro('D_EVENTAIL_VAGUE', forme('FAISCEAUX', 'MAGENTA'), 8, 4, lambda k, i: {'pan': round(128 + 30 * math.sin(2 * math.pi * k / 8 + ph(i)))})
    pro('D_NUAGE_VAGUE', forme('NUAGE', 'BLEU_CIEL'), 8, 8, lambda k, i: {'tilt': round(128 + 24 * math.sin(2 * math.pi * k / 8 + ph(i)))})
    pro('D_ETOILES', forme('ETOILE', 'JAUNE'), 8, 4, lambda k, i: {'rot': tour(k, 8, 1 if pair(i) else -1)}, tours=('rot',))
    pro('D_TUNNELS', club('CERCLE', 'CYAN'), 8, 4, lambda k, i: {'taille': round(140 + 70 * math.sin(2 * math.pi * k / 8 + ph(i)))})
    pro('D_ARC_EN_CIEL', nappe('ROUGE'), 8, 4, lambda k, i: {**rgb(ARC[(k + 2 * i) % 8]), 'tilt': round(128 + 20 * math.sin(2 * math.pi * k / 8 + ph(i)))})
    pro('D_CHENILLARD', forme('FAISCEAUX', 'BLANC'), N, 2, lambda k, i: {'dim': 255 if k % N == i else 0})
    # L2 : ALTERNANCES (pair / impair, 2 couleurs)
    pro('A_NAPPES', nappe('CYAN'), 2, 1, lambda k, i: {'dim': 255 if (k % 2 == 0) == pair(i) else 0})
    pro('A_FAISCEAUX', forme('FAISCEAUX', 'VERT'), 2, 1, lambda k, i: {'dim': 255 if (k % 2 == 0) == pair(i) else 0})
    pro('A_PING_PONG', forme('NUAGE', 'MAGENTA'), 2 * N - 2, 2,
        lambda k, i: {'dim': 255 if i == (list(range(N)) + list(range(N - 2, 0, -1)))[k % (2 * N - 2)] else 0})
    pro('A_ROUGE_BLEU', nappe('ROUGE'), 2, 1, lambda k, i: rgb('ROUGE' if (k % 2 == 0) == pair(i) else 'BLEU'))
    pro('A_CYAN_MAGENTA', forme('FAISCEAUX', 'CYAN'), 2, 1, lambda k, i: rgb('CYAN' if (k % 2 == 0) == pair(i) else 'MAGENTA'))
    pro('A_VERT_BLANC', club('CERCLE', 'VERT'), 2, 1, lambda k, i: {**rgb('VERT' if (k % 2 == 0) == pair(i) else 'BLANC'),
                                                                   'taille': 200 if k % 2 else 120})
    pro('A_GAUCHE_DROITE', forme('POINTS', 'CYAN'), 2, 2, lambda k, i: {'dim': 255 if (k % 2 == 0) == (i < N / 2) else 0})
    pro('A_STROBE_CHASE', forme('FAISCEAUX', 'BLANC', strobe=STROBE['LENT']), 2, 0.5,
        lambda k, i: {'dim': 255 if (k % 2 == 0) == pair(i) else 0})
    # L3 : RESPIRATIONS (calme apres un gros moment)
    pro('R_NAPPE_BLEUE', nappe('BLEU'), 2, 16, lambda k, i: {'tilt': 136 if k % 2 else 120})
    pro('R_TUNNEL_LENT', club('CERCLE', 'VIOLET'), 8, 16, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    pro('R_NUAGE_LENT', forme('NUAGE', 'BLEU'), 8, 16, lambda k, i: {'tilt': sinus(k, 8, 128, 16)})
    pro('R_COURBE', forme('COURBE', 'CYAN'), 2, 16, lambda k, i: {'pan': 140 if k % 2 else 116})
    pro('R_2_LASERS', nappe('CYAN'), 2, 8, lambda k, i: {'dim': 255 if i in (1, 2) else 0, 'tilt': 134 if k % 2 else 122})
    pro('R_AMBRE', nappe('AMBRE'), 2, 16, lambda k, i: {'tilt': 136 if k % 2 else 120})
    pro('R_ANNEAUX', forme('ANNEAUX', 'LAVANDE'), 2, 16, lambda k, i: {'taille': 170 if k % 2 else 110})
    pro('R_POINTS', forme('POINTS', 'BLEU_CIEL'), 8, 16, lambda k, i: {'rot': tour(k, 8)}, tours=('rot',))
    # L4 : IMPACTS (a tenir : flash) - « coupure puis un seul flash » sur le drop
    pro('I_FLASH_NAPPE', nappe('BLANC'), 1, 1, lambda k, i: {})
    pro('I_FLASH_TUNNEL', club('CERCLE', 'BLANC'), 1, 1, lambda k, i: {'taille': 230})
    pro('I_FLASH_FAISCEAUX', forme('FAISCEAUX', 'BLANC'), 1, 1, lambda k, i: {})
    pro('I_FLASH_NUAGE', forme('NUAGE', 'BLANC'), 1, 1, lambda k, i: {})
    pro('I_FLASH_ROUGE', forme('FAISCEAUX', 'ROUGE'), 1, 1, lambda k, i: {})
    pro('I_STROBE_8HZ', nappe('BLANC', strobe=STROBE['MOYEN']), 1, 1, lambda k, i: {})
    pro('I_FLASH_CROISES', forme('CROISES', 'BLANC'), 1, 1, lambda k, i: {})
    pro('I_COUPURE', {'dim': 0, 'strobe': 0, 'fx': 0}, 1, 1, lambda k, i: {})
    FLASH.update(f'LZ_T_{n}' for n in ('I_FLASH_NAPPE', 'I_FLASH_TUNNEL', 'I_FLASH_FAISCEAUX', 'I_FLASH_NUAGE',
                                       'I_FLASH_ROUGE', 'I_STROBE_8HZ', 'I_FLASH_CROISES', 'I_COUPURE'))
    # L5 : MONTEES (builds longs : 4 ou 8 mesures, puis le drop)
    pro('M_TUNNEL_8', club('CERCLE', 'BLANC'), 32, 32, lambda k, i: {'taille': 40 + 6 * k}, tours=('taille',))
    pro('M_NAPPE_MONTE_8', nappe('CYAN'), 32, 32, lambda k, i: {'tilt': 100 + 2 * k}, tours=('tilt',))
    pro('M_ROT_ACCELERE', nappe('VERT'), 30, 16,
        lambda k, i: {'rot': round(TOUR * k * k / 900)}, tours=('rot',))
    pro('M_FAISCEAUX_4', forme('FAISCEAUX', 'MAGENTA'), 16, 16, lambda k, i: {'tilt': 100 + 3 * k}, tours=('tilt',))
    pro('M_STROBE_MONTE', club('CERCLE', 'BLANC', strobe=STROBE['LENT']), 4, 16,
        lambda k, i: {'strobe': [60, 110, 160, 210][k % 4]})
    pro('M_COULEURS_8', nappe('ROUGE'), 32, 32, lambda k, i: {**rgb(ARC[(k // 4) % 8]), 'tilt': 100 + 2 * k}, tours=('tilt',))
    pro('M_NUAGE_SERRE', forme('NUAGE', 'BLANC'), 16, 16, lambda k, i: {'taille': 230 - 9 * k}, tours=('taille',))
    pro('M_TOUT_ENSEMBLE', forme('FAISCEAUX', 'BLANC'), 16, 16,
        lambda k, i: {'dim': 255 if i <= (k - 1) // 4 else 0, 'tilt': 100 + 3 * k}, tours=('tilt',))
    assert len(PRO) == 40, len(PRO)


FORMES_LOOKS = ['POINTILLES', 'COURBE', 'VAGUE', 'ETOILE', 'ANNEAUX', 'POINTS', 'FAISCEAUX', 'NUAGE']
FORMES_COUL = ['CYAN', 'MAGENTA', 'VERT', 'JAUNE', 'BLEU', 'ROUGE', 'VERT', 'CYAN']
FORMES = []    # 5 lignes x 8 (ligne = mouvement, colonne = dessin)


def forme(lk, couleur, **anim):
    return club(lk, couleur, **anim)


def build_formes():
    """Page FORMES : dessin x mouvement x couleur, tout anime par Sweetlight (identique sur les 4 lasers)."""
    FORMES.clear()
    lignes = [
        ('ROT', 8, 4, lambda k, i, c: {'rot': tour(k, 8)}, ('rot',)),
        ('INVERSE', 8, 8, lambda k, i, c: {'rot': tour(k, 8, -1), **rgb(c if k < 4 else ARC[(ARC.index(c) + 4) % 8] if c in ARC else c)}, ('rot',)),
        ('BALAYE', 8, 4, lambda k, i, c: {'pan': sinus(k, 8, 128, 34), 'tilt': sinus(k, 8, 128, 12, 1.57)}, ()),
        ('ZOOM', 4, 2, lambda k, i, c: {'taille': 220 if k % 2 else 90, **rgb(ARC[k % 8])}, ()),
        ('ROND', 8, 4, lambda k, i, c: {'pan': sinus(k, 8, 128, 24), 'tilt': sinus(k, 8, 128, 24, 1.57),
                                        'rot': tour(k, 8), **rgb(ARC[k % 8])}, ('rot',)),
    ]
    for nom, n, temps, f, tours in lignes:
        for lk, c in zip(FORMES_LOOKS, FORMES_COUL):
            anim_pos(f'F_{lk}_{nom}', forme(lk, c), n, temps, lambda k, i, f=f, c=c: f(k, i, c), tours=tours)
            FORMES.append(TABLEAUX.pop())


SHOWS = {   # show automatique : tableaux enchaines, chacun tenu N mesures (4 temps a BPM_REF)
    'CHILL': (8, ['NAPPE_ONDULE', 'F_COURBE_INVERSE', 'LIQUID_SKY', 'NUAGE_LIQUIDE', 'TUNNEL_RESPIRE', 'F_ANNEAUX_BALAYE',
                  'NAPPE_3D', 'F_POINTILLES_ROT']),
    'MONTEE': (8, ['NAPPE_MONTE', 'FAISCEAUX_MONTE', 'TUNNEL_SEG', 'F_ETOILE_ROT', 'LAME_ROT', 'POINTS_PLUIE',
                   'F_VAGUE_BALAYE', 'CROISES_3D']),
    'PEAK': (4, ['DROP_NAPPE', 'NUAGE_COULEURS', 'DROP_CISEAUX', 'F_FAISCEAUX_ZOOM', 'NAPPE_STROBE', 'FAISCEAUX_ROT',
                 'DROP_TUNNEL', 'NUAGE_STROBE']),
}


def build_shows():
    for nom, (mesures, liste) in SHOWS.items():
        SCENES[f'LZ_SHOW_{nom}'] = enchaine(liste, mesures)
    mix = [t for nom in ('CHILL', 'MONTEE', 'PEAK') for t in SHOWS[nom][1]]
    SCENES['LZ_SHOW_MIX'] = enchaine(mix, 4)


def enchaine(liste, mesures):
    """Pas des tableaux mis bout a bout ; un tableau anime est rejoue jusqu'a remplir ses mesures."""
    cible = mesures * 4 * T
    out = []
    for t in liste:
        pas = SCENES[f'LZ_T_{t}']
        if len(pas) == 1:
            out.append((round(cible), pas[0][1]))
            continue
        fait = 0
        while fait < cible - 1:
            for ms, e in pas:
                out.append((ms, e))
                fait += ms
    return out


def build_mouvements():
    """Mouvements pan/tilt en scenes fondues (les .gpj ne tournent pas en v1, mesure 09/12) :
    1 point = 1/2 temps a BPM_REF, amplitude +-A autour du centre ; ne touche qu'a pan/tilt."""
    import math
    A = 28
    def pts(f, n):
        return [f(2 * math.pi * k / n) for k in range(n)]
    formes = {
        'CERCLE': pts(lambda t: (math.cos(t), math.sin(t)), 8),
        'HUIT': pts(lambda t: (math.sin(t), math.sin(2 * t)), 12),
        'VAGUE': pts(lambda t: (math.sin(t), 0.5 * math.sin(3 * t)), 12),
        'BALAYAGE': [(-1, 0), (1, 0)],
        'ETOILE': [(math.cos(2 * math.pi * k / 5 + math.pi / 2), math.sin(2 * math.pi * k / 5 + math.pi / 2))
                   for k in (0, 2, 4, 1, 3)],
        'CARRE1': [(-1, -1), (1, -1), (1, 1), (-1, 1)],
        'TRIANGLE': [(0, 1), (0.87, -0.5), (-0.87, -0.5)],
        'LISSAJOUS': pts(lambda t: (math.sin(3 * t), math.sin(2 * t)), 16),
    }
    for nom, p in formes.items():
        lent = nom in ('BALAYAGE', 'CARRE1', 'TRIANGLE', 'ETOILE')
        scene(f'LZ_MV_{nom}', [(round((2 if lent else 0.5) * T), {'pan': (round(CENTRE + A * x), True),
                                                                      'tilt': (round(CENTRE + A * y), True)})
                               for x, y in p])


# ---------------------------------------------------------------- pages (5 x 8 pads)

# ---------------------------------------------------------------- page DRAPEAUX (page 9 = Stop All Clips)
# (nom, forme, couleurs) : H = bandes horizontales -> nappes, V = bandes verticales -> rideaux, C = autre -> cercle
DRAPEAUX_DEF = [
    ('BELGIQUE', 'V', ['NOIR', 'JAUNE', 'ROUGE']), ('FRANCE', 'V', ['BLEU', 'BLANC', 'ROUGE']),
    ('ITALIE', 'V', ['VERT', 'BLANC', 'ROUGE']), ('ALLEMAGNE', 'H', ['NOIR', 'ROUGE', 'JAUNE']),
    ('PAYS_BAS', 'H', ['ROUGE', 'BLANC', 'BLEU']), ('LUXEMBOURG', 'H', ['ROUGE', 'BLANC', 'BLEU_CIEL']),
    ('IRLANDE', 'V', ['VERT', 'BLANC', 'ORANGE']), ('ROYAUME_UNI', 'C', ['BLEU', 'BLANC', 'ROUGE']),
    ('ESPAGNE', 'H', ['ROUGE', 'JAUNE', 'ROUGE']), ('PORTUGAL', 'V', ['VERT', 'ROUGE']),
    ('SUISSE', 'C', ['ROUGE', 'BLANC']), ('AUTRICHE', 'H', ['ROUGE', 'BLANC', 'ROUGE']),
    ('POLOGNE', 'H', ['BLANC', 'ROUGE']), ('UKRAINE', 'H', ['BLEU', 'JAUNE']),
    ('SUEDE', 'C', ['BLEU', 'JAUNE']), ('DANEMARK', 'C', ['ROUGE', 'BLANC']),
    ('NORVEGE', 'C', ['ROUGE', 'BLANC', 'BLEU']), ('FINLANDE', 'C', ['BLANC', 'BLEU']),
    ('GRECE', 'H', ['BLEU', 'BLANC']), ('TCHEQUIE', 'H', ['BLANC', 'ROUGE', 'BLEU']),
    ('HONGRIE', 'H', ['ROUGE', 'BLANC', 'VERT']), ('ROUMANIE', 'V', ['BLEU', 'JAUNE', 'ROUGE']),
    ('BULGARIE', 'H', ['BLANC', 'VERT', 'ROUGE']), ('CROATIE', 'H', ['ROUGE', 'BLANC', 'BLEU']),
    ('BRESIL', 'C', ['VERT', 'JAUNE', 'BLEU']), ('ARGENTINE', 'H', ['BLEU_CIEL', 'BLANC', 'BLEU_CIEL']),
    ('ETATS_UNIS', 'H', ['ROUGE', 'BLANC', 'BLEU']), ('CANADA', 'V', ['ROUGE', 'BLANC', 'ROUGE']),
    ('MEXIQUE', 'V', ['VERT', 'BLANC', 'ROUGE']), ('COLOMBIE', 'H', ['JAUNE', 'BLEU', 'ROUGE']),
    ('JAPON', 'C', ['BLANC', 'ROUGE']), ('TURQUIE', 'C', ['ROUGE', 'BLANC']),
    ('MAROC', 'C', ['ROUGE', 'VERT']), ('ALGERIE', 'V', ['VERT', 'BLANC', 'ROUGE']),
    ('TUNISIE', 'C', ['ROUGE', 'BLANC']), ('SENEGAL', 'V', ['VERT', 'JAUNE', 'ROUGE']),
    ('COTE_IVOIRE', 'V', ['ORANGE', 'BLANC', 'VERT']), ('CAMEROUN', 'V', ['VERT', 'ROUGE', 'JAUNE']),
    ('RD_CONGO', 'C', ['BLEU_CIEL', 'ROUGE', 'JAUNE']), ('EUROPE', 'C', ['BLEU', 'JAUNE']),
]
assert len(DRAPEAUX_DEF) == 40
DRAPEAUX = []
BTN_DRAPEAU = {}


def build_drapeaux():
    """Chaque pad : les couleurs du drapeau l'une apres l'autre sur les 4 lasers (2 temps chacune, noir = coupure),
    puis le drapeau « deploye » 4 temps : un laser par bande (nappes empilees, rideaux cote a cote ou cercles)."""
    DRAPEAUX.clear()
    for nom, f, cols in DRAPEAUX_DEF:
        def etat(c, f=f):
            base = nappe('BLANC') if f == 'H' else rideau('BLANC') if f == 'V' else club('CERCLE', 'BLANC')
            return {**base, 'dim': 0} if c == 'NOIR' else {**base, **rgb(c)}
        pas = [(round(2 * T), lambda i, c=c: etat(c)) for c in cols]

        def deploye(i, cols=cols, f=f):
            e = etat(cols[round(i * (len(cols) - 1) / (N - 1))] if N > 1 else cols[0])
            if f == 'H':
                e['tilt'] = spread(160, 96, i)
            elif f == 'V':
                e['pan'] = spread(96, 160, i)
            return e
        pas.append((round(4 * T), deploye))
        scene(f'LZ_D_{nom}', pas)
        DRAPEAUX.append(f'LZ_D_{nom}')
        BTN_DRAPEAU[f'LZ_D_{nom}'] = COULEUR_BTN[next((c for c in cols if c not in ('NOIR', 'BLANC')), 'BLANC')]
    FLASH.update(DRAPEAUX)   # pads drapeaux en flash : allumes tant que le pad est tenu


def row(prefix, names):
    return [f'{prefix}{n}' for n in names]


MOUVEMENTS = ['CERCLE', 'HUIT', 'VAGUE', 'BALAYAGE', 'ETOILE', 'CARRE1', 'TRIANGLE', 'LISSAJOUS']
PAGES = [
    ('TABLEAUX', None),     # rempli apres build_scenes() (5 lignes de TABLEAUX)
    ('FORMES', None),       # rempli apres build_scenes() : dessin x mouvement x couleur
    ('LASER LIVE', [
        row('LZ_COL_', ['BLANC', 'ROUGE', 'VERT', 'BLEU', 'JAUNE', 'CYAN', 'MAGENTA']) + ['LZ_MODE_ARC7'],
        row('LZ_LOOK_', range(1, 9)),
        row('LZ_SHOW_', ['CHILL', 'MONTEE', 'PEAK', 'MIX']) + row('HZ_', ['LEGER', 'MOYEN', 'SHOT', 'STOP']),
        row('LZ_', ['ROT_LENT', 'ROT_RAPIDE', 'FLIPX_LENT', 'FLIPY_LENT', 'VAGUE_MOYENNE']) + ['LZ_MV_CERCLE',
                                                                                              'LZ_MV_HUIT', 'LZ_ZOOM_VA_VIENT'],
        row('LZ_', ['HIT_BLANC', 'HIT_ROUGE', 'HIT_STROBE', 'FX_ALEATOIRE', 'FX_ANIMATIONS', 'TRACE_AUTO', 'RESET',
                    'BLACKOUT'])]),
    ('COULEUR', [
        row('LZ_COL_', ['BLANC', 'ROUGE', 'ORANGE', 'JAUNE', 'VERT', 'CYAN', 'BLEU', 'VIOLET']),
        row('LZ_COL_', ['ROSE', 'MAGENTA', 'AMBRE', 'BLEU_CIEL', 'VERT_POMME', 'LAVANDE']) + row('LZ_MODE_', ['CHANGEMENT', 'ORIGINE']),
        row('LZ_MODE_', ['ARC7', 'SEG2', 'SEG3', 'SEG4', 'SEG8', 'SEG16', 'SEG32', 'DEGRADE']),
        row('LZ_FLUX_', FLUX) + ['LZ_MODE_ANALOGIQUE', 'LZ_MULTI', 'LZ_BI_ROUGE_BLEU'],
        row('LZ_SEUL_', range(1, N + 1))[:4] + row('LZ_', ['PAIRES', 'IMPAIRES', 'GAUCHE', 'DROITE'])]),
    ('FLASH LIVE', None),   # rempli apres build_scenes() : tout a tenir (couleurs, positions, formes, impacts)
    ('MOUVEMENT', [
        row('LZ_', ['ANGLE_0', 'ANGLE_45', 'ANGLE_90', 'ROT_LENT', 'ROT_RAPIDE', 'ROT_INV_LENT', 'ROT_INV_RAPIDE',
                    'FLIP_STOP']),
        row('LZ_', ['FLIPX_LENT', 'FLIPX_RAPIDE', 'FLIPX_90', 'FLIPY_LENT', 'FLIPY_RAPIDE', 'FLIPY_90',
                    'VAGUE_LENTE', 'VAGUE_RAPIDE']),
        row('LZ_POS_', ['CENTRE', 'GAUCHE', 'DROITE', 'HAUT', 'BAS', 'EVENTAIL', 'CROISE']) + ['LZ_RESET'],
        [f'LZ_MV_{m}' for m in MOUVEMENTS],
        row('LZ_MACRO_', ['X1', 'X2', 'X3', 'Y1', 'Y2', 'Y3', 'STOP']) + ['LZ_VAGUE_MOYENNE']]),
    ('EFFETS', [
        row('LZ_FX_', ['INTERNE_1', 'INTERNE_2', 'INTERNE_3', 'LIGNES', 'ANIMATIONS', 'PAYSAGES', 'ALEATOIRE', 'STOP']),
        row('LZ_', ['TRACE_1', 'TRACE_2', 'TRACE_AUTO', 'TRACE_ALLER_RETOUR', 'ZOOM_PETIT_GRAND', 'ZOOM_VA_VIENT',
                    'ZOOM_IRREGULIER', 'ZOOM_STOP']),
        row('LZ_STROBE_', ['LENT', 'MOYEN', 'RAPIDE', 'STOP', 'PAIRES', 'IMPAIRES']) + ['LZ_FLASH', 'LZ_FLASH_ALEATOIRE'],
        row('LZ_', ['CHENILLARD', 'ALLER_RETOUR', 'REMPLISSAGE', 'CENTRE_EXT', 'ALEATOIRE', 'RESPIRATION', 'ARC_DECALE',
                    'BI_VERT_VIOLET']),
        row('LZ_', ['FX_LENT', 'FX_RAPIDE', 'TAILLE_PETITE', 'TAILLE_NORMALE', 'TAILLE_GRANDE', 'TEST_PATCH',
                    'LASERS_ON', 'NOIR_TOTAL'])]),
    ('PRO', None),          # rempli apres build_scenes() : techniques de shows pro (page 8)
    ('DRAPEAUX', None),     # rempli apres build_scenes() : 40 drapeaux (page 9 = Stop All Clips)
]

COULEUR_BTN = {**{k: (r << 16) | (g << 8) | b for k, (r, g, b) in RGB.items()},
               'NOIR': 0x303030, 'BLACKOUT': 0x303030, 'POLICE': 0x4040FF, 'STROBE': 0xFFFFFF, 'FLASH': 0xFFFFFF}
FAMILLE = [('HZ_', 0xB0B0B0), ('LZ_SHOW', 0xFFFF00), ('LZ_T_F_', 0x40FF80), ('LZ_T_AUTO', 0xFF00FF), ('LZ_T_NOIR', 0x303030), ('LZ_T_', 0x00C0FF), ('LZ_G', 0x00C0FF), ('LZ_ILDA', 0x00FFC0), ('LZ_LOOK', 0x00C0FF), ('LZ_MV_', 0xFFB000),
           ('LZ_POS', 0xFFB000), ('LZ_ROT', 0xFFB000), ('LZ_ANGLE', 0xFFB000), ('LZ_FLIP', 0xFFB000),
           ('LZ_MACRO', 0xFFB000), ('LZ_VAGUE_', 0xFFB000), ('LZ_FX', 0xFF00FF), ('LZ_TRACE', 0xFF00FF),
           ('LZ_ZOOM', 0xFF00FF), ('LZ_TAILLE', 0x8080FF), ('LZ_MODE', 0xFF8000), ('LZ_FLUX', 0xFF8000)]


def couleur_de(name):
    if name in BTN_DRAPEAU:
        return BTN_DRAPEAU[name]
    base = name.replace('.gpj', '')
    for m in base.split('_'):
        if m in COULEUR_BTN:
            return COULEUR_BTN[m]
    if base.startswith('LZ_COL_') and base[7:] in RGB:
        return COULEUR_BTN[base[7:]]
    return next((c for p, c in FAMILLE if base.startswith(p)), 0x00FF40)


# ---------------------------------------------------------------- ecriture
def write_utf8_bom(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig') as f:
        f.write(text)


def sections(text):
    return [(m[1], m[2]) for m in re.finditer(r'(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)', text)]


def kv(body):
    return dict(re.findall(r'(?m)^(\w[\w ]*?) = ?(.*)$', body))


def write_fiche(nom, canaux):
    t = ['ViewType = VIEW_TYPE_NOTHING', 'ViewPower = VIEW_POWER_LED30W', 'ViewAnglePan = 120', 'ViewAngleTilt = 90',
         'ViewAngleBeam = 16', 'ViewReversePan = FALSE', 'ViewReverseTilt = FALSE', 'ViewReverseDimmer = FALSE',
         'ViewReverseIris = FALSE', 'ViewColor = 65280', '3DViewShape = ', '2DViewImage = ', '']
    for name, _, levels in canaux:
        t.append(f'Channel = {name}')
        if levels:
            t.append(' ' + ' '.join(f'{n},{a},{b}' for n, a, b in levels) + ' ')
        t.append('')
    write_utf8_bom(f'{DST}/fixtures/{nom}.txt', '\n'.join(t) + '\n')


def write_fiches():
    shutil.rmtree(f'{DST}/fixtures', ignore_errors=True)
    for m in sorted(set(MODELES)):
        write_fiche(m, FICHES[m])
    shutil.copy(f'{SRC}/fixtures/{HAZER["model"]}.txt', f'{DST}/fixtures/{HAZER["model"]}.txt')


def write_fixtures():
    groupes = [('a', 'TOUT', lambda i: True), ('b', 'LASERS_PAIRS', lambda i: i % 2 == 0),
               ('c', 'LASERS_IMPAIRS', lambda i: i % 2 == 1), ('d', 'GAUCHE', lambda i: i < N / 2),
               ('e', 'DROITE', lambda i: i >= N / 2)]
    # reglages faits dans l'appli (ex. artnet_ip) : gardes, machine par machine (par id)
    garde = {}
    if os.path.exists(f'{DST}/fixtures.ini'):
        for _, b in sections(open(f'{DST}/fixtures.ini', encoding='utf-8-sig').read()):
            d = kv(b)
            garde[d.get('id')] = [f'{k} = {v}' for k, v in d.items() if k.startswith('artnet')]
    t = ['']
    for i in range(N):
        g = ''.join(k for k, _, f in groupes if f(i))
        t += [f'[Fixture{i + 1}]', f'address = {ADRESSES[i]}', f'name = {NOMS[i]}', f'model = {MODELES[i]}',
              'quantity = 1', f'group = {g}', f'id = {IDS[i]}', 'offset_pan = 0', 'offset_tilt = 0', 'zoom_pan = 0', 'zoom_tilt = 0'] \
            + garde.get(str(IDS[i]), [])
    t += [f'[Fixture{N + 1}]', f'address = {HAZER["adresse"]}', f'name = {HAZER["name"]}', f'model = {HAZER["model"]}',
          'quantity = 1', 'group = ', f'id = {HAZER["id"]}', 'offset_pan = 0', 'offset_tilt = 0', 'zoom_pan = 0',
          'zoom_tilt = 0'] + garde.get(str(HAZER['id']), [])
    write_utf8_bom(f'{DST}/fixtures.ini', '\n'.join(t) + '\n')
    write_utf8_bom(f'{DST}/Editor/groups.ini', '\n[Groups]\n' + ''.join(f'{k} = {n}\n' for k, n, _ in groupes)
                   + '[NotUsedInLC]\n' + ''.join(f'{k} = 0\n' for k, _, _ in groupes))


def write_scenes():
    d = f'{DST}/scenes'
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for name, steps in SCENES.items():
        if name.startswith('HZ_'):   # machine a brouillard seule : canal 0 = fog (puissance), 1 = fan (ventilation)
            h = HAZER
            out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>',
                   f'    <Fixture id="{h["id"]}" name="{h["name"]}" model="{h["model"]}"/>', '  </Fixtures>', '  <Steps>']
            for ms, (e,) in steps:
                out += [f'    <Step length="{max(1, round(ms / 10))}">', f'      <Fixture id="{h["id"]}">',
                        f'        <Channel index="0" name="fog" value="{e["fog"]}"/>',
                        f'        <Channel index="1" name="fan" value="{e["fan"]}"/>', '      </Fixture>', '    </Step>']
            out += ['  </Steps>', '</Scene>', '']
            with open(f'{d}/{name}.scex', 'w', encoding='utf-8') as f:
                f.write('\n'.join(out))
            continue
        out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
        out += [f'    <Fixture id="{IDS[i]}" name="{NOMS[i]}" model="{MODELES[i]}"/>' for i in range(N)]
        out += ['  </Fixtures>', '  <Steps>']
        for ms, etats in steps:
            # Sweetlight v1 : length en CENTIEMES de seconde (mesure 09/12 : length=469 -> 4,69 s)
            out.append(f'    <Step length="{max(1, round(ms / 10))}">')
            for i, e in enumerate(etats):
                m = MODELES[i]
                out.append(f'      <Fixture id="{IDS[i]}">')
                for role, v in sorted(convertir(m, e).items(), key=lambda kv_: INDEX[m][kv_[0]]):
                    val, fade = v if isinstance(v, tuple) else (v, False)
                    k = INDEX[m][role]
                    out.append(f'        <Channel index="{k}" name="{CHANNELS[m][k]}" value="{val}"' + (' fade="1"' if fade else '') + '/>')
                out.append('      </Fixture>')
            out.append('    </Step>')
        out += ['  </Steps>', '</Scene>', '']
        with open(f'{d}/{name}.scex', 'w', encoding='utf-8') as f:
            f.write('\n'.join(out))
    print(f'scenes  {len(SCENES)}')


def gpj(src_name):
    """Mouvement de Generaliste (MV_TOUT_<forme>) -> meme courbe pan/tilt sur les lasers, centree (decalage 0)."""
    text = open(f'{SRC}/Editor/Generator/projects/MV_TOUT_{src_name}.gpj', encoding='utf-8-sig').read()
    out = []
    for s, b in sections(text):
        if s == 'Params':
            out.append(f'[Params]\n{b}')
            for i in range(N):
                out.append(f'[Fixture_{i}]\nID = {IDS[i]}\nName = {NOMS[i]}\nDMX = {ADRESSES[i] - 1}\n'
                           f'Channels = {",".join(CHANNELS[MODELES[i]])}\nReversePan = 0\nReverseTilt = 0\nOffsetPan = 0\n'
                           f'OffsetTilt = 0\nZoomPan = 0\nZoomTilt = 0\nExplodeIndex = 0\n')
        elif s.startswith('Pan/Tilt') or any(s in c for c in CHANNELS.values()):
            out.append(f'[{s}]\n{b}')
    return '\n' + ''.join(out)


def write_live():
    gen = sections(open(f'{SRC}/Live/live.ini', encoding='utf-8-sig').read())
    # page k -> peripherique MIDI Sweetlight du port « SweetLight-P<k>-... » du pont (Clip Stop k = page k)
    with open(f'{HOME}/TheLightingController/param.ini', encoding='utf-8-sig', errors='replace') as f:
        entrees = re.findall(r'(?m)^MIDIINDEVICE(?:#\d+)?\s*=\s*(.+?)\s*$', f.read())
    devs = {int(m[1]): str(k) for k, nom in enumerate(entrees) if (m := re.match(r'SweetLight-P(\d+)-', nom))}
    modele = sections(open(f'{MODELE}/Live/live.ini', encoding='utf-8-sig').read())
    palette = apc_palette()
    pages_out, gpjs = [], set()
    PAGES[0] = ('TABLEAUX', [TABLEAUX[k:k + 8] for k in range(0, 40, 8)])
    PAGES[1] = ('FORMES', [FORMES[k:k + 8] for k in range(0, 40, 8)])
    PAGES[7] = ('PRO', [PRO[k:k + 8] for k in range(0, 40, 8)])
    i = [n for n, _ in PAGES].index('FLASH LIVE')
    PAGES[i] = ('FLASH LIVE', [FLASHP[k:k + 8] for k in range(0, 40, 8)])
    PAGES[8] = ('DRAPEAUX', [DRAPEAUX[k:k + 8] for k in range(0, 40, 8)])
    for p, (pname, lignes) in enumerate(PAGES, 1):
        dev = devs.get(p, '0')
        blocs = []
        for l, ligne in enumerate(lignes, 1):
            assert len(ligne) <= 8, (pname, l, len(ligne))
            for c, name in enumerate(ligne, 1):
                fichier = name if name.endswith('.gpj') else f'{name}.scex'
                if fichier.endswith('.gpj'):
                    gpjs.add(name[len('LZ_MV_'):-4])
                elif name not in SCENES:
                    sys.exit(f'{pname} : scene inconnue {name}')
                note = (5 - l) * 8 + c - 1
                anime = fichier.endswith('.gpj') or len(SCENES[name]) > 1
                title = name.replace('LZ_D_', '').replace('.gpj', '').replace('HZ_', 'FUMEE_').replace('LZ_FL_', '').replace('LZ_T_F_', '').replace('LZ_T_', '').replace('LZ_', '').replace('MV_', '').replace('COL_', '').replace('MODE_', '')
                rgb = couleur_de(name)
                t = (rgb >> 16 & 255, rgb >> 8 & 255, rgb & 255)
                on, off = nearest_led(t, palette), nearest_led(tuple(v // 5 for v in t), palette)
                x = [f'[page{p}_button{len(blocs) + 1}]', f'line = {l}', f'column = {c}', f'name = {fichier}',
                     f'title = {title}', f'color = {rgb}', 'masterspeedfader = 0',
                     f'trigger_midi_device = {dev}', 'trigger_midi_channel = 1', 'trigger_midi_type = 0',
                     f'trigger_midi_note = {note}', 'trigger_midi_control = 0', f'trigger_midiout_device = {dev}',
                     'trigger_midiout_channel = 1', 'trigger_midiout_type = 0', f'trigger_midiout_note = {note}',
                     f'trigger_midiout_data = {on}', f'trigger_midiout_data_off = {off}']
                if anime:
                    x.append('speed_slider = yes')
                if name in FLASH:
                    x.append('flash = yes')
                if pname == 'COULEUR' and name == 'LZ_COL_BLANC':
                    x.append('auto_start = yes')   # couleur de depart (les dessins ne fixent plus la couleur) - a verifier
                blocs.append('\n'.join(x))
        pages_out.append(f'[page{p}]\nname = {pname}\nnb_buttons = {len(blocs)}\n' + '\n'.join(blocs) + '\n')

    nb = len(PAGES)
    live = next(b for s, b in modele if s == 'live')
    live = '\n'.join(ln for ln in live.splitlines() if not ((m := re.match(r'buttonstab(\d+)_', ln)) and int(m[1]) > nb)) + '\n'
    params = re.sub(r'(?m)^ActiveTab = .*$', 'ActiveTab = 0', next(b for s, b in modele if s == 'Params'))
    # pas de fader de type « vitesse » : en v1 il ralentit TOUT le show et reste en bas sans APC40
    # (mesure 09/12 : ~10 % de la vitesse) -> les tableaux tournent a leur tempo (BPM_REF)
    # master fader -> (type, titre, canal, liste de lasers) ; liaison MIDI APC40 dans FADERS_MIDI
    faders = {0: (0, 'Intensite lasers', 'dimmer'), 1: (0, 'Taille (knob 1)', 'pattern size'),
              2: (0, 'Laser 1 (knob 2)', 'dimmer', [0]), 3: (0, 'Laser 2 (knob 3)', 'dimmer', [1]),
              4: (0, 'Lasers 3-4 (knob 4)', 'dimmer', [2, 3]),
              5: (0, 'Hazer puissance', 'HZ:fog'), 6: (0, 'Hazer ventilation', 'HZ:fan'),
              7: (0, 'Vitesse effets (knob 5)', 'built-in dynamic effect speed'), 8: (0, 'Allumage general', 'dimmer')}
    # liaison MIDI de chaque master fader (APC40 mkII, device Sweetlight 7) : (canal, CC)
    # Master = CC14 ; knobs du haut = CC16-23 canal 1 ; faders de piste = CC7 canal 1-8
    FADERS_MIDI = {0: (1, 14), 1: (1, 16), 2: (1, 17), 3: (1, 18), 4: (1, 19), 5: (5, 7), 6: (6, 7), 7: (1, 20), 8: (8, 7)}
    live = re.sub(r'(?m)^fader\d+_midi_(device|channel|type|note|control) = .*\n', '', live)
    live = ''.join(f'fader{k}_midi_device = 7\nfader{k}_midi_channel = {c}\nfader{k}_midi_type = 1\n'
                   f'fader{k}_midi_note = {cc}\nfader{k}_midi_control = 0\n' for k, (c, cc) in FADERS_MIDI.items()) + live
    out_mf = ['[master_faders]']
    for k in range(9):
        typ, cap, ch, *qui = faders.get(k, (0, f'Libre {k + 1}', None))
        ids = [IDS[i] for i in qui[0]] if qui else IDS
        out_mf += [f'type_fader{k} = {typ}', f'caption_fader{k} = {cap}',
                   f'v8_master_fader{k} = ' + ((f'{HAZER["id"]},{ch[3:]}|' if ch.startswith('HZ:')
                                                else ''.join(f'{i},{ch}|' for i in ids)) if ch else '')]
    board = [f'[board]\nnumber = {nb}'] + [f'[board{k}]\nscreen = {k - 1}\npage = {k}' for k in range(1, nb + 1)]
    board += [f'[screen{k}]\ntitle = {PAGES[k][0]}\nwindow = no' for k in range(nb)]
    txt = f'\n[page]\nnumber = {nb}\n\n' + ''.join(pages_out) + '[live]\n' + live + '[Params]\n' + params \
        + '\n'.join(out_mf) + '\n' + '\n'.join(board) + '\n'
    write_utf8_bom(f'{DST}/Live/live.ini', txt)

    d = f'{DST}/Editor/Generator/projects'
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for m in sorted(gpjs):
        write_utf8_bom(f'{d}/LZ_MV_{m}.gpj', gpj(m))
    print(f'pages   {nb}, {sum(p.count("_button") for p in pages_out)} boutons ; mouvements {len(gpjs)}')


def skeleton():
    """1re creation : squelette vide du show `default` + courbes de Generaliste."""
    if os.path.isdir(DST):
        return
    shutil.copytree(f'{V1}/default', DST, ignore=shutil.ignore_patterns(
        '.git', 'scenes', 'projects', 'live.ini*', '*.log', 'fixtures_backup.ini', 'fixtures_midi_inputs.ini', '*.bak*',
        '.DS_Store', 'fixtures'))
    for sub in ('curves', 'curves_pantilt', 'curves_rgbcmy'):
        shutil.copytree(f'{SRC}/Editor/Generator/{sub}', f'{DST}/Editor/Generator/{sub}', dirs_exist_ok=True)
    subprocess.run(['git', 'init', '-q'], cwd=DST, check=True)


def actif(root):
    with open(f'{root}/param.ini', encoding='utf-8-sig', errors='replace') as f:
        m = re.search(r'(?m)^PROJECT\s*=\s*(.+?)\s*$', f.read())
    return m and m[1]


def git_commit(msg):
    subprocess.run(['git', 'add', '-A'], cwd=DST, check=True)
    subprocess.run(['git', 'commit', '-qm', msg], cwd=DST)


def convert_v2():
    shutil.rmtree(f'{DST2}/generator/projects', ignore_errors=True)
    env = dict(os.environ, TLC2_BOARDS=SHOW)
    subprocess.run([sys.executable, f'{TOOLS}/convert_tlc2.py', DST, DST2], check=True)
    subprocess.run([sys.executable, f'{TOOLS}/convert_tlc2_show.py', DST, DST2, DST2], check=True, env=env)


def main():
    if ADRESSES[-1] + len(FICHES[MODELES[-1]]) - 1 > 512:
        sys.exit('CONFIG : adresses hors de l\'univers 1')
    running = subprocess.run(['pgrep', '-fl', 'MacOS/TheLightingController'], capture_output=True, text=True).stdout
    v2_up = 'TheLightingController_II' in running
    v1_up = any('TheLightingController' in l and 'TheLightingController_II' not in l for l in running.splitlines())
    if (v1_up and actif(f'{HOME}/TheLightingController') == SHOW) or (v2_up and actif(f'{HOME}/TheLightingController_II') == SHOW):
        sys.exit(f'Le logiciel est ouvert sur {SHOW} : le fermer d\'abord (il reecrirait ses fichiers en quittant).')
    if subprocess.run([f'{TOOLS}/save_show.sh', 'Sauvegarde avant new_laser.py']).returncode:
        sys.exit('Sauvegarde echouee : abandon.')
    existait = os.path.isdir(DST)
    skeleton()
    if existait:
        git_commit('Avant regeneration (tools/new_laser.py)')
    build_scenes()
    write_fiches()
    write_fixtures()
    write_scenes()
    write_live()
    git_commit(f'{SHOW} genere : {N} lasers ' + ', '.join(f'{MODELES.count(m)} x {m}' for m in sorted(set(MODELES)))
               + ' (tools/new_laser.py)')
    convert_v2()
    print(f'OK : {DST}\n     {DST2}')


if __name__ == '__main__':
    main()
