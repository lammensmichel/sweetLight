#!/usr/bin/env python3
"""Pilote les 4 lasers du « Show laser » en direct (Art-Net -> Pi -> D512S), sans Sweetlight.
Sert au reperage des motifs / reglages. Le Pi doit etre en mode Art-Net (sudo d512s-mode.sh artnet)
et sa page « console » sur Toutes ou Sweetlight. L'etat est garde entre deux appels (fichier JSON),
le Pi fige la derniere trame recue : une commande = un paquet suffit.

Usage :
  laser_dmx.py 3 groupe=12 motif=0 dim=255          # laser 3 (roles de tools/new_laser.py)
  laser_dmx.py all dim=255 r=0 g=255 b=0           # les 4 lasers
  laser_dmx.py 1,2 pan=128 tilt=128
  laser_dmx.py raw 45=255 46=0                     # adresses DMX brutes
  laser_dmx.py base [1,2,3,4|all]                  # motif simple, vert, centre, rien d'autre
  laser_dmx.py scene LZ_T_TUNNEL                  # 1er pas d'une scene du show (comme le pad)
  laser_dmx.py noir | show
"""
import json
import os
import socket
import sys

sys.argv, ARGS = sys.argv[:1], sys.argv[1:]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import new_laser as L  # noqa: E402

PI = os.environ.get('LASER_PI', '192.168.8.192')
UNIVERS = 0
ETAT = os.path.join(os.environ.get('TMPDIR', '/tmp'), 'laser_dmx_etat.json')


def charger():
    try:
        return json.load(open(ETAT))
    except (OSError, ValueError):
        return [0] * 512


def envoyer(dmx):
    pkt = b'Art-Net\x00' + (0x5000).to_bytes(2, 'little') + (14).to_bytes(2, 'big') + bytes([0, 0]) \
        + UNIVERS.to_bytes(2, 'little') + (512).to_bytes(2, 'big') + bytes(dmx)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for _ in range(3):
        s.sendto(pkt, (PI, 6454))
    json.dump(dmx, open(ETAT, 'w'))


def lasers(sel):
    return list(range(L.N)) if sel == 'all' else [int(x) - 1 for x in sel.split(',')]


def poser(dmx, i, role, val):
    m = L.MODELES[i]
    if role not in L.INDEX[m]:
        print(f'  laser {i + 1} ({m}) : pas de canal {role}')
        return
    dmx[L.ADRESSES[i] - 1 + L.INDEX[m][role]] = max(0, min(255, int(val)))


def base(dmx, i):
    for k in range(len(L.FICHES[L.MODELES[i]])):
        dmx[L.ADRESSES[i] - 1 + k] = 0
    for role, v in {'dim': 255, 'g': 255, 'couleur': L.COULEUR_BLANCHE, 'taille': L.TAILLE['NORMALE'],
                    'pan': L.CENTRE, 'tilt': L.CENTRE, 'groupe': L.GROUPES[1], 'motif': 0}.items():
        poser(dmx, i, role, v)


def show(dmx):
    for i in range(L.N):
        m = L.MODELES[i]
        a = L.ADRESSES[i] - 1
        vals = ' '.join(f'{r}={dmx[a + k]}' for k, (_, r, _) in enumerate(L.FICHES[m]) if dmx[a + k])
        print(f'laser {i + 1} @{a + 1} ({m}) : {vals or "-"}')


def main():
    dmx = charger()
    if not ARGS or ARGS[0] == 'show':
        return show(dmx)
    cmd, rest = ARGS[0], ARGS[1:]
    if cmd == 'noir':
        dmx = [0] * 512
    elif cmd == 'base':
        for i in lasers(rest[0] if rest else 'all'):
            base(dmx, i)
    elif cmd == 'scene':
        L.build_scenes()
        for i, etat in enumerate(L.SCENES[rest[0]][0][1]):
            for role, v in L.convertir(L.MODELES[i], etat).items():
                poser(dmx, i, role, v[0] if isinstance(v, tuple) else v)
    elif cmd == 'raw':
        for kv in rest:
            a, v = kv.split('=')
            dmx[int(a) - 1] = int(v)
    else:
        for i in lasers(cmd):
            for kv in rest:
                r, v = kv.split('=')
                poser(dmx, i, r, v)
    envoyer(dmx)
    show(dmx)


if __name__ == '__main__':
    main()
