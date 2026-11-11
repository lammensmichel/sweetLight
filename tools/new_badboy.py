#!/usr/bin/env python3
"""Cree / regenere le show BadBoy (v1 ET TheLightingController II) : les PRG Bad Boy seules, sur
l'univers DMX 1, avec la page BAD BOY de Generaliste telle qu'elle est (boutons, couleurs, MIDI, LED,
vignettes). En TLC II le convertisseur la decoupe en 3 pages : BAD BOY, BB COULEURS, BB EFFETS.

Changer le rig : modifier le bloc CONFIG, puis relancer.
⚠️ Regenere scenes, mouvements et pages de BadBoy : une retouche faite dans l'appli est ecrasee
(elle reste dans l'historique git du show v1, commite avant chaque regeneration). Pour reprendre une
modif de la page BAD BOY de Generaliste, relancer ce script.

Lit dans Generaliste (jamais modifie) : page BAD BOY, scenes et mouvements BB_*, courbes, fiche prg,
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
    # [live] : seuls les boutons d'onglet des pages copiees, renumerotes 1, 2...
    live = next(b for s, b in secs if s == 'live')
    lignes = []
    for ln in live.splitlines():
        m = re.match(r'buttonstab(\d+)_', ln)
        if not m:
            lignes.append(ln)
        elif m[1] in tabs:
            lignes.append(ln.replace(f'buttonstab{m[1]}_', f'buttonstab{tabs[m[1]]}_', 1))
    mf = kv(next(b for s, b in secs if s == 'master_faders'))
    out_mf = ['[master_faders]']
    for k in range(9):
        cibles = [e for e in mf.get(f'v8_master_fader{k}', '').split('|') if e.split(',')[0] in ids and ',' in e]
        cap = mf.get(f'caption_fader{k}', '')
        garde = cibles or cap == SPEED_FADER
        out_mf += [f'type_fader{k} = {mf.get(f"type_fader{k}", "0") if garde else 0}',
                   f'caption_fader{k} = {cap if garde else f"Libre {k + 1}"}',
                   f'v8_master_fader{k} = ' + ''.join(f'{e}|' for e in cibles)]
    params = re.sub(r'(?m)^ActiveTab = .*$', 'ActiveTab = 0', next(b for s, b in secs if s == 'Params'))
    board = f'[board]\nnumber = {len(PAGES)}\n' + ''.join(
        f'[board{k}]\nscreen = {k - 1}\npage = {k}\n' for k in range(1, len(PAGES) + 1)) + ''.join(
        f'[screen{k - 1}]\ntitle = {nom}\nwindow = no\n' for k, nom in enumerate(PAGES, 1))
    txt = f'\n[page]\nnumber = {len(PAGES)}\n\n' + ''.join(blocs) + '[live]\n' + '\n'.join(lignes) \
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
