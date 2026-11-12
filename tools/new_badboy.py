#!/usr/bin/env python3
"""Cree / regenere le show BadBoy (v1 ET TheLightingController II) : les PRG Bad Boy seules, sur
l'univers DMX 1, avec la page BAD BOY de Generaliste telle qu'elle est (boutons, couleurs, MIDI, LED,
vignettes). En TLC II le convertisseur la decoupe en 3 pages : BAD BOY, BB COULEURS, BB EFFETS.

Changer le rig : modifier le bloc CONFIG, puis relancer.
⚠️ Regenere scenes, mouvements et pages de BadBoy : une retouche faite dans l'appli est ecrasee
(elle reste dans l'historique git du show v1, commite avant chaque regeneration). Pour reprendre une
modif de la page BAD BOY de Generaliste, relancer ce script.

Pages : BAD BOY + MOUVEMENT de Generaliste (Bad Boy seules) + REGLAGES (page pro : lampe, shutter, dimmer,
iris, strobe, fondus, zoom/nettete/frost ; onglet CLIP STOP 3) + BB PRO (positions, temps de transition,
effets de roues, shutter complet, maintenance lampe/resets ; onglet CLIP STOP 4) ; faders libres 2 et 4 = Dimmer BB / Iris BB.
Lit dans Generaliste (jamais modifie) : pages, scenes et mouvements BB_*, courbes, fiche prg,
faders. Ne change jamais le show actif, ni param.ini, ni apc40_bridge/pages.json.
Usage : python3 tools/new_badboy.py     (refuse si le logiciel tourne deja SUR BadBoy)
"""
import os
import re
import shutil
import subprocess
import sys

# ---------------------------------------------------------------- CONFIG (rig)
NB_BADBOY = 7           # 12 maximum dans un univers (42 canaux par machine)
ADRESSE_DEPART = 1
PAS_ADRESSE = 42
ARTNET_IP = ''          # '' = pas d'Art-Net force : sortie DMX normale de l'univers 1
# ---------------------------------------------------------------- fin CONFIG

SHOW, PAGE, MODEL = 'BadBoy', 'BAD BOY', 'prg'
import importlib.util as _iu
_spec = _iu.spec_from_file_location('add_badboy', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'add_badboy.py'))
AB = _iu.module_from_spec(_spec); _argv, sys.argv = sys.argv, [sys.argv[0]]; _spec.loader.exec_module(AB); sys.argv = _argv
REGLAGES = 'REGLAGES'          # page pro ajoutee (onglet = CLIP STOP 3, port du pont "P3")
REGLAGES_DEVICE, REGLAGES_TAB_CH = 2, 3
PRO = 'BB PRO'                 # 2e page pro (onglet = CLIP STOP 4, port du pont "P4")
PRO_DEVICE, PRO_TAB_CH = 3, 4
PAGES = [PAGE, 'MOUVEMENT']   # pages de Generaliste recopiees (MOUVEMENT = les 40 MV_TOUT_*, Bad Boy seules)
HOME = os.path.expanduser('~')
TOOLS = os.path.dirname(os.path.abspath(__file__))
V1 = f'{HOME}/TheLightingController/LightShows'
V2 = f'{HOME}/TheLightingController_II/LightShows'
SRC, DST, DST2 = f'{V1}/Generaliste', f'{V1}/{SHOW}', f'{V2}/{SHOW}'
N = NB_BADBOY
SPEED_FADER = 'Vitesse'  # fader SPEED garde meme sans canal : il regle la vitesse de tout ce qui est anime


def read(path):
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        return f.read()


def write_bom(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig') as f:
        f.write(text)


def sections(text):
    return [(m[1], m[2]) for m in re.finditer(r'(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)', text)]


def kv(body):
    return dict(re.findall(r'(?m)^(\w[\w ]*?) = ?(.*)$', body))


def source_fixtures():
    """Les N premieres Bad Boy de Generaliste : [(id, nom)], dans l'ordre des adresses."""
    fx = [kv(b) for s, b in sections(read(f'{SRC}/fixtures.ini')) if s.startswith('Fixture')]
    fx = sorted((f for f in fx if f.get('model') == MODEL), key=lambda f: int(f['address']))
    if len(fx) < N:
        sys.exit(f'Generaliste n\'a que {len(fx)} Bad Boy (CONFIG : {N})')
    return [(f['id'], f['name']) for f in fx[:N]]


def write_fixtures(fx):
    groupes = [('a', 'TOUT', lambda i: True), ('b', 'BADBOY_IMPAIRES', lambda i: i % 2 == 0),
               ('c', 'BADBOY_PAIRES', lambda i: i % 2 == 1), ('d', 'GAUCHE', lambda i: i < N / 2),
               ('e', 'DROITE', lambda i: i >= N / 2)]
    t = ['']
    for i, (fid, nom) in enumerate(fx):
        g = ''.join(k for k, _, f in groupes if f(i))
        t += [f'[Fixture{i + 1}]', f'address = {ADRESSE_DEPART + i * PAS_ADRESSE}', f'name = {nom}', f'model = {MODEL}',
              'quantity = 1', f'group = {g}', f'id = {fid}', 'offset_pan = 0', 'offset_tilt = 0', 'zoom_pan = 0', 'zoom_tilt = 0']
        if ARTNET_IP:
            t.append(f'artnet_ip = {ARTNET_IP}')
    write_bom(f'{DST}/fixtures.ini', '\n'.join(t) + '\n')
    write_bom(f'{DST}/Editor/groups.ini', '\n[Groups]\n' + ''.join(f'{k} = {n}\n' for k, n, _ in groupes)
              + '[NotUsedInLC]\n' + ''.join(f'{k} = 0\n' for k, _, _ in groupes))
    write_bom(f'{DST}/Editor/2DView/fixtures.ini',
              '\n' + ''.join(f'[{nom}]\nPosition = {60 + 100 * i},300\n' for i, (_, nom) in enumerate(fx)))


def filter_scene(fname, ids):
    """Scene de Generaliste sans les machines retirees. BB_LAMPE_ON allume une lampe par pas : on
    retire aussi les pas des machines retirees (sinon attente a vide), en gardant le dernier pas."""
    t = read(f'{SRC}/scenes/{fname}')
    fid_pat = r'id="(\d+)"'
    t = re.sub(r'(?m)^ *<Fixture %s name=.*\n' % fid_pat, lambda m: m[0] if m[1] in ids else '', t)
    t = re.sub(r'(?ms)^ *<Fixture %s>\n.*?^ *</Fixture>\n' % fid_pat, lambda m: m[0] if m[1] in ids else '', t)
    if fname == 'BB_LAMPE_ON.scex':
        steps = re.findall(r'(?ms)^ *<Step .*?^ *</Step>\n', t)
        for s in steps[N:-1]:
            t = t.replace(s, '', 1)
    return t


def filter_gpj(fname, ids):
    """Mouvement de Generaliste : machines retirees enlevees, DMX = nouvelle adresse."""
    out, n = [], 0
    for s, b in sections(read(f'{SRC}/Editor/Generator/projects/{fname}')):
        if s.startswith('Fixture_'):
            if kv(b).get('ID') not in ids:
                continue
            b = re.sub(r'(?m)^DMX = \d+', f'DMX = {ADRESSE_DEPART + n * PAS_ADRESSE - 1}', b)
            s = f'Fixture_{n}'
            n += 1
        out.append(f'[{s}]\n{b}')
    if n != N:
        sys.exit(f'{fname} : {n} machines trouvees sur {N}')
    return '\n' + ''.join(out)


def reglages_page(fx, k, nom_page=None, device=None, tab_ch=None):
    """Page pro 5 x 8 sur les pads de l'APC40. REGLAGES : lampe/shutter, dimmer, iris, strobe/fondus, faisceau.
    BB PRO : positions, temps de transition, effets de roues, shutter complet, maintenance (doc PRG)."""
    nom_page, device, tab_ch = nom_page or REGLAGES, REGLAGES_DEVICE if device is None else device, tab_ch or REGLAGES_TAB_CH
    ids = [(0, fid, nom) for fid, nom in fx]

    def scene(fname, steps):
        out = ['<?xml version="1.0" encoding="UTF-8"?>', '', '<Scene>', '  <Fixtures>']
        out += [f'    <Fixture id="{fid}" name="{nm}" model="{MODEL}"/>' for _, fid, nm in ids]
        out += ['  </Fixtures>', '  <Steps>']
        for length, chans, fade in steps:
            out.append(f'    <Step length="{length}">')
            for i, (_, fid, _) in enumerate(ids):
                out.append(f'      <Fixture id="{fid}">')
                out += [f'        <Channel index="{AB.IDX[c]}" name="{c}" value="{v}"' + (' fade="1"' if fade else '') + '/>'
                        for c, v in (chans(i) if callable(chans) else chans)]
                out.append('      </Fixture>')
            out.append('    </Step>')
        out += ['  </Steps>', '</Scene>']
        with open(f'{DST}/scenes/{fname}', 'w', encoding='utf-8') as f:
            f.write('\n'.join(out) + '\n')
        return fname

    one = lambda fname, chans: scene(fname, [(500, chans, False)])
    d16 = lambda c, uc, v: [(c, v >> 8), (uc, v & 255)]
    pct = lambda p: round(65535 * p / 100)
    OUVRE = [('shutter', 0), ('iris', 255), ('uiris', 255)]
    LED = {1: (21, 23), 2: (3, 1), 3: (37, 39), 4: (5, 6), 5: (49, 50)}
    B = []

    def btn(line, col, fname, title, rgb=None, flash=False, speed=False):
        note = (5 - line) * 8 + col - 1
        on, off = LED[line]
        L = [f'line = {line}', f'column = {col}', f'name = {fname}', f'title = {title}']
        if rgb is not None:
            L.append(f'color = {rgb}')
        L += [f'masterspeedfader = {int(speed)}', f'trigger_midi_device = {device}', 'trigger_midi_channel = 1',
              'trigger_midi_type = 0', f'trigger_midi_note = {note}', 'trigger_midi_control = 0',
              f'trigger_midiout_device = {device}', 'trigger_midiout_channel = 1', 'trigger_midiout_type = 0',
              f'trigger_midiout_note = {note}', f'trigger_midiout_data = {on}', f'trigger_midiout_data_off = {off}']
        if speed:
            L += ['speed_slider = yes', 'preset_step = 5']
        if flash:
            L.append('flash = yes')
        B.append('\n'.join(L) + '\n')

    if nom_page == PRO:
        bb_pro(scene, one, d16, OUVRE, btn, len(ids))
        return finish(B, k, nom_page, tab_ch)
    # L1 lampe et ouverture
    lamp = [(AB.LAMP_STEP_MS, (lambda j: lambda i: [('control', 30 if i == j else 0)])(j), False) for j in range(len(ids))]
    btn(1, 1, scene('RG_LAMPE_ON.scex', lamp + [(1800000, [('control', 0)], False)]), 'LAMPE ON', 0x00C000)
    btn(1, 2, one('RG_LAMPE_OFF.scex', [('control', 20)]), 'LAMPE OFF 3s', 0x804000, flash=True)
    btn(1, 3, one('RG_RESET.scex', [('control', 10)]), 'RESET 3s', 0x606060, flash=True)
    btn(1, 4, one('RG_ALLUMER.scex', d16('dimmer', 'udimmer', 65535) + OUVRE), 'ALLUMER', 0xFFFFFF)
    btn(1, 5, one('RG_SHUTTER_OUVERT.scex', [('shutter', 0)]), 'SHUTTER OUVERT', 0xFFFFC0)
    btn(1, 6, one('RG_SHUTTER_FERME.scex', [('shutter', 10)]), 'SHUTTER FERME', 0x400000)
    home = (d16('dimmer', 'udimmer', 65535) + OUVRE + d16('zoom', 'uzoom', 32768) + d16('focus', 'ufocus', 32768)
            + [('frost', 0)] + d16('cyan', 'ucyan', 0) + d16('magenta', 'umagenta', 0) + d16('yellow', 'uyellow', 0)
            + [('color', 0), ('gobo', 0), ('ugobo', 0), ('gobo2', 0), ('ugobo2', 0)])
    btn(1, 7, one('RG_HOME_BLANC.scex', home), 'BLANC PROPRE', 0xFFFFFF)
    btn(1, 8, one('RG_NOIR.scex', d16('dimmer', 'udimmer', 0) + [('shutter', 10)]), 'NOIR', 0)
    # L2 dimmer (shutter et iris ouverts)
    for c, p_ in enumerate((10, 20, 30, 40, 50, 65, 80, 100), start=1):
        g = round(255 * p_ / 100)
        btn(2, c, one(f'RG_DIM_{p_}.scex', d16('dimmer', 'udimmer', pct(p_)) + OUVRE), f'DIM {p_}%', (g << 16) | (g << 8) | g)
    # L3 iris (255 = ouvert ... 20 = serre)
    for c, (nom, v) in enumerate((('OUVERT', 255), ('90', 230), ('75', 191), ('60', 153), ('45', 115), ('30', 77), ('SERRE', 20)), start=1):
        btn(3, c, one(f'RG_IRIS_{nom}.scex', [('iris', v), ('uiris', 255 if v == 255 else 0)]), f'IRIS {nom}', 0x00A0C0)
    btn(3, 8, scene('RG_IRIS_PULSE.scex', [(600, [('iris', 255), ('uiris', 255)], True), (600, [('iris', 40), ('uiris', 0)], True)]),
        'IRIS PULSE', 0x00A0C0, speed=True)
    # L4 strobe et fondus de dimmer
    for c, nm in enumerate(('STROBE_LENT', 'STROBE_MOYEN', 'STROBE_RAPIDE', 'STROBE_ALEATOIRE', 'PULSE'), start=1):
        btn(4, c, one(f'RG_{nm}.scex', d16('dimmer', 'udimmer', 65535) + [('iris', 255), ('uiris', 255), ('shutter', AB.STROBE[nm])]),
            nm.replace('_', ' '), 0xC00000)
    btn(4, 6, scene('RG_FONDU_ENTREE.scex', [(100, d16('dimmer', 'udimmer', 0) + OUVRE, False),
                                            (3000, d16('dimmer', 'udimmer', 65535) + OUVRE, True),
                                            (1800000, d16('dimmer', 'udimmer', 65535) + OUVRE, False)]), 'FONDU ENTREE 3s', 0x808080)
    btn(4, 7, scene('RG_FONDU_SORTIE.scex', [(100, d16('dimmer', 'udimmer', 65535) + OUVRE, False),
                                            (3000, d16('dimmer', 'udimmer', 0) + OUVRE, True),
                                            (1800000, d16('dimmer', 'udimmer', 0) + OUVRE, False)]), 'FONDU SORTIE 3s', 0x303030)
    btn(4, 8, scene('RG_RESPIRATION.scex', [(2000, d16('dimmer', 'udimmer', 65535) + OUVRE, True),
                                          (2000, d16('dimmer', 'udimmer', pct(15)) + OUVRE, True)]), 'RESPIRATION', 0x808080, speed=True)
    # L5 faisceau : zoom, nettete, frost
    for c, (nom, v) in enumerate((('0', 0), ('50', 32768), ('100', 65535)), start=1):
        btn(5, c, one(f'RG_ZOOM_{nom}.scex', d16('zoom', 'uzoom', v)), f'ZOOM {nom}%', 0x6040C0)
    for c, (nom, v) in enumerate((('25', 16384), ('50', 32768), ('75', 49152)), start=4):
        btn(5, c, one(f'RG_NET_{nom}.scex', d16('focus', 'ufocus', v)), f'NETTETE {nom}%', 0x8060E0)
    btn(5, 7, one('RG_FROST_DOUX.scex', [('frost', 128)]), 'FROST DOUX', 0xC0C0FF)
    btn(5, 8, one('RG_FROST_OFF.scex', [('frost', 0)]), 'FROST OFF', 0x404060)
    return finish(B, k, nom_page, tab_ch)


def finish(B, k, nom_page, tab_ch):
    block = f'[page{k}]\nname = {nom_page}\nnb_buttons = {len(B)}\n' + ''.join(
        f'[page{k}_button{j}]\n{b}' for j, b in enumerate(B, 1))
    print(f'page    {nom_page} : {len(B)} boutons (onglet CLIP STOP {tab_ch})')
    return block


def bb_pro(scene, one, d16, OUVRE, btn, n):
    """Ce que la doc PRG (Bad Boy Spot DMX Mapping) offre et que les autres pages n'utilisaient pas."""
    full = d16('dimmer', 'udimmer', 65535) + OUVRE
    # L1 positions fixes, visee public = meme reglage que les mouvements (add_badboy.BB_TILT_OFFSET)
    face = 32768 + AB.BB_TILT_OFFSET
    deg = lambda d: round(65536 * d / 540)                   # pan 540 deg
    tdeg = lambda d: round(65536 * d / 270)                  # tilt 270 deg
    pos = lambda f: lambda i: d16('pan', 'upan', max(0, min(65535, f(i)[0]))) + d16('tilt', 'utilt', max(0, min(65535, f(i)[1])))
    POS = [('FACE', lambda i: (32768, face)), ('GAUCHE', lambda i: (32768 - deg(40), face)),
           ('DROITE', lambda i: (32768 + deg(40), face)), ('SOL', lambda i: (32768, face - tdeg(25))),
           ('PLAFOND', lambda i: (32768, 32768)), ('PUBLIC HAUT', lambda i: (32768, face + tdeg(15))),
           ('EVENTAIL', lambda i: (32768 + deg(-35 + 70 * i / max(1, n - 1)), face)),
           ('CROISE', lambda i: (32768 + (deg(30) if i < n / 2 else -deg(30)), face))]
    for c, (nom, f) in enumerate(POS, start=1):
        btn(1, c, scene(f'PRO_POS_{nom.replace(" ", "_")}.scex', [(500, pos(f), False)]), f'POS {nom}', 0x3060FF)
    # L2 temps de transition (focus_time = position/zoom/nettete, color_time, beam_time ; 0 = instantane,
    # 1-254 = 0,2 s a 310 s, 255 = suit la console). Valeurs DMX approchees : a affiner a l'oeil.
    T = [('MOUV VIF', 'focus_time', 0), ('MOUV DOUX', 'focus_time', 25), ('MOUV LENT', 'focus_time', 70),
         ('MOUV TRES LENT', 'focus_time', 130), ('COULEUR SEC', 'color_time', 0), ('COULEUR FONDU', 'color_time', 30),
         ('FAISCEAU SEC', 'beam_time', 0), ('FAISCEAU FONDU', 'beam_time', 30)]
    for c, (nom, ch, v) in enumerate(T, start=1):
        btn(2, c, one(f'PRO_T_{nom.replace(" ", "_")}.scex', [(ch, v)]), nom, 0x40A040)
    # L3 effets de roues (canaux Control) : flash du gobo vers le blanc, CMY qui defile, arret
    E3 = [('R1 FLASH LENT', [('Gobo1 Control', 60)]), ('R1 FLASH RAPIDE', [('Gobo1 Control', 220)]),
          ('R1 FLASH ALEA', [('Gobo1 Control', 45)]), ('R2 FLASH LENT', [('Gobo2 Control', 60)]),
          ('R2 FLASH RAPIDE', [('Gobo2 Control', 220)]), ('R2 FLASH ALEA', [('Gobo2 Control', 45)]),
          ('CMY DEFILE', [('Cyan Control', 30), ('Magenta Control', 26), ('Yellow Control', 34)]),
          ('STOP EFFETS ROUES', [(c, 0) for c in ('Cyan Control', 'Magenta Control', 'Yellow Control', 'Designer Control',
                                                   'Gobo1 Control', 'Gobo2 Control')])]
    for c, (nom, ch) in enumerate(E3, start=1):
        btn(3, c, one(f'PRO_{nom.replace(" ", "_")}.scex', full + ch), nom, 0xC060C0)
    # L4 shutter complet
    SH = [('PULSE LENT', 25), ('PULSE RAPIDE', 55), ('VENTILO LENT', 62), ('VENTILO RAPIDE', 97),
          ('ALEA LENT', 101), ('ALEA MOYEN', 104), ('ALEA RAPIDE', 108), ('STROBE MAX', 255)]
    for c, (nom, v) in enumerate(SH, start=1):
        btn(4, c, one(f'PRO_SH_{nom.replace(" ", "_")}.scex', d16('dimmer', 'udimmer', 65535) + [('iris', 255), ('uiris', 255), ('shutter', v)]),
            nom, 0xC00000)
    # L5 maintenance : canal control, a TENIR 3 s (boutons flash), retombe a 0 au relache
    M = [('LAMPE 1400W', 40), ('LAMPE 1200W', 45), ('LAMPE 900W ECO', 50), ('RESET COULEURS', 14),
         ('RESET GOBOS', 16), ('RESET DIM IRIS', 18), ('RESET PAN TILT', 19), ('PERTE DMX GARDE', 114)]
    for c, (nom, v) in enumerate(M, start=1):
        btn(5, c, one(f'PRO_CTL_{nom.replace(" ", "_")}.scex', [('control', v)]), nom + ' 3s', 0x806000, flash=True)


def write_content(fx):
    """Copie les pages PAGES (BAD BOY, MOUVEMENT) + leurs scenes et mouvements ; live.ini = ces pages."""
    ids = {fid for fid, _ in fx}
    text = read(f'{SRC}/Live/live.ini')
    secs = sections(text)
    for sub in ('scenes', 'Editor/Generator/projects'):
        shutil.rmtree(f'{DST}/{sub}', ignore_errors=True)
        os.makedirs(f'{DST}/{sub}')
    blocs, tabs, fichiers = [], {}, set()
    for k, nom in enumerate(PAGES, 1):
        pn = next(s for s, b in secs if re.fullmatch(r'page\d+', s) and kv(b).get('name') == nom)
        tabs[pn[len('page'):]] = k
        boutons = [(s, b) for s, b in secs if re.fullmatch(rf'{pn}_button\d+', s)]
        fichiers |= {kv(b)['name'] for _, b in boutons}
        blocs.append(f'[page{k}]\nname = {nom}\nnb_buttons = {len(boutons)}\n' + ''.join(
            f'[page{k}_button{j}]\n{b}' for j, (_, b) in enumerate(boutons, 1)))
        print(f'page    {nom} : {len(boutons)} boutons')
    for f in sorted(fichiers):
        if f.endswith('.gpj'):
            write_bom(f'{DST}/Editor/Generator/projects/{f}', filter_gpj(f, ids))
        else:
            with open(f'{DST}/scenes/{f}', 'w', encoding='utf-8') as out:
                out.write(filter_scene(f, ids))
    noms = PAGES + [REGLAGES, PRO]
    blocs.append(reglages_page(fx, len(PAGES) + 1))
    blocs.append(reglages_page(fx, len(PAGES) + 2, PRO, PRO_DEVICE, PRO_TAB_CH))
    # [live] : seuls les boutons d'onglet des pages copiees, renumerotes 1, 2...
    live = next(b for s, b in secs if s == 'live')
    lignes = []
    for ln in live.splitlines():
        m = re.match(r'buttonstab(\d+)_', ln)
        if not m:
            lignes.append(ln)
        elif m[1] in tabs:
            lignes.append(ln.replace(f'buttonstab{m[1]}_', f'buttonstab{tabs[m[1]]}_', 1))
    for n, tch in ((len(PAGES) + 1, REGLAGES_TAB_CH), (len(PAGES) + 2, PRO_TAB_CH)):   # onglets = CLIP STOP 3 et 4
        lignes += [f'buttonstab{n}_{c} = {v}' for c, v in [
            ('midi_device', AB.APC_DEVICE), ('midi_channel', tch), ('midi_type', 0), ('midi_note', 52),
            ('midi_control', 0), ('midiout_device', AB.APC_DEVICE), ('midiout_channel', tch),
            ('midiout_type', 0), ('midiout_note', 52), ('midiout_data', 1), ('midiout_data_off', 0)]]
    mf = kv(next(b for s, b in secs if s == 'master_faders'))
    out_mf = ['[master_faders]']
    for k in range(9):
        cibles = [e for e in mf.get(f'v8_master_fader{k}', '').split('|') if e.split(',')[0] in ids and ',' in e]
        cap = mf.get(f'caption_fader{k}', '')
        if not cibles and k in (1, 3):                    # faders libres -> reglages pro des Bad Boy
            ch = 'dimmer' if k == 1 else 'iris'
            cibles, cap = [f'{fid},{ch}' for fid in sorted(ids)], ('Dimmer BB' if k == 1 else 'Iris BB')
        garde = cibles or cap == SPEED_FADER
        out_mf += [f'type_fader{k} = {mf.get(f"type_fader{k}", "0") if garde else 0}',
                   f'caption_fader{k} = {cap if garde else f"Libre {k + 1}"}',
                   f'v8_master_fader{k} = ' + ''.join(f'{e}|' for e in cibles)]
    params = re.sub(r'(?m)^ActiveTab = .*$', 'ActiveTab = 0', next(b for s, b in secs if s == 'Params'))
    board = f'[board]\nnumber = {len(noms)}\n' + ''.join(
        f'[board{k}]\nscreen = {k - 1}\npage = {k}\n' for k in range(1, len(noms) + 1)) + ''.join(
        f'[screen{k - 1}]\ntitle = {nom}\nwindow = no\n' for k, nom in enumerate(noms, 1))
    txt = f'\n[page]\nnumber = {len(noms)}\n\n' + ''.join(blocs) + '[live]\n' + '\n'.join(lignes) \
        + f'\n[Params]\n{params}' + '\n'.join(out_mf) + '\n' + board
    write_bom(f'{DST}/Live/live.ini', txt)
    nb_gpj = sum(f.endswith('.gpj') for f in fichiers)
    print(f'scenes {len(fichiers) - nb_gpj} ; mouvements {nb_gpj}')


def skeleton():
    """1re creation : squelette vide du show `default` + courbes et fiche de Generaliste."""
    if os.path.isdir(DST):
        return
    shutil.copytree(f'{V1}/default', DST, ignore=shutil.ignore_patterns(
        '.git', 'scenes', 'projects', 'live.ini*', '*.log', 'fixtures_backup.ini', 'fixtures_midi_inputs.ini', '*.bak*', '.DS_Store'))
    for sub in ('curves', 'curves_pantilt', 'curves_rgbcmy'):
        shutil.copytree(f'{SRC}/Editor/Generator/{sub}', f'{DST}/Editor/Generator/{sub}', dirs_exist_ok=True)
    shutil.rmtree(f'{DST}/fixtures')
    os.makedirs(f'{DST}/fixtures')
    shutil.copy2(f'{SRC}/fixtures/{MODEL}.txt', f'{DST}/fixtures')
    subprocess.run(['git', 'init', '-q'], cwd=DST, check=True)


def actif(root):
    m = re.search(r'(?m)^PROJECT\s*=\s*(.+?)\s*$', read(f'{root}/param.ini'))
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
    if not 1 <= N or ADRESSE_DEPART + N * PAS_ADRESSE - 1 > 512:
        sys.exit(f'CONFIG : {N} Bad Boy de {PAS_ADRESSE} canaux ne tiennent pas dans l\'univers 1')
    running = subprocess.run(['pgrep', '-fl', 'MacOS/TheLightingController'], capture_output=True, text=True).stdout
    v2_up, v1_up = 'TheLightingController_II' in running, any(
        'TheLightingController' in l and 'TheLightingController_II' not in l for l in running.splitlines())
    if (v1_up and actif(f'{HOME}/TheLightingController') == SHOW) or (v2_up and actif(f'{HOME}/TheLightingController_II') == SHOW):
        sys.exit(f'Le logiciel est ouvert sur {SHOW} : le fermer d\'abord (il reecrirait ses fichiers en quittant).')
    if subprocess.run([f'{TOOLS}/save_show.sh', 'Sauvegarde avant new_badboy.py']).returncode:
        sys.exit('Sauvegarde echouee : abandon.')
    existait = os.path.isdir(DST)
    skeleton()
    if existait:
        git_commit('Avant regeneration (tools/new_badboy.py)')
    fx = source_fixtures()
    write_fixtures(fx)
    write_content(fx)
    git_commit(f'Show {SHOW} genere : {N} Bad Boy sur l\'univers 1 (tools/new_badboy.py)')
    convert_v2()
    print(f'OK : {DST}\n     {DST2}')


if __name__ == '__main__':
    main()
