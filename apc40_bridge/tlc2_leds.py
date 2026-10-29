#!/usr/bin/env python3
"""
LED de l'APC40 mkII pour TheLightingController II (remplace bridge.py, qui reste pour la v1).

TLC II plante avec les 11 entrees MIDI du pont v1 : il ecoute donc l'APC40 EN DIRECT (1 seule entree).
Mais toutes les pages utilisent les memes notes (pads 0-39) : TLC II n'envoie une LED qu'au changement
d'etat d'un bouton, sans dire de quelle page. Ce programme :
  - ouvre un port virtuel "SweetLight2-LED" = la SORTIE MIDI de TLC II (param.ini MIDIOUTDEVICE_0) ;
    tools/convert_tlc2_show.py y envoie la LED de chaque bouton sur le CANAL = n° de page (0 = page 1) ;
  - retient l'etat des 40 pads de chaque page (depart : couleurs de repos data2Off lues dans le projet
    Boards) et n'affiche sur l'APC40 que la page active ;
  - ecoute l'APC40 (en parallele de TLC II, CoreMIDI le permet) pour suivre la page active
    (boutons de pages.json : Clip Stop = note 52 canal k, COULEUR+ 81, BAD BOY 82) et repeint tout
    a chaque changement de page, au demarrage et au (re)branchement de l'APC40.

Usage : python3 tlc2_leds.py [projet_boards.xml]   (lance par start_tlc2.command)
"""
import json
import logging
import os
import sys
import threading
import time
import xml.etree.ElementTree as ET

import rtmidi

HERE = os.path.dirname(os.path.abspath(__file__))
BOARDS = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
    '~/TheLightingController_II/LightShows/Generaliste_conv/boards/projects/Generaliste.xml')
LED_PORT = 'SweetLight2-LED'
APC = 'APC40'
GRID = range(40)

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)-7s %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S')
log = logging.getLogger('tlc2_leds')

lock = threading.Lock()
pages = json.load(open(os.path.join(HERE, 'pages.json')))['pages']  # meme ordre que les onglets TLC II
leds = [dict() for _ in pages]   # page -> {note: couleur}
current = 0
apc_out = None


def seed_from_boards():
    """Couleurs de repos (data2Off) de chaque bouton, page par page, depuis le projet Boards."""
    try:
        root = ET.parse(BOARDS).getroot()
    except Exception as e:  # noqa: BLE001
        log.warning('Projet Boards illisible (%s) : pads eteints jusqu au premier retour de TLC II', e)
        return
    for p, page in enumerate(root.iter('Page')):
        if p >= len(leds):
            break
        for mo in page.iter('MidiOut'):
            note, off = int(mo.get('data1')), int(mo.get('data2Off'))
            if note in GRID and off >= 0:
                leds[p][note] = off
    log.info('Couleurs de repos lues dans %s', BOARDS)


def send(msg):
    if apc_out is not None:
        try:
            apc_out.send_message(msg)
        except Exception:  # noqa: BLE001
            log.exception('Envoi vers l APC40 impossible')


def repaint():
    with lock:
        cur, state = current, dict(leds[current])
    for n in GRID:
        send([0x90, n, state.get(n, 0)])
    for i, pg in enumerate(pages):
        send([0x90 | (pg['channel'] - 1), pg['note'], pg['data_on'] if i == cur else pg['data_off']])


def on_tlc(event, _data=None):
    """LED envoyee par TLC II : canal = page."""
    msg = event[0]
    if len(msg) < 3 or msg[0] & 0xF0 not in (0x80, 0x90):
        return
    page, note = msg[0] & 0x0F, msg[1]
    val = msg[2] if msg[0] & 0xF0 == 0x90 else 0
    if page >= len(leds) or note not in GRID:
        return
    with lock:
        leds[page][note] = val
        visible = page == current
    if visible:
        send([0x90, note, val])


def on_apc(event, _data=None):
    """Appuis de l'APC40 : on ne suit que les boutons de changement de page."""
    global current
    msg = event[0]
    if len(msg) < 3 or msg[0] & 0xF0 != 0x90 or msg[2] == 0:
        return
    ch = (msg[0] & 0x0F) + 1
    for i, pg in enumerate(pages):
        if pg['note'] == msg[1] and pg['channel'] == ch:
            with lock:
                current = i
            log.info('Page active : %s', pg['name'])
            repaint()
            return


def find(ports):
    return next((i for i, p in enumerate(ports) if APC in p), None)


def main():
    global apc_out
    seed_from_boards()
    led_in = rtmidi.MidiIn()
    led_in.open_virtual_port(LED_PORT)
    led_in.set_callback(on_tlc)
    log.info('Port virtuel "%s" ouvert (= sortie MIDI de TLC II)', LED_PORT)
    apc_in = None
    while True:  # (re)connexion de l'APC40 : rtmidi ne notifie pas les branchements
        ins, outs = rtmidi.MidiIn().get_ports(), rtmidi.MidiOut().get_ports()
        ii, oi = find(ins), find(outs)
        if apc_out is None and ii is not None and oi is not None:
            apc_in = rtmidi.MidiIn()
            apc_in.open_port(ii)
            apc_in.set_callback(on_apc)
            out = rtmidi.MidiOut()
            out.open_port(oi)
            apc_out = out
            log.info('APC40 connecte : %s', ins[ii])
            repaint()
        elif apc_out is not None and (ii is None or oi is None):
            log.warning('APC40 deconnecte - en attente de rebranchement')
            apc_out, apc_in = None, None
        time.sleep(3)


if __name__ == '__main__':
    main()
