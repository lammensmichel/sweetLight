#!/usr/bin/env python3
"""Verifie la configuration TheLightingController II (show converti + MIDI + LED APC40).

Controles hors ligne (pas besoin de l'APC40 ni de l'appli) :
  - param.ini : entree SweetLight2-IN, sortie SweetLight2-LED, show actif
  - patch : modeles presents, adresses DMX sans chevauchement, ids uniques
  - Generator : XML valide, machines du patch, canaux existant dans le modele de chaque machine
  - Boards : scene de chaque bouton presente, ids uniques, notes MIDI uniques par page et dans la
    grille, LED 0-127, boutons de page uniques, images presentes, faders -> canaux du patch
  - services : bridge.py lance en mode v2, Pi / VirtualHere joignables
Usage : python3 tools/check_tlc2.py [show_v2]
"""
import os
import socket
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

HOME = os.path.expanduser('~')
ROOT = f'{HOME}/TheLightingController_II'
SHOW = sys.argv[1] if len(sys.argv) > 1 else f'{ROOT}/LightShows/Generaliste_conv'
VIRTUAL = {'RGB': ('red', 'green', 'blue'), 'CMY': ('cyan', 'magenta', 'yellow'), 'Pan/Tilt': ('pan', 'tilt')}

errors, warnings = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def check_param():
    ini = open(f'{ROOT}/param.ini', encoding='utf-8').read()
    d = dict(l.split('=', 1) for l in ini.splitlines() if '=' in l)
    print(f"param.ini : entree={d.get('MIDIINDEVICE_0')} sortie={d.get('MIDIOUTDEVICE_0')} show={d.get('PROJECT')}")
    if d.get('MIDIINDEVICE_0') != 'SweetLight2-IN':
        err('param.ini : MIDIINDEVICE_0 doit etre "SweetLight2-IN" (pads par page via bridge.py, mode v2)')
    if d.get('MIDIOUTDEVICE_0') != 'SweetLight2-LED':
        err('param.ini : MIDIOUTDEVICE_0 doit etre "SweetLight2-LED" (LED par page via bridge.py, mode v2)')
    n_in = sum(1 for k in d if k.startswith('MIDIINDEVICE_'))
    if n_in > 2:
        err(f'param.ini : {n_in} entrees MIDI (TLC II plante avec beaucoup d entrees)')
    if os.path.basename(SHOW) != d.get('PROJECT'):
        warn(f"param.ini : show actif {d.get('PROJECT')} != {os.path.basename(SHOW)}")


def load_patch():
    root = ET.parse(f'{SHOW}/fixtures.xml').getroot()
    fixtures, used = {}, defaultdict(list)
    for f in root:
        fid, model = f.findtext('Id'), f.findtext('Model')
        if fid in fixtures:
            err(f'patch : id {fid} en double')
        path = f'{SHOW}/fixtures/{model}.xml'
        if not model or not os.path.isfile(path):
            err(f"patch : {f.findtext('Name')} -> modele introuvable {model!r}")
            continue
        chans = [c.get('name') for c in ET.parse(path).getroot().iter('Channel')]
        fixtures[fid] = (f.findtext('Name'), model, set(chans))
        uni, addr = int(f.findtext('Universe')), int(f.findtext('Address'))
        for a in range(addr, addr + len(chans)):
            used[(uni, a)].append(f.findtext('Name'))
    for (uni, a), names in used.items():
        if len(names) > 1:
            err(f'patch : univers {uni} adresse {a} partagee par {names}')
    print(f'patch     : {len(fixtures)} machines, {len({m for _, m, _ in fixtures.values()})} modeles')
    return fixtures


def check_generators(fixtures):
    d = f'{SHOW}/generator/projects'
    names = set()
    bad_ch = Counter()
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.xml'):
            continue
        names.add(fn[:-4])
        try:
            root = ET.parse(f'{d}/{fn}').getroot()
        except ET.ParseError as e:
            err(f'Generator {fn} : XML invalide ({e})')
            continue
        fids = [f.findtext('Id') for f in root.iter('Fixture')]
        for fid in fids:
            if fid not in fixtures:
                err(f'Generator {fn} : machine {fid} absente du patch')
        for ch in root.iter('Channel'):
            name = ch.get('name')
            comps = VIRTUAL.get(name, (name,))
            if not any(any(c in fixtures[f][2] for c in comps) for f in fids if f in fixtures):
                bad_ch[name] += 1
            for p in ch.iter('Point'):
                for k in ('x', 'y', 'time'):
                    v = int(p.get(k, '0'))
                    if not 0 <= v <= 65535:
                        err(f'Generator {fn} : {name} {k}={v} hors 0-65535')
    for name, n in bad_ch.items():
        warn(f"Generator : canal {name!r} absent des machines de {n} projet(s)")
    print(f'Generator : {len(names)} projets')
    return names


def check_boards(fixtures, projects):
    path = __import__('glob').glob(f'{SHOW}/boards/projects/*.xml')[0]
    root = ET.parse(path).getroot()
    ids = Counter(i.get('id') for i in root.iter('Item'))
    for i, n in ids.items():
        if n > 1:
            err(f'Boards : id {i} en double')
    triggers = Counter()
    for it in root.find('Items'):
        mt = it.find('MidiTrigger')
        triggers[(mt.get('device'), mt.get('channel'), mt.get('data1'))] += 1
    for k, n in triggers.items():
        if n > 1:
            err(f'Boards : bouton de page en double {k}')
    pages = list(root.iter('Page'))
    n_btn = 0
    for idx, page in enumerate(pages):
        pname = page.get('name')
        notes = Counter()
        for board in page.findall('Board'):
            for it in board.findall('Item'):
                if board.get('type') == 'faders':
                    for fc in it.findall('FixtureChannel'):
                        f = fixtures.get(fc.get('fixtureId'))
                        if not f:
                            err(f'{pname} fader {it.get("name")} : machine {fc.get("fixtureId")} absente')
                        elif fc.get('channelName') not in f[2]:
                            warn(f'{pname} fader {it.get("name")} : {f[0]} sans canal {fc.get("channelName")}')
                    continue
                path_ = it.findtext('Path')
                if path_ not in projects:
                    err(f'{pname} : bouton {it.get("name")} -> projet Generator absent {path_!r}')
                if path_ != '_VIDE':
                    n_btn += 1
                img = it.findtext('Image')
                if img and not os.path.isfile(img):
                    err(f'{pname} : image absente {img}')
                for mt in it.findall('MidiTrigger'):
                    if mt.get('command') == '9':
                        notes[(mt.get('channel'), mt.get('data1'))] += 1
                        if int(mt.get('data1')) < 40 and mt.get('channel') != str(idx):
                            err(f'{pname} {it.get("name")} : pad sur canal {mt.get("channel")} (page = {idx})')
                        if mt.get('control') != '0':
                            warn(f'{pname} {it.get("name")} : control={mt.get("control")} (0 attendu)')
                for mo in it.findall('MidiOut'):
                    if mo.get('channel') != str(idx):
                        err(f'{pname} {it.get("name")} : LED sur canal {mo.get("channel")} (page = {idx})')
                    for k in ('data2On', 'data2Off'):
                        v = int(mo.get(k))
                        if not -1 <= v <= 127:
                            err(f'{pname} {it.get("name")} : {k}={v}')
        for (ch, note), n in notes.items():
            if n > 1:
                err(f'{pname} : note {note} canal {int(ch) + 1} sur {n} boutons')
            if ch == '0' and not 0 <= int(note) <= 39:
                warn(f'{pname} : note {note} hors grille de pads')
    print(f'Boards    : {len(pages)} pages, {n_btn} boutons, {len(triggers)} boutons de page')
    if len(triggers) != len(pages):
        warn(f'Boards : {len(pages)} pages mais {len(triggers)} boutons de page')


def port_open(host, port):
    try:
        with socket.create_connection((host, port), 1.5):
            return True
    except OSError:
        return False


def check_services():
    running = subprocess.run(['pgrep', '-f', 'apc40_bridge/bridge.py'], capture_output=True).returncode == 0
    cfg = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'apc40_bridge', 'pages.json')
    mode = json.load(open(cfg)).get('mode', 'v1')
    leds = running and mode == 'v2'
    print(f"services  : bridge.py {'lance' if running else 'ARRETE'}, mode {mode} ; Pi VirtualHere "
          f"{'joignable' if port_open('192.168.8.192', 7575) else 'injoignable'}")
    if not leds:
        warn('LED TLC II inactives : lancer apc40_bridge/start.command et cocher TheLightingController II dans http://localhost:8090')


def main():
    check_param()
    fixtures = load_patch()
    projects = check_generators(fixtures)
    check_boards(fixtures, projects)
    check_services()
    print(f'\n{len(errors)} erreur(s), {len(warnings)} avertissement(s)')
    for m in errors:
        print('  ERREUR', m)
    for m in warnings:
        print('  attention', m)
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
