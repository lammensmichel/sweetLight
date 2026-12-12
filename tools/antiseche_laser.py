#!/usr/bin/env python3
"""Antiseche APC40 du Show laser (page HTML) : generee depuis tools/new_laser.py -> docs/antiseche-laser.html."""
import html, json, os, sys
sys.argv = sys.argv[:1]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import new_laser as L

L.build_scenes()
L.PAGES[0] = ('TABLEAUX', [L.TABLEAUX[k:k + 8] for k in range(0, 40, 8)])
L.PAGES[1] = ('FORMES', [L.FORMES[k:k + 8] for k in range(0, 40, 8)])
L.PAGES[7] = ('PRO', [L.PRO[k:k + 8] for k in range(0, 40, 8)])
_i = [n for n, _ in L.PAGES].index('FLASH LIVE')
L.PAGES[_i] = ('FLASH LIVE', [L.FLASHP[k:k + 8] for k in range(0, 40, 8)])
L.PAGES[8] = ('DRAPEAUX', [L.DRAPEAUX[k:k + 8] for k in range(0, 40, 8)])


def titre(n):
    return (n.replace('LZ_D_', '').replace('.gpj', '').replace('HZ_', 'FUMEE_').replace('LZ_FL_', '').replace('LZ_T_F_', '').replace('LZ_T_', '').replace('LZ_', '')
            .replace('MV_', '').replace('COL_', '').replace('MODE_', '').replace('_', ' '))


pages = []
for p, (nom, lignes) in enumerate(L.PAGES, 1):
    pads = []
    for l, ligne in enumerate(lignes, 1):
        for c, n in enumerate(ligne, 1):
            rgb = L.couleur_de(n)
            anime = (n in L.SCENES and len(L.SCENES[n]) > 1)
            pads.append({'l': l, 'c': c, 't': titre(n), 'col': f'#{rgb:06x}', 'anim': anime, 'flash': n in L.FLASH})
    pages.append({'n': p, 'nom': nom, 'pads': pads})

tpl = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'antiseche_laser.tpl.html'), encoding='utf-8').read()
out = tpl.replace('/*DATA*/[]', json.dumps(pages, ensure_ascii=False)).replace('{BPM}', str(L.BPM_REF))
dst = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs', 'antiseche-laser.html')
open(dst, 'w', encoding='utf-8').write(out)
print(dst, sum(len(p['pads']) for p in pages), 'pads')
