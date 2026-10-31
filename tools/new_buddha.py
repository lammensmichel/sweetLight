#!/usr/bin/env python3
"""Cree / regenere le show Buddha (v1 ET TheLightingController II) : la structure de Generaliste
(pages, couleurs, mouvements, effets, MIDI APC40, LED, vignettes, faders) pour un rig de lyres
Mini Beam seulement.

Changer le rig : modifier le bloc CONFIG ci-dessous (nombre, adresses) et/ou la fiche
<FICHE> (canaux), puis relancer. Les scenes utilisent les NOMS de canaux (index relus dans la fiche)
et s'adaptent au nombre de lyres (chenillards, vagues, eventails...).
⚠️ Regenere scenes, mouvements et pages de Buddha : une retouche faite dans l'appli est ecrasee
(elle reste dans l'historique git du show v1, commite avant chaque regeneration).

Lit dans Generaliste (jamais modifie) : mouvements .gpj, courbes, LED / couleur / vignette / vitesse
des boutons de meme nom, bindings MIDI.
Usage : python3 tools/new_buddha.py     (refuse si le logiciel tourne deja SUR Buddha)
"""
import math
import os
import random
import re
import shutil
import subprocess
import sys

# ---------------------------------------------------------------- CONFIG (rig)
NB_LYRES = 10
ADRESSE_DEPART = 1      # 1re adresse DMX
PAS_ADRESSE = 12        # adresses entre 2 lyres (= nombre de canaux de la fiche, sauf trou voulu)
FICHE = 'minibeamstpotled'   # modele = <show>/fixtures/<FICHE>.txt
NOM_LYRE = 'minibeamstpotled'
ID_DEPART = 1793000001  # ids du show, stables d'une regeneration a l'autre

# role -> nom du canal dans la fiche (si la nouvelle lyre nomme ses canaux autrement : changer ici)
CANAL = {'pan': 'pan', 'tilt': 'tilt', 'dim': 'dimmer', 'strobe': 'strobe_speed', 'couleur': 'rainbow_color',
         'gobo': 'gobo', 'prisme': 'prism3D', 'auto': 'fonction', 'reset': 'mode'}
# valeurs DMX (calees sur les Mini Beams dans Generaliste) : a revoir si la fiche change
COULEURS = {'BLANC': 1, 'ROUGE': 10, 'ORANGE': 28, 'JAUNE': 31, 'VERT': 41, 'BLEU': 52, 'VIOLET': 71, 'ROSE': 61}
GOBOS = {1: 15, 2: 25, 3: 35, 4: 45, 5: 55, 6: 65, 7: 75}
GOBOS_B = {k: 75 + 10 * k for k in GOBOS}   # 2e plage de la roue (80-149)
GOBO_AUTO = 200
PRISME = {'OFF': 0, 'FERME': 60, 'OUVERT': 140, 'ROTATION': 200}
STROBE = {'LENT': 40, 'MOYEN': 120, 'RAPIDE': 220}
DEFILE = {'LENT': 160, 'MOYEN': 200, 'RAPIDE': 240}   # defilement auto de la roue
PAN_C, TILT_C, TILT_PUBLIC, TILT_BAS, TILT_HAUT = 159, 49, 43, 35, 139
# ---------------------------------------------------------------- fin CONFIG

HOME = os.path.expanduser('~')
TOOLS = os.path.dirname(os.path.abspath(__file__))
V1 = f'{HOME}/TheLightingController/LightShows'
V2 = f'{HOME}/TheLightingController_II/LightShows'
SRC, DST, DST2 = f'{V1}/Generaliste', f'{V1}/Buddha', f'{V2}/Buddha'
SRC_MB = ('1789402939', '1789402940')   # les 2 Mini Beams de Generaliste (modeles de decalage des .gpj)
sys.path.insert(0, TOOLS)
sys.argv = sys.argv[:1]
from convert_tlc2_show import apc_palette, nearest_led  # noqa: E402

N = NB_LYRES
IDS = [ID_DEPART + i for i in range(N)]
NOMS = [NOM_LYRE if i == 0 else f'{NOM_LYRE} #{i + 1}' for i in range(N)]
_fiche = f'{DST}/fixtures/{FICHE}.txt' if os.path.isfile(f'{DST}/fixtures/{FICHE}.txt') else f'{SRC}/fixtures/{FICHE}.txt'
CHANNELS = [ln[len('Channel = '):] for ln in open(_fiche, encoding='utf-8-sig').read().splitlines() if ln.startswith('Channel = ')]
SCENES = {}  # nom -> [(duree_ms, [etat de chaque lyre])], etat = {role: valeur ou (valeur, True) = fondu}


def scene(name, steps):
    SCENES[name] = [(ms, [dict(e(i)) if callable(e) else dict(e) for i in range(N)]) for ms, e in steps]


def fixe(name, etat):
    scene(name, [(500, etat)])


def col(c, d=255):
    return {'dim': d, 'couleur': COULEURS[c], 'gobo': 0}


def spread(a, b, i):
    return round(a + (b - a) * i / (N - 1)) if N > 1 else round((a + b) / 2)


def pairs():
    return [i for i in range(N) if i % 2 == 0], [i for i in range(N) if i % 2]


def dims(allumees, extra=None):
    """Etape : dimmer plein sur les lyres `allumees`, 0 sinon."""
    s = set(allumees)
    return lambda i: {'dim': 255 if i in s else 0, **(extra or {})}


def chase(name, ensembles, ms=140, extra=None):
    scene(name, [(ms, dims(s, extra)) for s in ensembles])


def rng(name):
    return random.Random(name)


def motifs():
    """nom -> liste d'ensembles de lyres allumees, calcules pour N lyres."""
    a, b = pairs()
    seul = [[i] for i in range(N)]
    retour = seul + seul[-2:0:-1]
    moitie = (N + 1) // 2
    centre = [[moitie - 1 - k, N - moitie + k] for k in range(moitie)]
    quart = max(1, N // 4)
    return {
        'CHENILLARD': seul,
        'ALLER_RETOUR': retour,
        'REMPLISSAGE': [list(range(k + 1)) for k in range(N)] + [list(range(k + 1, N)) for k in range(N)],
        'CENTRE_EXT': centre,
        'EXT_CENTRE': centre[::-1],
        'DEUX_PAR_DEUX': [[i, (i + 1) % N] for i in range(0, N, 2)],
        'PAIR_IMPAIR': [a, b],
        'QUARTS': [[i for i in range(N) if (i // quart) % 4 == k] for k in range(4)],
        'TROU_TOURNANT': [[j for j in range(N) if j != i] for i in range(N)],
    }


def vague(name, couleur=None, ms=120, pas=12):
    def etape(k):
        def f(i):
            d = round(127.5 + 127.5 * math.sin(2 * math.pi * (k / pas + i / N)))
            return {'dim': (d, True), **({'couleur': COULEURS[couleur]} if couleur else {})}
        return f
    scene(name, [(ms, etape(k)) for k in range(pas)])


def build_scenes():
    A, B = pairs()
    M = motifs()
    arc = ['ROUGE', 'ORANGE', 'JAUNE', 'VERT', 'BLEU', 'VIOLET', 'ROSE', 'BLANC']

    # --- couleurs
    for c in COULEURS:
        fixe(f'MINIBEAM_COULEUR_{c}', col(c))
        fixe(f'DJ_COL_{c}', col(c))
        fixe(f'CP_TOUT_{c}', col(c))
        scene(f'MB_PAIRES_{c}', [(500, lambda i, c=c: {**col(c), 'dim': 255 if i % 2 == 0 else 0})])
        scene(f'MB_IMPAIRES_{c}', [(500, lambda i, c=c: {**col(c), 'dim': 255 if i % 2 else 0})])
        chase(f'MB_CHASE_{c}', M['CHENILLARD'], 140, {'couleur': COULEURS[c], 'gobo': 0})
    bicolores = [('ROUGE', 'BLEU'), ('ROSE', 'ORANGE'), ('VERT', 'VIOLET'), ('JAUNE', 'BLEU'),
                 ('ROUGE', 'BLANC'), ('BLEU', 'BLANC'), ('ORANGE', 'VIOLET'), ('ROSE', 'BLEU')]
    for a, b in bicolores:
        scene(f'MB_BI_{a}_{b}', [(500, lambda i, a=a, b=b: col(a if i % 2 == 0 else b))])
    for v, n in DEFILE.items():
        fixe(f'CDEF_{v}', {'dim': 255, 'couleur': n})
    fixe('CDEF_STOP', col('BLANC'))
    fixe('KR_NOIR_MINIBEAM', {'dim': 0})
    fixe('MINIBEAM_ARC_EN_CIEL', {'dim': 255, 'couleur': DEFILE['MOYEN'], 'gobo': 0})
    for n, c, d in (('CTC', 'BLANC', 255), ('BLEU_CLAIR', 'BLEU', 255), ('BLEU_MOYEN', 'BLEU', 200),
                    ('MAGENTA', 'ROSE', 255), ('VERT_FONCE', 'VERT', 140)):
        fixe(f'CP_MINIBEAM_{n}', col(c, d))
        fixe(f'CP_TOUT_{n}', col(c, d))
    fixe('ON_TOUT_OR', col('JAUNE'))
    fixe('ON_TOUT_CHAMPAGNE', col('BLANC', 200))
    fixe('ON_TOUT_AMBRE', col('ORANGE'))

    # --- DJ LIVE
    scene('DJ_FX_PULSE', [(260, {'dim': 255}), (260, {'dim': 45})])
    chase('DJ_FX_CHASE', M['CHENILLARD'], 100, {'couleur': COULEURS['ROUGE']})
    police = lambda c1, c2: (lambda i: {'dim': 255, 'couleur': COULEURS[c1 if i % 2 == 0 else c2]})
    scene('DJ_FX_POLICE', [(170, police('ROUGE', 'BLEU')), (170, police('BLEU', 'ROUGE'))])
    scene('DJ_FX_STROBE', [(70, {'dim': 255, 'strobe': STROBE['RAPIDE']}), (70, {'dim': 0, 'strobe': STROBE['RAPIDE']})])
    scene('DJ_FX_ARCENCIEL', [(300, col(c)) for c in arc])
    scene('DJ_FX_FLASH', [(90, {'dim': 255}), (240, {'dim': 0})])
    scene('DJ_FX_BUILD', [(100, dims(range(k + 1), {'couleur': COULEURS['BLANC']})) for k in range(N)])
    chase('DJ_FX_BOUNCE', M['ALLER_RETOUR'], 90, {'couleur': COULEURS['ROUGE']})
    for name, a, b in (('DJ', 'ROUGE', 'BLEU'), ('ROCK', 'ROUGE', 'ROUGE'), ('WARM', 'ORANGE', 'ORANGE'),
                       ('COLD', 'BLEU', 'BLEU'), ('DISCO', 'ROUGE', 'VERT'), ('UV', 'VIOLET', 'VIOLET'),
                       ('NATURE', 'VERT', 'VERT'), ('FESTIVAL', 'ROSE', 'ORANGE')):
        scene(f'DJ_LOOK_{name}', [(500, lambda i, a=a, b=b: col(a if i % 2 == 0 else b))])
    fixe('DJ_HIT_BLANC', col('BLANC'))
    fixe('DJ_HIT_ROUGE', col('ROUGE'))
    fixe('DJ_HIT_BLEU', col('BLEU'))
    fixe('DJ_HIT_BLINDERS', col('BLANC'))
    fixe('DJ_HIT_STROBE', {'dim': 255, 'strobe': STROBE['RAPIDE']})
    fixe('DJ_HIT_PRISME', {'dim': 255, 'couleur': COULEURS['ROUGE'], 'prisme': PRISME['ROTATION']})
    fixe('DJ_HIT_GOBO', {'dim': 255, 'couleur': COULEURS['BLANC'], 'gobo': GOBOS[3], 'prisme': PRISME['ROTATION']})
    # noir = tout ce qui pourrait rester actif sur la lyre aussi (strobe, prisme, gobo)
    noir = {'dim': 0, 'strobe': 0, 'prisme': 0, 'gobo': 0}
    fixe('DJ_HIT_BLACKOUT', noir)

    # --- gobo / prisme
    fixe('MINIBEAM_GOBO_OUVERT', {'dim': 255, 'gobo': 0})
    fixe('MINIBEAM_GOBO_AUTO', {'dim': 255, 'gobo': GOBO_AUTO})
    for k, v in GOBOS.items():
        fixe(f'MINIBEAM_GOBO_GOBO{k}', {'dim': 255, 'gobo': v})
        fixe(f'MB_GOBO_B{k}', {'dim': 255, 'gobo': GOBOS_B[k]})
        scene(f'MB_GOBO_ALT{k}', [(500, lambda i, v=v: {'dim': 255, 'gobo': v if i % 2 == 0 else 0})])
    for n, v in PRISME.items():
        fixe({'OFF': 'PG_MINIBEAM_PRISME_OFF', 'FERME': 'PG_MINIBEAM_PRISME_PULSE_FERME',
              'OUVERT': 'PG_MINIBEAM_PRISME_PULSE_OUVERT', 'ROTATION': 'PG_MINIBEAM_PRISME_ROTATION'}[n],
             {'dim': 255, 'prisme': v})
    # sans dimmer ni couleur : se superposent aux couleurs et aux mouvements
    for name, g, p in (('OUVERT', 0, 0), ('PRISME', 0, 200), ('G3_PRISME', 35, 200), ('G5_PRISME', 55, 200),
                       ('G7_PRISME', 75, 200), ('GOBO3', 35, 0), ('GOBO5', 55, 0)):
        fixe(f'MB_SHOW_{name}', {'gobo': g, 'prisme': p})

    # --- strobe
    for v, n in STROBE.items():
        fixe(f'MINIBEAM_STROBE_{v}', {'dim': 255, 'strobe': n})
        scene(f'MB_STROBE_PAIRES_{v}', [(500, lambda i, n=n: {'dim': 255 if i % 2 == 0 else 0, 'strobe': n})])
        scene(f'MB_STROBE_IMPAIRES_{v}', [(500, lambda i, n=n: {'dim': 255 if i % 2 else 0, 'strobe': n})])
    fixe('MB_STROBE_STOP', {'dim': 255, 'strobe': 0})
    chase('CD_ROTATIF', M['CHENILLARD'], 140)
    chase('CD_CHENILLARD', M['CHENILLARD'], 100)
    chase('CD_ALLER_RETOUR', M['ALLER_RETOUR'], 120)
    chase('CD_REMPLISSAGE', M['REMPLISSAGE'], 90)
    chase('CD_DEUX_PAR_DEUX', M['DEUX_PAR_DEUX'], 160)
    chase('CD_PAIR_IMPAIR', M['PAIR_IMPAIR'], 220)
    chase('CD_QUARTS', M['QUARTS'], 180)
    chase('CD_TROU_TOURNANT', M['TROU_TOURNANT'], 120)
    chase('CD_CENTRE_EXT', M['CENTRE_EXT'], 160)
    r = rng('CD_ALEATOIRE')
    chase('CD_ALEATOIRE', [r.sample(range(N), max(1, N // 3)) for _ in range(24)], 110)
    vague('CD_VAGUE')

    # --- effets (equivalents des effets ADJ / FXT sur les lyres)
    for pfx in ('MBFX_', 'FXT_TOUT_'):
        chase(f'{pfx}CHENILLARD', M['CHENILLARD'], 120)
        chase(f'{pfx}REMPLISSAGE', M['REMPLISSAGE'], 90)
        chase(f'{pfx}ALTERNE', M['PAIR_IMPAIR'], 250)
        vague(f'{pfx}VAGUE')
        r = rng(pfx + 'E')
        scene(f'{pfx}ETOILES', [(120, lambda i, s=set(r.sample(range(N), max(1, N // 5))): {'dim': 255 if i in s else 20})
                                for _ in range(20)])
        r2 = rng(pfx + 'F')
        scene(f'{pfx}FLASH_ALEATOIRE', [(80, dims(r2.sample(range(N), max(1, N // 4)))) for _ in range(24)])
        scene(f'{pfx}RESPIRATION', [(1500, {'dim': (255, True)}), (1500, {'dim': (30, True)})])
        fixe(f'{pfx}BLINDER', col('BLANC'))
        fixe(f'{pfx}NOIR', noir)
        scene(f'{pfx}ARC_EN_CIEL', [(450, col(c)) for c in arc])
        scene(f'{pfx}POLICE', [(170, police('ROUGE', 'BLEU')), (170, police('BLEU', 'ROUGE'))])
        r3 = rng(pfx + 'D')
        scene(f'{pfx}DISCO', [(220, lambda i, cs=[r3.choice(arc) for _ in range(N)]: col(cs[i])) for _ in range(12)])
        r4 = rng(pfx + 'U')
        scene(f'{pfx}FEU', [(110, lambda i, ds=[r4.randint(120, 255) for _ in range(N)]:
                             {'dim': (ds[i], True), 'couleur': COULEURS['ORANGE'], 'gobo': 0}) for _ in range(12)])
    fixe('FXT_TOUT_PLEIN_FEU', col('BLANC'))
    fixe('FXT_TOUT_STROBE', {'dim': 255, 'strobe': STROBE['MOYEN']})
    fixe('FXT_PRISME_TOUT', {'dim': 255, 'prisme': PRISME['ROTATION']})
    fixe('FXT_GOBO_ROTATION_TOUT', {'dim': 255, 'gobo': GOBO_AUTO})
    chase('FXT_CHASE_MINIBEAM', M['CHENILLARD'], 250)
    scene('FX_ALLUMAGE_PROGRESSIF', [(4000, {'dim': 0}), (4000, {'dim': (255, True)})])
    fixe('FX_BLACKOUT', noir)
    fixe('FX_POWER', col('ROUGE'))
    chase('FX_PAIRES_MINIBEAM', M['PAIR_IMPAIR'], 300)
    fixe('MBFX_MULTICOULEUR', lambda i: col(arc[i % len(arc)]))
    for n, c in (('CYAN', 'BLEU'), ('MAGENTA', 'ROSE'), ('AMBRE', 'ORANGE'), ('BLANC_CHAUD', 'JAUNE'),
                 ('BLEU_CIEL', 'BLEU'), ('VERT_POMME', 'VERT'), ('LAVANDE', 'VIOLET')):
        fixe(f'MBFX_{n}', col(c, 200 if n in ('BLANC_CHAUD', 'BLEU_CIEL', 'LAVANDE') else 255))
    fixe('MBFX_STROBE_LENT', {'dim': 255, 'strobe': STROBE['LENT']})
    fixe('MBFX_STROBE_RAPIDE', {'dim': 255, 'strobe': STROBE['RAPIDE']})
    scene('MBFX_CLIGNOTE', [(300, {'dim': 255}), (300, {'dim': 0})])
    chase('MBFX_ALLER_RETOUR', M['ALLER_RETOUR'], 110)
    chase('MBFX_CENTRE_EXT', M['CENTRE_EXT'], 160)
    chase('MBFX_EXT_CENTRE', M['EXT_CENTRE'], 160)
    chase('MBFX_DEUX_PAR_DEUX', M['DEUX_PAR_DEUX'], 160)
    scene('MBFX_CHENILLARD_ARC_EN_CIEL',
          [(120, lambda i, k=k: {**col(arc[k % len(arc)]), 'dim': 255 if i == k % N else 0}) for k in range(N * len(arc))])
    scene('MBFX_ARC_EN_CIEL_DECALE', [(300, lambda i, k=k: col(arc[(i + k) % len(arc)])) for k in range(len(arc))])
    scene('MBFX_FONDU_COULEURS', [(1500, col(c)) for c in arc])
    r5 = rng('MBFX_ALEA')
    scene('MBFX_COULEUR_ALEATOIRE', [(600, col(r5.choice(arc))) for _ in range(16)])

    # --- positions / look complets (machine a machine : eventail, croise)
    for n, p, t in (('CENTRE', PAN_C, TILT_C), ('PUBLIC', PAN_C, TILT_PUBLIC), ('HAUT', PAN_C, TILT_HAUT),
                    ('BAS', PAN_C, TILT_BAS), ('GAUCHE', 111, TILT_C), ('DROITE', 207, TILT_C)):
        fixe(f'POS_{n}', {'pan': p, 'tilt': t})
    eventail = lambda i: {'pan': spread(109, 209, i), 'tilt': 59}
    croise = lambda i: {'pan': spread(201, 117, i), 'tilt': 59}
    scene('POS_EVENTAIL', [(500, eventail)])
    scene('POS_CROISE', [(500, croise)])
    fixe('SHOW_ACCUEIL', {'pan': PAN_C, 'tilt': TILT_HAUT, **col('ORANGE', 153)})
    fixe('SHOW_ANNONCE', {'pan': PAN_C, 'tilt': TILT_C, **col('BLANC')})
    scene('SHOW_DROP', [(500, lambda i: {**croise(i), **col('ROSE' if i % 2 == 0 else 'ORANGE')})])
    fixe('SHOW_FIN', {'pan': PAN_C, 'tilt': TILT_PUBLIC, **col('ORANGE', 204)})
    scene('SHOW_MONTEE', [(500, lambda i: {**eventail(i), **col('BLEU', 217)})])
    fixe('SHOW_SLOW', {'pan': PAN_C, 'tilt': TILT_C, **col('VIOLET', 128)})
    # une lyre a la fois, 2 s chacune : verifier adresses et ordre de cablage
    scene('TEST_PATCH', [(2000, lambda i, k=k: col('BLANC', 255 if i == k else 0)) for k in range(N)] + [(2000, {'dim': 0})])
    fixe('NOIR_TOTAL', noir)
    for n, v in (('AUTO1', 45), ('AUTO2', 75), ('AUTO3', 105), ('SON', 165)):
        fixe(f'MB_{n}', {'dim': 255, 'auto': v})
    fixe('MB_AUTO_STOP', {'auto': 0})


# ---------------------------------------------------------------- pages (5 x 8 pads)
def row(prefix, names):
    return [f'{prefix}{n}' for n in names]


C8 = ['BLANC', 'ROUGE', 'ORANGE', 'JAUNE', 'VERT', 'BLEU', 'VIOLET', 'ROSE']
G8 = [f'GOBO{k}' for k in range(1, 8)]
BI = ['ROUGE_BLEU', 'ROSE_ORANGE', 'VERT_VIOLET', 'JAUNE_BLEU', 'ROUGE_BLANC', 'BLEU_BLANC', 'ORANGE_VIOLET', 'ROSE_BLEU']
MOVES_DJ = ['MV_TOUT_CERCLE', 'MV_TOUT_HUIT', 'MV_TOUT_VAGUE', 'MV_TOUT_COURONNE', 'MV_TOUT_ETOILE', 'MV_TOUT_CARRE1',
            'MV_TOUT_CARRE2', 'MV_TOUT_ETOILE_REV']
PAGES = [  # (nom de page, page Generaliste dont on reprend le peripherique MIDI, lignes)
    ('DJ LIVE', 'DJ LIVE', [
        row('DJ_COL_', C8), [f'{m}.gpj' for m in MOVES_DJ],
        row('DJ_FX_', ['PULSE', 'CHASE', 'POLICE', 'STROBE', 'ARCENCIEL', 'FLASH', 'BUILD', 'BOUNCE']),
        row('DJ_LOOK_', ['DJ', 'ROCK', 'WARM', 'COLD', 'DISCO', 'UV', 'NATURE', 'FESTIVAL']),
        row('DJ_HIT_', ['BLANC', 'ROUGE', 'BLEU', 'BLINDERS', 'STROBE', 'PRISME', 'GOBO', 'BLACKOUT'])]),
    ('COULEUR', 'COULEUR', [
        row('MINIBEAM_COULEUR_', C8), row('MB_PAIRES_', C8), row('MB_IMPAIRES_', C8), row('MB_BI_', BI),
        ['MINIBEAM_ARC_EN_CIEL.gpj', 'CDEF_STOP', 'CDEF_LENT', 'CDEF_MOYEN', 'CDEF_RAPIDE', 'MBFX_MULTICOULEUR',
         'MBFX_FONDU_COULEURS', 'KR_NOIR_MINIBEAM']]),
    ('GOBO', 'GOBO', [
        ['MINIBEAM_GOBO_OUVERT'] + row('MINIBEAM_GOBO_', G8), ['MINIBEAM_GOBO_AUTO'] + row('MB_GOBO_B', range(1, 8)),
        ['MB_SHOW_OUVERT'] + row('MB_GOBO_ALT', range(1, 8)),
        ['PG_MINIBEAM_PRISME_OFF', 'PG_MINIBEAM_PRISME_PULSE_FERME', 'PG_MINIBEAM_PRISME_PULSE_OUVERT',
         'PG_MINIBEAM_PRISME_ROTATION', 'FXT_GOBO_ROTATION_TOUT', 'FXT_PRISME_TOUT', 'DJ_HIT_PRISME', 'DJ_HIT_GOBO'],
        ['MB_SHOW_PRISME', 'MB_SHOW_G3_PRISME', 'MB_SHOW_G5_PRISME', 'MB_SHOW_G7_PRISME', 'MB_SHOW_GOBO3', 'MB_SHOW_GOBO5']]),
    ('MANUEL', 'MANUEL', [
        row('POS_', ['CENTRE', 'PUBLIC', 'HAUT', 'BAS', 'GAUCHE', 'DROITE', 'EVENTAIL', 'CROISE']),
        row('SHOW_', ['ACCUEIL', 'SLOW', 'MONTEE', 'DROP', 'ANNONCE', 'FIN']) + ['TEST_PATCH', 'NOIR_TOTAL'],
        row('ONDE_', ['CERCLE.gpj', 'HUIT.gpj', 'VAGUE.gpj', 'BALAYAGE.gpj', 'BALLYHOO.gpj']),
        row('MB_', ['AUTO1', 'AUTO2', 'AUTO3', 'SON', 'AUTO_STOP'])]),
    ('STROBE', 'STROBE', [
        row('MINIBEAM_STROBE_', STROBE) + ['MB_STROBE_STOP', 'FXT_TOUT_STROBE', 'DJ_HIT_STROBE', 'FXT_TOUT_BLINDER', 'DJ_HIT_BLINDERS'],
        row('MB_STROBE_PAIRES_', STROBE) + row('MB_STROBE_IMPAIRES_', STROBE) + ['FXT_TOUT_FLASH_ALEATOIRE', 'DJ_FX_FLASH'],
        row('CD_', ['ROTATIF', 'ALLER_RETOUR', 'ALEATOIRE', 'CHENILLARD', 'REMPLISSAGE', 'DEUX_PAR_DEUX', 'VAGUE', 'PAIR_IMPAIR']),
        row('CD_', ['QUARTS', 'TROU_TOURNANT', 'CENTRE_EXT'])]),
    ('FX', 'FX', [
        ['FXT_CHASE_MINIBEAM', 'FX_PAIRES_MINIBEAM', 'FX_ALLUMAGE_PROGRESSIF', 'FX_PULSE.gpj', 'FX_BLACKOUT', 'FX_POWER',
         'FXT_TOUT_PLEIN_FEU', 'FXT_TOUT_NOIR'],
        row('FXT_TOUT_', ['STROBE', 'BLINDER', 'FLASH_ALEATOIRE', 'RESPIRATION', 'CHENILLARD', 'REMPLISSAGE', 'ALTERNE', 'VAGUE']),
        row('FXT_TOUT_', ['ETOILES', 'ARC_EN_CIEL', 'POLICE', 'DISCO', 'FEU']) + ['FXT_PRISME_TOUT', 'FXT_GOBO_ROTATION_TOUT'],
        row('MB_CHASE_', C8)]),
    ('MOUVEMENT', 'MOUVEMENT', None),   # meme grille que Generaliste (lue dans son live.ini)
    ('EFFETS', 'ADJ', [
        row('MBFX_', ['MULTICOULEUR', 'CYAN', 'MAGENTA', 'AMBRE', 'BLANC_CHAUD', 'BLEU_CIEL', 'VERT_POMME', 'LAVANDE']),
        row('MBFX_', ['STROBE_LENT', 'STROBE_RAPIDE', 'CLIGNOTE', 'ALTERNE', 'FLASH_ALEATOIRE', 'BLINDER', 'RESPIRATION', 'NOIR']),
        row('MBFX_', ['CHENILLARD', 'ALLER_RETOUR', 'REMPLISSAGE', 'CENTRE_EXT', 'EXT_CENTRE', 'DEUX_PAR_DEUX', 'VAGUE', 'CHENILLARD_ARC_EN_CIEL']),
        row('MBFX_', ['ARC_EN_CIEL', 'ARC_EN_CIEL_DECALE', 'POLICE', 'FEU', 'DISCO', 'ETOILES', 'FONDU_COULEURS', 'COULEUR_ALEATOIRE'])]),
    ('COULEUR+', 'COULEUR+', [
        row('CP_MINIBEAM_', ['CTC', 'BLEU_CLAIR', 'BLEU_MOYEN', 'MAGENTA', 'VERT_FONCE']) + ['ON_TOUT_OR', 'ON_TOUT_CHAMPAGNE', 'ON_TOUT_AMBRE'],
        row('CP_TOUT_', C8),
        row('CP_TOUT_', ['CTC', 'BLEU_CLAIR', 'BLEU_MOYEN', 'MAGENTA', 'VERT_FONCE'])]),
]

COULEUR_RGB = {'BLANC': 0xFFFFFF, 'ROUGE': 0xFF0000, 'ORANGE': 0xFF7F00, 'JAUNE': 0xFFFF00, 'VERT': 0x00FF00,
               'BLEU': 0x0000FF, 'VIOLET': 0x8000FF, 'ROSE': 0xFF0090, 'CYAN': 0x00FFFF, 'MAGENTA': 0xFF00FF,
               'AMBRE': 0xFFB000, 'LAVANDE': 0xB080FF, 'OR': 0xFFC000, 'NOIR': 0x303030, 'BLACKOUT': 0x303030}


def couleur_de(name):
    mots = name.replace('.gpj', '').split('_')
    return next((COULEUR_RGB[m] for m in mots if m in COULEUR_RGB), None)


# ---------------------------------------------------------------- ecriture
def write_utf8_bom(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig') as f:
        f.write(text)


def sections(text):
    return [(m[1], m[2]) for m in re.finditer(r'(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)', text)]


def kv(body):
    return dict(re.findall(r'(?m)^(\w[\w ]*?) = ?(.*)$', body))


def write_fixtures():
    groupes = [('a', 'TOUT', lambda i: True), ('b', 'MINIBEAM_PAIRES', lambda i: i % 2 == 0),
               ('c', 'MINIBEAM_IMPAIRES', lambda i: i % 2 == 1), ('d', 'GAUCHE', lambda i: i < N / 2),
               ('e', 'DROITE', lambda i: i >= N / 2)]
    t = ['']
    for i in range(N):
        g = ''.join(k for k, _, f in groupes if f(i))
        t += [f'[Fixture{i + 1}]', f'address = {ADRESSE_DEPART + i * PAS_ADRESSE}', f'name = {NOMS[i]}', f'model = {FICHE}',
              'quantity = 1', f'group = {g}', f'id = {IDS[i]}', 'offset_pan = 0', 'offset_tilt = 0', 'zoom_pan = 0', 'zoom_tilt = 0']
    write_utf8_bom(f'{DST}/fixtures.ini', '\n'.join(t) + '\n')
    write_utf8_bom(f'{DST}/Editor/groups.ini', '\n[Groups]\n' + ''.join(f'{k} = {n}\n' for k, n, _ in groupes)
                   + '[NotUsedInLC]\n' + ''.join(f'{k} = 0\n' for k, _, _ in groupes))


def write_scenes():
    index = {c: k for k, c in enumerate(CHANNELS)}
    absents = {r for r, c in CANAL.items() if c not in index}
    if absents:
        print(f'  ! roles sans canal dans la fiche (ignores dans les scenes) : {sorted(absents)}')
    d = f'{DST}/scenes'
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for name, steps in SCENES.items():
        out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
        out += [f'    <Fixture id="{IDS[i]}" name="{NOMS[i]}" model="{FICHE}"/>' for i in range(N)]
        out += ['  </Fixtures>', '  <Steps>']
        for ms, etats in steps:
            out.append(f'    <Step length="{ms}">')
            for i, e in enumerate(etats):
                out.append(f'      <Fixture id="{IDS[i]}">')
                for role, v in e.items():
                    if role in absents:
                        continue
                    val, fade = v if isinstance(v, tuple) else (v, False)
                    out.append(f'        <Channel index="{index[CANAL[role]]}" name="{CANAL[role]}" value="{val}"'
                               + (' fade="1"' if fade else '') + '/>')
                out.append('      </Fixture>')
            out.append('    </Step>')
        out += ['  </Steps>', '</Scene>', '']
        with open(f'{d}/{name}.scex', 'w', encoding='utf-8') as f:
            f.write('\n'.join(out))
    print(f'scenes  {len(SCENES)}')


def retarget_gpj(fn):
    """.gpj de Generaliste -> memes courbes, machines = nos lyres (decalages repris des 2 Mini Beams :
    lyres impaires = 1re, paires = 2e, ce qui garde les variantes CROISE)."""
    text = open(f'{SRC}/Editor/Generator/projects/{fn}', encoding='utf-8-sig').read()
    secs = sections(text)
    params = {}
    for s, b in secs:
        if s.startswith('Fixture_'):
            d = kv(b)
            if d.get('ID') in SRC_MB:
                params[SRC_MB.index(d['ID'])] = d
    out = []
    for s, b in secs:
        if s.startswith('Fixture_'):
            continue
        if s == 'Params':
            out.append(f'[Params]\n{b}')
            for i in range(N):
                p = params.get(i % 2) or params.get(0) or {}
                out.append(f'[Fixture_{i}]\nID = {IDS[i]}\nName = {NOMS[i]}\nDMX = {ADRESSE_DEPART + i * PAS_ADRESSE - 1}\n'
                           f'Channels = {",".join(CHANNELS)}\nReversePan = {p.get("ReversePan", "0")}\n'
                           f'ReverseTilt = {p.get("ReverseTilt", "0")}\nOffsetPan = {p.get("OffsetPan", "0")}\n'
                           f'OffsetTilt = {p.get("OffsetTilt", "0")}\nZoomPan = 0\nZoomTilt = 0\nExplodeIndex = 0\n')
        elif not s.startswith('Pan/Tilt') and s not in CHANNELS:
            continue   # canal d'une autre machine
        else:
            out.append(f'[{s}]\n{b}')
    return '\n' + ''.join(out)


def live_grid(sec_src):
    """Boutons de Generaliste : fichier -> attributs ; nom de page -> (peripherique MIDI, grille)."""
    attrs, grilles = {}, {}
    pages = {s: kv(b).get('name') for s, b in sec_src if re.fullmatch(r'page\d+', s)}
    for s, b in sec_src:
        m = re.fullmatch(r'(page\d+)_button\d+', s)
        if m:
            d = kv(b)
            attrs.setdefault(d['name'], d)
            g = grilles.setdefault(pages[m[1]], {'device': None, 'cells': {}})
            g['cells'][(int(d['line']), int(d['column']))] = d['name']
            if d.get('trigger_midi_device') and d.get('trigger_midi_type', '0') == '0':
                g['device'] = g['device'] or d['trigger_midi_device']
    return attrs, grilles


def write_live():
    text = open(f'{SRC}/Live/live.ini', encoding='utf-8-sig').read()
    secs = sections(text)
    attrs, grilles = live_grid(secs)
    palette = apc_palette()
    pages_out, gpjs = [], set()
    for p, (pname, src, lignes) in enumerate(PAGES, 1):
        if lignes is None:
            cells = grilles[src]['cells']
            lignes = [[cells.get((l, c)) for c in range(1, 9)] for l in range(1, 6)]
        dev = grilles[src]['device'] or '0'
        blocs = []
        for l, ligne in enumerate(lignes, 1):
            assert len(ligne) <= 8, (pname, l, len(ligne))
            for c, name in enumerate(ligne, 1):
                if not name:
                    continue
                fichier = name if name.endswith('.gpj') else f'{name}.scex'
                if fichier.endswith('.gpj'):
                    gpjs.add(fichier)
                elif name not in SCENES:
                    sys.exit(f'{pname} : scene inconnue {name}')
                tpl = attrs.get(fichier.replace('MBFX_', 'ADJFX_'), {})
                note = (5 - l) * 8 + c - 1
                anime = fichier.endswith('.gpj') or len(SCENES[name]) > 1
                title = (tpl.get('title') or '').replace('ADJFX_', '') if tpl else name.replace('MB_', '').replace('MBFX_', '')
                color = tpl.get('color') or (str(couleur_de(name)) if couleur_de(name) is not None else '')
                on, off = tpl.get('trigger_midiout_data'), tpl.get('trigger_midiout_data_off')
                if on in (None, '-1'):
                    rgb = int(color or 0xAAAAAA)
                    rgb = (rgb >> 16 & 255, rgb >> 8 & 255, rgb & 255)
                    on, off = nearest_led(rgb, palette), nearest_led(tuple(v // 5 for v in rgb), palette)
                x = [f'[page{p}_button{len(blocs) + 1}]', f'line = {l}', f'column = {c}', f'name = {fichier}', f'title = {title}']
                x += [f'{k} = {tpl[k]}' for k in ('imgpath',) if tpl.get(k)]
                if color:
                    x.append(f'color = {color}')
                x += [f'{k} = {tpl[k]}' for k in ('speed',) if tpl.get(k)]
                build = name == 'DJ_FX_BUILD'
                x.append(f'masterspeedfader = {0 if build or not anime else 1}')
                x += [f'trigger_midi_device = {dev}', 'trigger_midi_channel = 1', 'trigger_midi_type = 0',
                      f'trigger_midi_note = {note}', 'trigger_midi_control = 0', f'trigger_midiout_device = {dev}',
                      'trigger_midiout_channel = 1', 'trigger_midiout_type = 0', f'trigger_midiout_note = {note}',
                      f'trigger_midiout_data = {on}', f'trigger_midiout_data_off = {off}']
                if build:
                    x.append('fader = yes')
                elif anime:
                    x.append('speed_slider = yes')
                if tpl.get('flash'):
                    x.append(f'flash = {tpl["flash"]}')
                blocs.append('\n'.join(x))
        pages_out.append(f'[page{p}]\nname = {pname}\nnb_buttons = {len(blocs)}\n' + '\n'.join(blocs) + '\n')

    nb = len(PAGES)
    live = next(b for s, b in secs if s == 'live')
    live = '\n'.join(ln for ln in live.splitlines() if not ((m := re.match(r'buttonstab(\d+)_', ln)) and int(m[1]) > nb)) + '\n'
    mf = kv(next(b for s, b in secs if s == 'master_faders'))
    out_mf = ['[master_faders]']
    for k in range(9):
        cibles = sorted({e.split(',', 1)[1] for e in mf.get(f'v8_master_fader{k}', '').split('|')
                         if e.split(',')[0] in SRC_MB and ',' in e})
        cap = mf.get(f'caption_fader{k}', '') if cibles else f'Libre {k + 1}'
        out_mf += [f'type_fader{k} = {mf.get(f"type_fader{k}", "0") if cibles else 0}', f'caption_fader{k} = {cap}',
                   f'v8_master_fader{k} = ' + ''.join(f'{i},{c}|' for i in IDS for c in cibles)]
    board = [f'[board]\nnumber = {nb}'] + [f'[board{k}]\nscreen = {k - 1}\npage = {k}' for k in range(1, nb + 1)]
    board += [f'[screen{k}]\ntitle = {PAGES[k][0]}\nwindow = no' for k in range(nb)]
    params = next(b for s, b in secs if s == 'Params')
    params = re.sub(r'(?m)^ActiveTab = .*$', 'ActiveTab = 0', params)
    txt = f'\n[page]\nnumber = {nb}\n\n' + ''.join(pages_out) + '[live]\n' + live + '[Params]\n' + params \
        + '\n'.join(out_mf) + '\n' + '\n'.join(board) + '\n'
    write_utf8_bom(f'{DST}/Live/live.ini', txt)

    d = f'{DST}/Editor/Generator/projects'
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for fn in sorted(gpjs):
        write_utf8_bom(f'{d}/{fn}', retarget_gpj(fn))
    print(f'pages   {nb}, {sum(p.count("_button") for p in pages_out)} boutons ; mouvements {len(gpjs)}')


def skeleton():
    """1re creation : squelette vide du show `default` + courbes de Generaliste."""
    if os.path.isdir(DST):
        return
    shutil.copytree(f'{V1}/default', DST, ignore=shutil.ignore_patterns(
        '.git', 'scenes', 'projects', 'live.ini*', '*.log', 'fixtures_backup.ini', 'fixtures_midi_inputs.ini', '*.bak*', '.DS_Store'))
    for sub in ('curves', 'curves_pantilt', 'curves_rgbcmy'):
        shutil.copytree(f'{SRC}/Editor/Generator/{sub}', f'{DST}/Editor/Generator/{sub}', dirs_exist_ok=True)
    fx = f'{DST}/fixtures'
    shutil.rmtree(fx)
    os.makedirs(fx)
    shutil.copy2(f'{SRC}/fixtures/{FICHE}.txt', fx)
    subprocess.run(['git', 'init', '-q'], cwd=DST, check=True)


def actif(root):
    with open(f'{root}/param.ini', encoding='utf-8-sig', errors='replace') as f:
        m = re.search(r'(?m)^PROJECT\s*=\s*(.+?)\s*$', f.read())
    return m and m[1]


def git_commit(msg):
    subprocess.run(['git', 'add', '-A'], cwd=DST, check=True)
    subprocess.run(['git', 'commit', '-qm', msg], cwd=DST)


def convert_v2():
    d = f'{DST2}/generator/projects'
    shutil.rmtree(d, ignore_errors=True)
    env = dict(os.environ, TLC2_BOARDS='Buddha')
    subprocess.run([sys.executable, f'{TOOLS}/convert_tlc2.py', DST, DST2], check=True)
    subprocess.run([sys.executable, f'{TOOLS}/convert_tlc2_show.py', DST, DST2, DST2], check=True, env=env)


def main():
    if N < 2 or (ADRESSE_DEPART + N * PAS_ADRESSE - 1) > 512 * 3:
        sys.exit('CONFIG : nombre de lyres / adresses invalides')
    running = subprocess.run(['pgrep', '-fl', 'MacOS/TheLightingController'], capture_output=True, text=True).stdout
    v2_up, v1_up = 'TheLightingController_II' in running, any(
        'TheLightingController' in l and 'TheLightingController_II' not in l for l in running.splitlines())
    if (v1_up and actif(f'{HOME}/TheLightingController') == 'Buddha') or (v2_up and actif(f'{HOME}/TheLightingController_II') == 'Buddha'):
        sys.exit('Le logiciel est ouvert sur Buddha : le fermer d\'abord (il reecrirait ses fichiers en quittant).')
    if subprocess.run([f'{TOOLS}/save_show.sh', 'Sauvegarde avant new_buddha.py']).returncode:
        sys.exit('Sauvegarde echouee : abandon.')
    existait = os.path.isdir(DST)
    skeleton()
    if existait:
        git_commit('Avant regeneration (tools/new_buddha.py)')
    build_scenes()
    write_fixtures()
    write_scenes()
    write_live()
    git_commit(f'Show Buddha genere : {N} lyres {FICHE} (tools/new_buddha.py)')
    convert_v2()
    print(f'OK : {DST}\n     {DST2}')


if __name__ == '__main__':
    main()
