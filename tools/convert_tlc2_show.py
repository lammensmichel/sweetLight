#!/usr/bin/env python3
"""Convertit le contenu d'un show Sweetlight v1 vers TheLightingController II (etape 2).

Prerequis : le patch a deja ete converti par tools/convert_tlc2.py (fixtures.xml + fixtures/*.xml).
Ecrit dans une COPIE du show v2 (defaut Generaliste_conv) pour ne pas toucher aux essais faits
dans l'appli :
  - groupes  <v1>/Editor/groups.ini + fixtures.ini `group`  -> <v2>/groups.xml
  - scenes   <v1>/scenes/*.scex                             -> <v2>/generator/projects/<nom>.xml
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
    r, g, b = r / 255, g / 255, b / 255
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
        x, y = (t if t is not None else 0), 65535 - val * 257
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


def main():
    if not os.path.isfile(f'{PATCH}/fixtures.xml'):
        sys.exit(f'Patch v2 introuvable : {PATCH}/fixtures.xml (lancer tools/convert_tlc2.py)')
    for sub in ('boards/projects', 'generator/projects', 'standalone/scenes',
                'timeline/projects', 'Pixels/projects'):
        os.makedirs(f'{DST}/{sub}', exist_ok=True)
    shutil.copy2(f'{PATCH}/fixtures.xml', f'{DST}/fixtures.xml')
    shutil.copytree(f'{PATCH}/fixtures', f'{DST}/fixtures', dirs_exist_ok=True)
    convert_groups()
    convert_scenes()


if __name__ == '__main__':
    main()
