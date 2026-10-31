#!/usr/bin/env python3
"""Convertit le contenu d'un show Sweetlight v1 vers TheLightingController II (etape 2).

Prerequis : le patch a deja ete converti par tools/convert_tlc2.py (fixtures.xml + fixtures/*.xml).
Ecrit dans une COPIE du show v2 (defaut Generaliste_conv) pour ne pas toucher aux essais faits
dans l'appli :
  - groupes  <v1>/Editor/groups.ini + fixtures.ini `group`  -> <v2>/groups.xml
  - scenes   <v1>/scenes/*.scex                             -> <v2>/generator/projects/<nom>.xml
  - mouvements <v1>/Editor/Generator/projects/*.gpj          -> idem (<nom>_MV si homonyme d'une scene)
  - pages    <v1>/Live/live.ini (boutons, MIDI, LED, master faders) -> <v2>/boards/projects/Generaliste.xml
    (1 page par onglet v1, 1 tableau de boutons par ligne, tableau MASTERS sur chaque page)
Pas encore : liens boutons <-> fader SPEED (format inconnu).
(Format v2 documente dans CLAUDE.md, releve sur des exemples faits dans l'appli.)

Usage : python3 tools/convert_tlc2_show.py [show_v1] [show_v2_patch] [show_v2_sortie]
"""
import math
import os
import re
import shutil
import sys
from collections import Counter
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr, escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from convert_tlc2 import CH_MAP, read_model_txt, read_patch  # noqa: E402

HOME = os.path.expanduser('~')
SRC = sys.argv[1] if len(sys.argv) > 1 else f'{HOME}/TheLightingController/LightShows/Generaliste'
PATCH = sys.argv[2] if len(sys.argv) > 2 else f'{HOME}/TheLightingController_II/LightShows/Generaliste'
DST = sys.argv[3] if len(sys.argv) > 3 else f'{HOME}/TheLightingController_II/LightShows/Generaliste_conv'

RGB = ('red', 'green', 'blue')
CMY = ('cyan', 'magenta', 'yellow')
PANTILT = ('pan', 'tilt')
# canaux v2 regroupes dans un canal "virtuel" du Generator : nom v2 -> (canal virtuel, Type)
VIRTUAL = {**{c: ('RGB', 3) for c in RGB}, **{c: ('CMY', 4) for c in CMY},
           **{c: ('Pan/Tilt', 2) for c in PANTILT}}


def v2_id(v1_id):
    return int(v1_id) * 1000  # meme regle que convert_tlc2.py


def model_channels(src):
    """modele v1 -> [nom v2 par index de canal] (meme dedoublonnage que convert_tlc2.model_xml)."""
    out = {}
    for fn in os.listdir(f'{src}/fixtures'):
        if not fn.endswith('.txt') or fn.endswith('_backup.txt'):
            continue
        _, channels = read_model_txt(f'{src}/fixtures/{fn}')
        used, names = {}, []
        for name, _levels in channels:
            new = CH_MAP.get(name, (name, 'control'))[0]
            used[new] = used.get(new, 0) + 1
            names.append(new if used[new] == 1 else f'{new}_{used[new]}')
        out[fn[:-4]] = names
    return out


# ---------------------------------------------------------------- groupes
def convert_groups():
    names = {}
    with open(f'{SRC}/Editor/groups.ini', encoding='utf-8-sig') as f:
        for line in f:
            if line.startswith('[') and not line.startswith('[Groups]'):
                break  # [NotUsedInLC] etc.
            if ' = ' in line:
                k, v = line.split(' = ', 1)
                k = k.strip()
                names[k[1].upper() if k.startswith('^') else k] = v.strip()  # ^K s'ecrit K dans fixtures.ini
    members = {k: [] for k in names}
    for p in read_patch(f'{SRC}/fixtures.ini'):
        for letter in p.get('group', ''):
            if letter in members:
                members[letter].append(v2_id(p['id']))
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<Groups>']
    for k, name in names.items():
        out += ['  <Group>', f'    <Name>{escape(name)}</Name>', '    <Fixtures>']
        out += [f'      <Fixture id="{fid}"/>' for fid in members[k]]
        out += ['    </Fixtures>', '  </Group>']
    out += ['</Groups>', '']
    with open(f'{DST}/groups.xml', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print(f'groupes {len(names)} -> {DST}/groups.xml')


# ---------------------------------------------------------------- couleurs -> roue RGB
def wheel_xy(r, g, b):
    """Couleur 0-255 -> position sur la roue du Generator (calage CLAUDE.md : teinte = angle,
    y vers le haut ; rayon/32767 = 1 - luminosite HSL : 0 blanc, 0.5 pur, 1 noir)."""
    # le moteur de TLC II sort le complement de la position (releve sur la sortie DMX le 2026-10-31)
    r, g, b = 1 - r / 255, 1 - g / 255, 1 - b / 255
    mx, mn = max(r, g, b), min(r, g, b)
    light = (mx + mn) / 2
    if mx == mn:
        hue = 0.0
    elif mx == r:
        hue = (60 * (g - b) / (mx - mn)) % 360
    elif mx == g:
        hue = 60 * (b - r) / (mx - mn) + 120
    else:
        hue = 60 * (r - g) / (mx - mn) + 240
    rad = (1 - light) * 32767
    a = math.radians(hue)
    return round(32767 + rad * math.cos(a)), round(32767 + rad * math.sin(a))


# ---------------------------------------------------------------- scenes
def point_attrs(ctype, val, t=None, fade=False):
    """Attributs d'un point. val : int 0-255 (Type 0) ou tuple (Type 2/3/4)."""
    tr = 'line' if fade else 'point'
    if ctype == 0:
        x, y = (t if t is not None else 0), val * 257  # y = DMX * 257 (releve sur la sortie DMX)
    elif ctype == 2:
        x, y = val[0] * 257, val[1] * 257
        tr = 'curve' if fade else 'point'
    else:
        c = val if ctype == 3 else tuple(255 - v for v in val)  # CMY -> RGB
        x, y = wheel_xy(*c)
        tr = 'curve' if fade else 'point'
    return tr, x, y


def convert_scene(path, chan_names):
    root = ET.parse(path).getroot()
    fixtures = [(f.get('id'), f.get('model')) for f in root.find('Fixtures')]
    model_of = dict(fixtures)
    steps = [(int(s.get('length', '500')), s) for s in root.find('Steps')]
    total = sum(l for l, _ in steps) or 500

    # etat courant par machine : canal v2 -> (valeur, fade) ; les composantes RGB/CMY/pan-tilt
    # sont tenues a part puis regroupees en tuple
    state = {fid: {} for fid, _ in fixtures}
    timeline = []  # [(t, {fid: {canal: (val, fade)}})]
    t = 0
    for length, step in steps:
        for fx in step.findall('Fixture'):
            fid = fx.get('id')
            names = chan_names.get(model_of.get(fid, ''), [])
            for ch in fx.findall('Channel'):
                idx = int(ch.get('index'))
                name = names[idx] if idx < len(names) else ch.get('name')
                if name.endswith('_fine'):
                    continue
                state.setdefault(fid, {})[name] = (int(ch.get('value')), ch.get('fade') == '1')
        snap = {}
        for fid, chans in state.items():
            d, virt = {}, {}
            for name, (val, fade) in chans.items():
                if name in VIRTUAL:
                    virt.setdefault(VIRTUAL[name][0], {})[name] = (val, fade)
                else:
                    d[name] = (val, fade)
            for vname, comps in virt.items():
                keys = RGB if vname == 'RGB' else CMY if vname == 'CMY' else PANTILT
                d[vname] = (tuple(comps.get(k, (0, False))[0] for k in keys),
                            any(f for _, f in comps.values()))
            snap[fid] = d
        timeline.append((round(t * 65535 / total), snap))
        t += length

    ctypes = {}
    for _, snap in timeline:
        for d in snap.values():
            for name in d:
                ctypes[name] = next((ty for v, ty in VIRTUAL.values() if v == name), 0)

    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<Generator>', '  <Params>',
           f'    <Duration>{total}</Duration>', '  </Params>', '  <Fixtures>']
    for fid, _ in fixtures:
        out += ['    <Fixture>', f'      <Id>{v2_id(fid)}</Id>',
                '      <ReversePan>FALSE</ReversePan>', '      <ReverseTilt>FALSE</ReverseTilt>',
                '    </Fixture>']
    out += ['  </Fixtures>', '  <Channels>']
    for name, ctype in ctypes.items():
        out += [f'    <Channel name={quoteattr(name)}>', '      <Selected>TRUE</Selected>',
                f'      <Type>{ctype}</Type>', '      <Shift>0</Shift>', '      <SubGroups>0</SubGroups>',
                '      <LastEqFirst>FALSE</LastEqFirst>', '      <Points>']
        pts = list(timeline)
        if ctype == 0:  # comme les courbes par defaut de l'appli : un point final en 65535
            pts.append((65535, timeline[-1][1]))
        for tp, snap in pts:
            vals = {fid: d[name] for fid, d in snap.items() if name in d}
            if not vals:
                continue
            base = Counter(v for v, _ in vals.values()).most_common(1)[0][0]
            fade = any(f for v, f in vals.values() if v == base) and tp != 65535
            tr, x, y = point_attrs(ctype, base, tp, fade)
            out.append(f'        <Point disabled="FALSE" time="{tp}" transition="{tr}" value="0" x="{x}" y="{y}"/>')
            for fid, (v, f) in vals.items():
                if v != base:
                    tr, x, y = point_attrs(ctype, v, tp, f and tp != 65535)
                    out.append(f'        <FixturePoint disabled="FALSE" id="{v2_id(fid)}" transition="{tr}"'
                               f' value="0" x="{x}" y="{y}"/>')
        out += ['      </Points>', '    </Channel>']
    out += ['  </Channels>', '</Generator>', '']
    return '\n'.join(out)


def convert_scenes():
    chan_names = model_channels(SRC)
    n = 0
    for fn in sorted(os.listdir(f'{SRC}/scenes')):
        if not fn.endswith('.scex'):
            continue
        xml = convert_scene(f'{SRC}/scenes/{fn}', chan_names)
        with open(f'{DST}/generator/projects/{fn[:-5]}.xml', 'w', encoding='utf-8') as f:
            f.write(xml)
        n += 1
    print(f'scenes  {n} -> {DST}/generator/projects/')


# ---------------------------------------------------------------- generateurs .gpj (mouvements)
GPJ_TRANSITION = {'0': 'point', '1': 'line', '2': 'curve'}  # v1 : 0 snap, 1 droite (carre), 2 courbe (cercle)
GPJ_MS_PER_SEGMENT = 10  # v1 applique Duration PAR SEGMENT (cf. generate_page.py) ; total = Duration*10ms*nb points


def parse_ini_sections(text):
    out = []
    for sec, body in re.findall(r'^\[([^\]]+)\]\n(.*?)(?=^\[|\Z)', text, re.M | re.S):
        d = {}
        for line in body.splitlines():
            if ' = ' in line:
                k, v = line.split(' = ', 1)
                d[k.strip()] = v.strip()
        out.append((sec, d))
    return out


def gpj_points(d):
    pts = []
    i = 0
    while f'Point_{i}' in d:
        x, y = d[f'Point_{i}'].split(',')
        pts.append((int(x), int(y)))
        i += 1
    return pts


def clamp(v):
    return max(0, min(65535, v))


def convert_gpj(path):
    secs = parse_ini_sections(open(path, encoding='utf-8-sig').read())
    fixtures = [d for s, d in secs if s.startswith('Fixture_')]
    chans = [(s, d) for s, d in secs if not s.startswith('Fixture_') and s != 'Params'
             and d.get('Selected') == '1']
    durations = []
    out_ch = []
    rgb = {}
    for sec, d in chans:
        pts = gpj_points(d)
        if not pts:
            continue
        tr = GPJ_TRANSITION.get(d.get('Transition', '0'), 'line')
        shift = round(float(d.get('Shift', '0') or 0))
        durations.append(int(d.get('Duration', '50')) * GPJ_MS_PER_SEGMENT * len(pts))
        if sec.startswith('Pan/Tilt'):
            lines = []
            for i, (x, y) in enumerate(pts):
                t = round(i * 65536 / len(pts))
                lines.append(f'        <Point disabled="FALSE" time="{t}" transition="{tr}" value="0" x="{x}" y="{y}"/>')
                for fx in fixtures:  # decalage propre a chaque machine (OffsetPan/Tilt v1)
                    op, ot = int(fx.get('OffsetPan', '0')), int(fx.get('OffsetTilt', '0'))
                    if op or ot:
                        fy = clamp(y + ot)
                        if 'minibeam' in fx.get('Name', '') and len(pts) > 1:  # eclairaient le plafond : centre et amplitude reduits
                            fy = max(0, round(4626 + (fy - 9768) * .5))
                        lines.append(f'        <FixturePoint disabled="FALSE" id="{v2_id(fx["ID"])}" transition="{tr}"'
                                     f' value="0" x="{clamp(x + op)}" y="{fy}"/>')
            out_ch.append(('Pan/Tilt', 2, shift, lines))
        elif sec in RGB:
            rgb[sec] = (pts, tr, shift)
        else:
            name = CH_MAP.get(sec, (sec, ''))[0]
            lines = [f'        <Point disabled="FALSE" time="{x}" transition="{tr}" value="0" x="{x}" y="{65535 - y}"/>'
                     for x, y in pts]
            out_ch.append((name, 0, shift, lines))
    if rgb:  # courbes rouge/vert/bleu v1 -> un seul canal RGB (roue), echantillonne aux temps des points
        times = sorted({x for pts, _, _ in rgb.values() for x, _ in pts})

        def level(pts, t):
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                if x0 <= t <= x1:
                    y = y0 if x1 == x0 else y0 + (y1 - y0) * (t - x0) / (x1 - x0)
                    return round((65535 - y) / 257)
            return round((65535 - pts[-1][1]) / 257)
        tr = next(iter(rgb.values()))[1]
        lines = []
        for t in times:
            c = [level(rgb[k][0], t) if k in rgb else 0 for k in RGB]
            x, y = wheel_xy(*c)
            lines.append(f'        <Point disabled="FALSE" time="{t}" transition="curve" value="0" x="{x}" y="{y}"/>')
        out_ch.append(('RGB', 3, next(iter(rgb.values()))[2], lines))

    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<Generator>', '  <Params>',
           f'    <Duration>{max(durations) if durations else 5000}</Duration>', '  </Params>', '  <Fixtures>']
    for fx in fixtures:
        out += ['    <Fixture>', f'      <Id>{v2_id(fx["ID"])}</Id>',
                f'      <ReversePan>{"TRUE" if fx.get("ReversePan") == "1" else "FALSE"}</ReversePan>',
                f'      <ReverseTilt>{"TRUE" if fx.get("ReverseTilt") == "1" else "FALSE"}</ReverseTilt>',
                '    </Fixture>']
    out += ['  </Fixtures>', '  <Channels>']
    for name, ctype, shift, lines in out_ch:
        out += [f'    <Channel name={quoteattr(name)}>', '      <Selected>TRUE</Selected>',
                f'      <Type>{ctype}</Type>', f'      <Shift>{shift}</Shift>', '      <SubGroups>0</SubGroups>',
                '      <LastEqFirst>FALSE</LastEqFirst>', '      <Points>', *lines, '      </Points>', '    </Channel>']
    out += ['  </Channels>', '</Generator>', '']
    return '\n'.join(out)


def project_names():
    """fichier v1 (bouton live.ini) -> nom du projet Generator v2 (les .gpj homonymes d'une scene : suffixe _MV)."""
    scenes = {fn[:-5] for fn in os.listdir(f'{SRC}/scenes') if fn.endswith('.scex')}
    names = {f'{s}.scex': s for s in scenes}
    for fn in os.listdir(f'{SRC}/Editor/Generator/projects'):
        if fn.endswith('.gpj'):
            stem = fn[:-4]
            names[fn] = f'{stem}_MV' if stem in scenes else stem
    return names


def convert_gpjs(names):
    d = f'{SRC}/Editor/Generator/projects'
    n = 0
    for fn in sorted(os.listdir(d)):
        if fn.endswith('.gpj'):
            with open(f'{DST}/generator/projects/{names[fn]}.xml', 'w', encoding='utf-8') as f:
                f.write(convert_gpj(f'{d}/{fn}'))
            n += 1
    print(f'mouvements {n} .gpj -> {DST}/generator/projects/')


# ---------------------------------------------------------------- pages live.ini -> Boards
BOARDS_PROJECT = os.environ.get('TLC2_BOARDS', 'Generaliste')
_next_id = [1793200000000]


def new_id():
    _next_id[0] += 1
    return _next_id[0]


# Par defaut tout le MIDI sur un seul peripherique (APC40 = device 0, SANS le pont) : TLC II plante
# (midiInCallback / initMidi) avec les 11 entrees du pont v1. TLC2_MIDI_DIRECT=0 = numeros v1 (pont).
MIDI_DIRECT = os.environ.get('TLC2_MIDI_DIRECT', '1') == '1'


def dev_of(dev):
    return 0 if MIDI_DIRECT else int(dev)


def midi_trigger(dev, ch, mtype, note):
    """Entree MIDI v1 -> lignes <MidiTrigger> v2. control="0" (type « default ») sur note on ET note off :
    corrige a la main dans l'appli et valide sur l'APC40 (le Learn met 1/3, et 3 eteint le bouton au
    relachement du pad)."""
    dev, ch = dev_of(dev), int(ch) - 1
    if str(mtype) == '1':
        return [f'<MidiTrigger channel="{ch}" command="11" control="0" data1="{note}" device="{dev}"/>']
    return [f'<MidiTrigger channel="{ch}" command="8" control="0" data1="{note}" device="{dev}"/>',
            f'<MidiTrigger channel="{ch}" command="9" control="0" data1="{note}" device="{dev}"/>']


def midi_out(dev, ch, mtype, note, on, off):
    cmd = 11 if str(mtype) == '1' else 9
    if (str(on), str(off)) == ('21', '23'):  # repos vert : 23 presque eteint, 22 aussi visible que les autres couleurs
        off = '22'
    return f'<MidiOut channel="{int(ch) - 1}" command="{cmd}" data1="{note}" data2Off="{off}" data2On="{on}" device="{dev_of(dev)}"/>'


def button_item(b, names, page_idx):
    """page_idx : rang de l'onglet (0 = 1er). En mode direct, la LED part sur le port virtuel de
    apc40_bridge/bridge.py (mode v2) avec CANAL = page (il n'affiche sur l'APC40 que la page active)."""
    proj = names.get(b['name'])
    if proj is None:
        print(f'  ! bouton {b.get("title")} : fichier {b["name"]} inconnu, ignore')
        return []
    x = [f'<Item id="{new_id()}" name={quoteattr(b.get("title") or proj)}>']  # titre vide en v1 (cache par l image)
    if b.get('color'):
        c = int(b['color'])
        x.append(f'  <Color>#{c >> 16 & 255:02x}{c >> 8 & 255:02x}{c & 255:02x}</Color>')
    else:
        x.append('  <Color>#aaaaaa</Color>')
    if b.get('imgpath'):
        x.append(f'  <Image>{escape(b["imgpath"])}</Image>')
    if 'trigger_midi_note' in b:
        # pads : canal = page (bridge.py mode v2), car TLC II declenche la note sur toutes les pages
        grid = MIDI_DIRECT and str(b.get('trigger_midi_type', '0')) != '1' and int(b['trigger_midi_note']) < 40
        x += ['  ' + m for m in midi_trigger(b['trigger_midi_device'], page_idx + 1 if grid else b['trigger_midi_channel'],
                                             b.get('trigger_midi_type', '0'), b['trigger_midi_note'])]
    if 'trigger_midiout_note' in b:
        x.append('  ' + midi_out(b['trigger_midiout_device'],
                                 page_idx + 1 if MIDI_DIRECT else b['trigger_midiout_channel'],
                                 b.get('trigger_midiout_type', '0'), b['trigger_midiout_note'],
                                 b.get('trigger_midiout_data', '-1'), b.get('trigger_midiout_data_off', '-1')))
    x += ['  <Type>GENERATOR</Type>', f'  <Path>{escape(proj)}</Path>']
    if b.get('flash') == 'yes':
        x.append('  <Flash>TRUE</Flash>')
    if b.get('fade_in') == 'yes':
        x.append('  <FadeIn>TRUE</FadeIn>')
    if b.get('fader') == 'yes':
        x.append('  <FaderSlider>1</FaderSlider>')
    if b.get('speed_slider') == 'yes':
        x.append('  <SpeedSlider>1</SpeedSlider>')
    x.append('</Item>')
    return x


GRID_LINES, GRID_COLS = 5, 8  # grille de pads de l'APC40 mkII
# Pages v1 trop hautes (TLC II tasse tout dans la hauteur de l'ecran) : decoupees en pages de 5 rangees.
# nom v1 -> [(nom de page, 1re ligne v1, derniere ligne v1, note du bouton de page ou None = celui de v1)]
# Notes 83/84 = boutons Scene Launch 2/3 de l'APC40 (82 = BAD BOY en v1).
SPLIT = {'BAD BOY': [('BAD BOY', 1, 5, None), ('BB COULEURS', 6, 10, 83), ('BB EFFETS', 11, 16, 84)]}


def apc_palette():
    """Palette velocity -> RGB des pads APC40 mkII, reprise de apc40_bridge/bridge.py (APC_PALETTE)."""
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'apc40_bridge', 'bridge.py'),
               encoding='utf-8').read()
    block = src[src.index('APC_PALETTE = ['):]
    block = block[:block.index(']\n')]
    return [tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) for h in re.findall(r'\("([0-9A-Fa-f]{6})"', block)]


def nearest_led(rgb, palette):
    return min(range(1, len(palette)), key=lambda i: sum((a - b) ** 2 for a, b in zip(palette[i], rgb)))


def led_from_color(b, palette):
    """(allume, eteint) pour un bouton sans LED en v1 : couleur du bouton, eteint = la meme en sombre."""
    c = int(b.get('color') or 0xAAAAAA)
    rgb = (c >> 16 & 255, c >> 8 & 255, c & 255)
    return str(nearest_led(rgb, palette)), str(nearest_led(tuple(v // 5 for v in rgb), palette))
# Cases vides de la grille v1 remplies avec des scenes existantes (sinon trous sur l'APC40) :
# page -> {(ligne, colonne): scene}. LED = celles du voisin de gauche, note MIDI = position du pad.
FILL = {
    'GOBO': {(5, 2): 'MB_SHOW_OUVERT', (5, 3): 'MB_SHOW_GOBO3', (5, 4): 'MB_SHOW_GOBO5',
             (5, 5): 'MB_SHOW_PRISME', (5, 6): 'MB_SHOW_G3_PRISME', (5, 7): 'MB_SHOW_G5_PRISME',
             (5, 8): 'MB_SHOW_G7_PRISME'},
    'STROBE': {(2, 6): 'ADJFX_FLASH_ALEATOIRE', (3, 6): 'FXT_TOUT_FLASH_ALEATOIRE',
               (4, 6): 'BB_STROBE_ALEATOIRE', (5, 6): 'BB_FLASH_BLANC',
               (1, 7): 'BB_STROBE_LENT', (2, 7): 'BB_STROBE_MOYEN', (3, 7): 'BB_STROBE_RAPIDE',
               (4, 7): 'ADJFX_STROBE_LENT', (5, 7): 'ADJFX_STROBE_RAPIDE',
               (1, 8): 'FXT_TOUT_STROBE', (2, 8): 'DJ_HIT_STROBE', (3, 8): 'FXT_TOUT_BLINDER',
               (4, 8): 'DJ_HIT_BLINDERS', (5, 8): 'ADJFX_BLINDER'},
    'MANUEL': {(2, 4): 'TEST_PATCH', (4, 4): 'KR_CENTRE', (5, 4): 'MINIBEAM_ARC_EN_CIEL',
               (5, 8): 'FX_HAZER_STOP'},
}


def is_animated(b):
    """Bouton dont la vitesse se regle (mouvement .gpj, effet suivant le fader Vitesse, curseur Speed)."""
    return b['name'].endswith('.gpj') or b.get('masterspeedfader') == '1' or b.get('speed_slider') == 'yes'


def reflow_animated_first(rows, palette=None):
    """Grille des pads (5 x 8) : boutons animes d'abord (rangees du haut), puis les autres, ordre de
    lecture conserve ; note MIDI recalculee d'apres la nouvelle case. Hors grille (colonne 9, rangees
    6+) : inchange (pas de pad)."""
    cells = [(l, c) for l in range(1, GRID_LINES + 1) for c in range(1, GRID_COLS + 1)]
    btns = [rows.get(l, {}).get(c) for l, c in cells]
    order = [b for b in btns if b and is_animated(b)] + [b for b in btns if b and not is_animated(b)]
    for l, c in cells:
        rows.setdefault(l, {}).pop(c, None)
    for (l, c), b in zip(cells, order):
        note = str((GRID_LINES - l) * 8 + c - 1)
        b = dict(b, line=str(l), column=str(c))
        if 'trigger_midi_note' not in b and palette:  # bouton sans pad en v1 (page decoupee)
            on, off = led_from_color(b, palette)
            b.update({'trigger_midi_device': '0', 'trigger_midi_channel': '1', 'trigger_midi_type': '0',
                      'trigger_midi_note': note,
                      'trigger_midiout_device': '0', 'trigger_midiout_channel': '1',
                      'trigger_midiout_type': '0', 'trigger_midiout_data': on, 'trigger_midiout_data_off': off})
        if b.get('trigger_midi_type', '0') != '1':  # pad (note) ; un CC de fader garde son numero
            if 'trigger_midi_note' in b:
                b['trigger_midi_note'] = note
            if 'trigger_midiout_note' in b or 'trigger_midi_note' in b:
                b['trigger_midiout_note'] = note
        rows[l][c] = b


def fill_button(scene, line, col, neighbour):
    """Bouton v1 synthetique (meme format que live.ini) pour une case de FILL."""
    note = (GRID_LINES - line) * 8 + col - 1
    b = {'name': f'{scene}.scex', 'title': scene, 'line': str(line), 'column': str(col),
         'trigger_midi_device': '0', 'trigger_midi_channel': '1', 'trigger_midi_type': '0',
         'trigger_midi_note': str(note), 'trigger_midiout_device': '0', 'trigger_midiout_channel': '1',
         'trigger_midiout_type': '0', 'trigger_midiout_note': str(note),
         'trigger_midiout_data': (neighbour or {}).get('trigger_midiout_data', '1'),
         'trigger_midiout_data_off': (neighbour or {}).get('trigger_midiout_data_off', '0')}
    for k in ('color',):  # pas speed_slider : la case remplie n'est pas forcement animee
        if neighbour and k in neighbour:
            b[k] = neighbour[k]
    return b
EMPTY_PROJECT = '_VIDE'       # projet Generator sans machine ni canal : case vide (ne fait rien)


def empty_item():
    return [f'<Item id="{new_id()}" name=" ">', '  <Color>#3a3a3a</Color>', '  <Type>GENERATOR</Type>',
            f'  <Path>{EMPTY_PROJECT}</Path>', '</Item>']


def write_empty_project():
    with open(f'{DST}/generator/projects/{EMPTY_PROJECT}.xml', 'w', encoding='utf-8') as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<Generator>\n  <Params>\n    <Duration>500</Duration>\n'
                '  </Params>\n  <Fixtures/>\n  <Channels/>\n</Generator>\n')


def master_faders_board(live, mf):
    """[master_faders] + faderN_midi_* v1 -> un tableau de faders v2."""
    x = ['<Board fadeInTime="0" fadeOutTime="0" maxItemsInLine="10" name="MASTERS" type="faders">']
    n = int(live.get('master_faders', '0'))
    for i in range(n + 1):
        if f'caption_fader{i}' not in mf:
            continue
        speed = mf.get(f'type_fader{i}') == '1'
        x.append(f'  <Item id="{new_id()}" name={quoteattr(mf[f"caption_fader{i}"])}>')
        x.append(f'    <Color>{"#944d9a" if speed else "#888888"}</Color>')
        if f'fader{i}_midi_note' in live:
            x += ['    ' + m for m in midi_trigger(live[f'fader{i}_midi_device'], live[f'fader{i}_midi_channel'],
                                                   '1', live[f'fader{i}_midi_note'])]
        if speed:  # NB : en v2 un fader SPEED n'agit que sur ses boutons lies (format inconnu, a lier dans l'appli)
            x += ['    <Type>SPEED</Type>', '    <Control>SLIDER</Control>', '    <Value>0</Value>',
                  '    <From>-400</From>', '    <To>400</To>']
        else:
            x += ['    <Type>DIMMER</Type>', '    <Control>SLIDER</Control>', '    <Value>0</Value>',
                  '    <From>-100</From>', '    <To>0</To>']
            for pair in filter(None, mf.get(f'v8_master_fader{i}', '').split('|')):
                fid, ch = pair.split(',', 1)
                v2ch = CH_MAP.get(ch, (ch, ''))[0]
                if v2ch in ('color_wheel', 'color_presets_rainbow'):  # un fader DIMMER multiplie la valeur :
                    continue                                          # sur une roue, il fausse la couleur
                x.append(f'    <FixtureChannel channelName={quoteattr(v2ch)} fixtureId="{v2_id(fid)}"/>')
        x.append('  </Item>')
    x.append('</Board>')
    return x


def convert_live(names):
    secs = dict(parse_ini_sections(open(f'{SRC}/Live/live.ini', encoding='utf-8-sig').read()))
    live, mf = secs.get('live', {}), secs.get('master_faders', {})
    # ordre des onglets : [boardK] screen=s page=p
    order = sorted((int(d['screen']), int(d['page'])) for s, d in secs.items()
                   if re.fullmatch(r'board\d+', s) and 'page' in d)
    pages = [p for _, p in order] or list(range(1, int(secs['page']['number']) + 1))
    # bascule d'onglet (buttonstabK v1 = K-ieme onglet) -> <Item id="boardsPage|K"> (releve dans l'appli :
    # note on + note off, control=0). Les Clip Stop APC40 = meme note 52, le CANAL change.
    items = []
    for k in range(1, len(pages) + 1):
        if f'buttonstab{k}_midi_note' not in live:
            continue
        g = lambda key, d='-1': live.get(f'buttonstab{k}_{key}', d)  # noqa: E731
        dev, ch, note = dev_of(g('midi_device')), int(g('midi_channel')) - 1, g('midi_note')
        on, off = g('midiout_data'), g('midiout_data_off')
        if on == '-1':  # LED jamais apprise en v1 : allume/eteint comme les autres onglets
            on, off = '1', '0'
        items += [f'    <Item id="boardsPage|{k}">',
                  f'      <MidiTrigger channel="{ch}" command="9" control="0" data1="{note}" device="{dev}"/>',
                  f'      <MidiTrigger channel="{ch}" command="8" control="0" data1="{note}" device="{dev}"/>',
                  *([] if MIDI_DIRECT else  # LED des boutons de page : peintes par bridge.py (mode v2)
                    [f'      <MidiOut channel="{ch}" command="9" data1="{note}" data2Off="{off}" data2On="{on}" device="{dev}"/>']),
                  '    </Item>']
    # pages finales : (nom, boutons, n° de tab v1) ; les pages issues d'un decoupage (SPLIT) sont
    # ajoutees a la fin (les onglets v1 gardent leur rang = leur bouton de page / canal LED)
    specs, extra = [], []
    for p in pages:
        pname = secs.get(f'page{p}', {}).get('name', f'Page {p}')
        buttons = [d for s, d in secs.items() if re.fullmatch(rf'page{p}_button\d+', s)]
        for sname, first, last, note in SPLIT.get(pname, [(pname, 1, 10 ** 6, None)]):
            part = [dict(b, line=str(int(b['line']) - first + 1)) for b in buttons
                    if first <= int(b['line']) <= last]
            (specs if note is None else extra).append((sname, part, note))
    specs += extra
    for k, (sname, _, note) in enumerate(specs, 1):
        if note is not None:  # nouveau bouton de page (Scene Launch APC40, canal 1)
            items += [f'    <Item id="boardsPage|{k}">',
                      f'      <MidiTrigger channel="0" command="9" control="0" data1="{note}" device="0"/>',
                      f'      <MidiTrigger channel="0" command="8" control="0" data1="{note}" device="0"/>',
                      '    </Item>']
    palette = apc_palette()
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<Boards>', '  <Items>', *items, '  </Items>', '  <Pages>']
    nb = 0
    for page_idx, (pname, buttons, _) in enumerate(specs):
        lines = {}
        for b in buttons:
            lines.setdefault(int(b['line']), []).append(b)
        out.append(f'    <Page maxBoardsInLine="1" name={quoteattr(pname)}>')
        # 1 tableau par ligne v1 ; maxItemsInLine = boutons PAR COLONNE (1 => rangee horizontale).
        # Cases sans bouton = bouton VIDE (sinon TLC II tasse la rangee et les boutons ne sont plus
        # en face de leur pad APC40) ; au moins les 5 rangees x 8 colonnes de la grille.
        last_line = max([GRID_LINES, *lines])
        fill = FILL.get(pname, {})
        rows = {}
        for ln in range(1, last_line + 1):
            row = rows[ln] = {}
            for b in sorted(lines.get(ln, []), key=lambda b: b['title'] in {s for s in fill.values()}):
                row.setdefault(int(b['column']), b)  # 2 boutons sur la meme case : FILL replace l'autre
            for (fl, fc), scene in fill.items():
                if fl == ln and fc not in row and f'{scene}.scex' in names:  # scene absente de ce show : case vide
                    left = row.get(fc - 1) or next((row[c] for c in sorted(row, reverse=True) if c < fc), None)
                    row[fc] = fill_button(scene, fl, fc, left)
        reflow_animated_first(rows, palette)
        for ln in range(1, last_line + 1):
            row = rows[ln]
            out.append(f'      <Board fadeInTime="0" fadeOutTime="0" maxItemsInLine="1" name="{escape(pname)} L{ln}" type="buttons">')
            for col in range(1, max([GRID_COLS, *row]) + 1):
                if col in row:
                    item = button_item(row[col], names, page_idx)
                    nb += bool(item)
                else:
                    item = empty_item()
                out += ['        ' + l for l in item]
            out.append('      </Board>')
        out += ['      ' + l for l in master_faders_board(live, mf)]  # ids uniques par page
        out.append('    </Page>')
    out += ['  </Pages>', '</Boards>', '']
    with open(f'{DST}/boards/projects/{BOARDS_PROJECT}.xml', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print(f'boards  {len(specs)} pages, {nb} boutons -> {DST}/boards/projects/{BOARDS_PROJECT}.xml')


def main():
    if not os.path.isfile(f'{PATCH}/fixtures.xml'):
        sys.exit(f'Patch v2 introuvable : {PATCH}/fixtures.xml (lancer tools/convert_tlc2.py)')
    for sub in ('boards/projects', 'generator/projects', 'standalone/scenes',
                'timeline/projects', 'Pixels/projects'):
        os.makedirs(f'{DST}/{sub}', exist_ok=True)
    if os.path.realpath(PATCH) != os.path.realpath(DST):
        shutil.copy2(f'{PATCH}/fixtures.xml', f'{DST}/fixtures.xml')
        shutil.copytree(f'{PATCH}/fixtures', f'{DST}/fixtures', dirs_exist_ok=True)
    convert_groups()
    convert_scenes()
    names = project_names()
    convert_gpjs(names)
    write_empty_project()
    convert_live(names)


if __name__ == '__main__':
    main()
