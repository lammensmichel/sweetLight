#!/usr/bin/env python3
"""Convertit le patch d'un show Sweetlight (TheLightingController v1) vers TheLightingController II.

Etape 1 (cette version) : machines uniquement.
  - fiches modeles  <show>/fixtures/*.txt          -> <show II>/fixtures/<modele>.xml
  - patch           <show>/fixtures.ini            -> <show II>/fixtures.xml
Les scenes / boutons / generateurs ne sont PAS encore convertis : leur format v2 n'est pas connu
(aucun exemple produit par l'appli).

Usage : python3 tools/convert_tlc2.py [show_v1] [show_v2]
  defaut : ~/TheLightingController/LightShows/Generaliste -> ~/TheLightingController_II/LightShows/Generaliste
Le show v2 cible est cree s'il n'existe pas ; s'il existe, seuls fixtures.xml et fixtures/*.xml
generes sont reecrits (sauvegarde fixtures.xml.bak avant).
"""
import os
import re
import shutil
import sys
from xml.sax.saxutils import quoteattr, escape

HOME = os.path.expanduser('~')
SRC = sys.argv[1] if len(sys.argv) > 1 else f'{HOME}/TheLightingController/LightShows/Generaliste'
DST = sys.argv[2] if len(sys.argv) > 2 else f'{HOME}/TheLightingController_II/LightShows/Generaliste'

# nom de canal v1 -> (nom v2, categorie = dossier d'icones fixtures_icons/)
CH_MAP = {
    'pan': ('pan', 'pan-tilt'), 'upan': ('pan_fine', 'pan-tilt'),
    'tilt': ('tilt', 'pan-tilt'), 'utilt': ('tilt_fine', 'pan-tilt'),
    'pantilt_speed': ('pan-tilt_speed', 'pan-tilt'), 'motor speed': ('pan-tilt_speed', 'pan-tilt'),
    'dimmer': ('dimmer', 'dimmer'), 'udimmer': ('dimmer_fine', 'dimmer'), 'dimmer_fine': ('dimmer_fine', 'dimmer'),
    'red': ('red', 'colors'), 'green': ('green', 'colors'), 'blue': ('blue', 'colors'),
    'white': ('white', 'colors'), 'amber': ('amber', 'colors'),
    'cyan': ('cyan', 'colors'), 'ucyan': ('cyan_fine', 'colors'),
    'magenta': ('magenta', 'colors'), 'umagenta': ('magenta_fine', 'colors'),
    'yellow': ('yellow', 'colors'), 'uyellow': ('yellow_fine', 'colors'),
    'color': ('color_wheel', 'color_wheel'), 'ucolor': ('color_fine', 'color_wheel'),
    'color_fine': ('color_fine', 'color_wheel'),
    'gobo': ('gobo_wheel', 'gobo_wheel'), 'ugobo': ('gobo_wheel_fine', 'gobo_wheel'),
    'gobo_rotate': ('gobo_rotate', 'gobo_wheel'), 'gobo_urotate': ('gobo_rotate_fine', 'gobo_wheel'),
    'gobo2': ('gobo2_wheel', 'gobo_wheel'), 'ugobo2': ('gobo2_wheel_fine', 'gobo_wheel'),
    'gobo_rotate2': ('gobo2_rotate', 'gobo_wheel'), 'gobo_urotate2': ('gobo2_rotate_fine', 'gobo_wheel'),
    'shutter': ('shutter', 'shutter'),
    'strobe_dimmer': ('strobe_dimmer', 'strobe'), 'strobe_speed': ('strobe_speed', 'strobe'),
    'strobe_effect': ('strobe', 'strobe'),
    'prism': ('prism', 'prism'), 'prism3D': ('prism', 'prism'), 'prism_rotate': ('prism_rotate', 'prism'),
    'focus': ('focus', 'focus'), 'ufocus': ('focus_fine', 'focus'), 'focus_fine': ('focus_fine', 'focus'),
    'zoom': ('zoom', 'zoom'), 'uzoom': ('zoom_fine', 'zoom'),
    'iris': ('iris', 'iris'), 'uiris': ('iris_fine', 'iris'), 'frost': ('frost', 'frost'),
    'fog': ('haze_machine', 'atmospheric'), 'fan': ('fan', 'atmospheric'),
    'effect_speed': ('animation_speed', 'animation'), 'animation': ('animation', 'animation'),
    'rotation': ('animation_rotate', 'animation'), 'program': ('animation', 'animation'),
    'program_speed': ('animation_speed', 'animation'),
    'color_macro': ('color_presets', 'color_presets'), 'color_macro mode': ('color_presets', 'color_presets'),
    'color_speed': ('color_presets_speed', 'color_presets'), 'rainbow_color': ('color_presets_rainbow', 'color_presets'),
    'color jump': ('color_presets_macro', 'color_presets'),
    'mode': ('mode', 'mode'),
}

POWER_MAP = {  # VIEW_POWER_* v1 (texte) -> v2 (1..6, cf. MAC250 Krypton 250MSR = 4 dans la biblio v2)
    'LED30W': 1, 'LED60W': 2, '250MSR': 4, 'LAMP700W': 5, 'LAMP1200W': 6,
}

LEVEL_RE = re.compile(r'\s*(.+?),(\d+),(\d+)')


def read_model_txt(path):
    """-> (props, [(nom_canal, [(niveau, start, end)])])"""
    props, channels = {}, []
    with open(path, encoding='utf-8-sig') as f:
        lines = f.read().splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith('Channel = '):
            name = line[len('Channel = '):]
            levels = []
            if i + 1 < len(lines) and lines[i + 1].startswith(' '):
                rest = lines[i + 1]
                levels = [(m.group(1).strip(), int(m.group(2)), int(m.group(3)))
                          for m in LEVEL_RE.finditer(rest)]
                i += 1
            channels.append((name, levels))
        elif ' = ' in line:
            k, v = line.split(' = ', 1)
            props[k.strip()] = v.strip()
        i += 1
    return props, channels


def model_xml(props, channels):
    power = props.get('ViewPower', 'VIEW_POWER_LED30W').replace('VIEW_POWER_', '')
    color = int(props.get('ViewColor', '16777215') or 16777215)
    beam = props.get('ViewAngleBeam', '16')
    out = ["<?xml version='1.0' encoding='UTF-8'?>",
           '<Model brand="Generaliste" category="default">',
           '  <Mode name="Default">',
           '    <View>',
           f"      <Type>{props.get('ViewType', 'VIEW_TYPE_NOTHING')}</Type>",
           f'      <Power>VIEW_POWER_{POWER_MAP.get(power, 1)}</Power>',
           f"      <AnglePan>{props.get('ViewAnglePan', '540')}</AnglePan>",
           f"      <AngleTilt>{props.get('ViewAngleTilt', '270')}</AngleTilt>",
           f'      <AngleBeam>{beam}</AngleBeam>',
           f'      <AngleBeamZoom>{beam}</AngleBeamZoom>']
    for k in ('ReversePan', 'ReverseTilt', 'ReverseDimmer', 'ReverseIris'):
        out.append(f"      <{k}>{props.get('View' + k, 'FALSE')}</{k}>")
    out += [f'      <Color>#{color >> 16 & 255:02X}{color >> 8 & 255:02X}{color & 255:02X}</Color>',
            '    </View>',
            '    <Channels>']
    used = {}
    for name, levels in channels:
        new, cat = CH_MAP.get(name, (name, 'control'))
        used[new] = used.get(new, 0) + 1
        if used[new] > 1:  # nom en double dans la fiche (ex. 2x pantilt_speed) : rendre unique
            new = f'{new}_{used[new]}'
        attrs = f'name={quoteattr(new)} path={quoteattr(cat + "/")}'
        if not levels:
            out.append(f'      <Channel {attrs}/>')
            continue
        out.append(f'      <Channel {attrs}>')
        for lname, start, end in levels:
            lname = lname.split('\\')[-1]  # "Miscellaneous\gobo1" -> "gobo1"
            out.append(f'        <Level end="{end}" name={quoteattr(lname)} start="{start}"/>')
        out.append('      </Channel>')
    out += ['    </Channels>', '  </Mode>', '</Model>', '']
    return '\n'.join(out)


def read_patch(path):
    with open(path, encoding='utf-8-sig') as f:
        txt = f.read()
    fixtures = []
    for block in re.split(r'^\[Fixture\d+\]\n', txt, flags=re.M)[1:]:
        d = {}
        for line in block.splitlines():
            if ' = ' in line:
                k, v = line.split(' = ', 1)
                d[k.strip()] = v.rstrip('\n')
        fixtures.append(d)
    return fixtures


def model_file(model):
    return model.strip()  # "par adj " (espace final en v1) -> "par adj"


def main():
    if not os.path.isfile(f'{SRC}/fixtures.ini'):
        sys.exit(f'Introuvable : {SRC}/fixtures.ini')
    for sub in ('fixtures', 'boards/projects', 'generator/projects', 'standalone/scenes',
                'timeline/projects', 'Pixels/projects'):
        os.makedirs(f'{DST}/{sub}', exist_ok=True)

    patch = read_patch(f'{SRC}/fixtures.ini')
    models = sorted({p['model'] for p in patch})
    for m in models:
        src = f'{SRC}/fixtures/{m}.txt'
        if not os.path.isfile(src):
            sys.exit(f'Fiche modele introuvable : {src}')
        props, channels = read_model_txt(src)
        with open(f'{DST}/fixtures/{model_file(m)}.xml', 'w', encoding='utf-8') as f:
            f.write(model_xml(props, channels))
        print(f'modele  {model_file(m):28s} {len(channels):3d} canaux')

    if os.path.isfile(f'{DST}/fixtures.xml'):
        shutil.copy2(f'{DST}/fixtures.xml', f'{DST}/fixtures.xml.bak')
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<Fixtures>']
    row_of = {m: r for r, m in enumerate(models)}
    col = {}
    for p in patch:
        addr = int(p['address'])
        universe, local = (addr - 1) // 512 + 1, (addr - 1) % 512 + 1
        m = p['model']
        c = col[m] = col.get(m, -1) + 1
        out += ['  <Fixture>',
                f'    <Address>{local}</Address>',
                f'    <Universe>{universe}</Universe>',
                f"    <ArtNetIp>{escape(p.get('artnet_ip', ''))}</ArtNetIp>",
                f"    <Name>{escape(p['name'].strip())}</Name>",
                f'    <Model mode="Default">{escape(model_file(m))}</Model>',
                f"    <Id>{int(p['id']) * 1000}</Id>",  # id v1 (s) -> format v2 (13 chiffres)
                '    <_2DView>',
                f'      <PosX>{10 + 60 * c}</PosX>',
                f'      <PosY>{10 + 60 * row_of[m]}</PosY>',
                '    </_2DView>',
                '  </Fixture>']
    out += ['</Fixtures>', '']
    with open(f'{DST}/fixtures.xml', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print(f'patch   {len(patch)} machines -> {DST}/fixtures.xml')


if __name__ == '__main__':
    main()
