#!/usr/bin/env python3
"""
Pont MIDI entre un unique APC40 physique et Sweetlight, pour simuler N "faux APC40" (un par page
du light show) - contourne une limitation de Sweetlight confirmee par son developpeur sur le forum
(15/09/2026) : le logiciel n'a pas de notion de "page active" pour le routage MIDI. Un message
(device, canal, note) donne declenche TOUS les boutons qui l'utilisent, quelle que soit la page
affichee a l'ecran - donc un seul pad physique peut activer plusieurs boutons sur plusieurs pages
en meme temps.

Principe
--------
- Les boutons de la grille de l'APC40 (notes 0-39, les "cellules" clip-launch) ne sont transmis
  qu'a la page ACTUELLEMENT active - vers un peripherique MIDI virtuel dedie a cette page.
- Le bouton "changement de page" et les faders (Control Change) NE PASSENT PAS par le pont : ils
  restent sur le port MIDI reel de l'APC40, que Sweetlight ecoute en direct (CoreMIDI autorise
  plusieurs clients sur la meme source physique - le pont et Sweetlight recoivent chacun leur
  copie sans se genver). Pas besoin de virtualiser ca : ce sont des controles qui doivent de toute
  facon marcher pareil quelle que soit la page.
- Le pont observe quand meme lui-meme les boutons de changement de page (sans les reemettre nulle
  part) pour savoir quelle page est active, et router la grille en consequence.
- Retour LED : les messages que Sweetlight envoie sur le device de la page active sont repercutes
  sur l'APC40 physique ; ceux des pages inactives sont ignores (pas de conflit visuel entre pages).
  Le retour LED des faders/changement de page vient directement de Sweetlight vers l'APC40 reel,
  sans passer par le pont non plus.

Interface web (http://localhost:8090 par defaut)
-------------------------------------------------
- Page active, derniers messages MIDI recus/envoyes (debug "sur quel device je suis").
- Ajouter/retirer des pages (cree/ferme les ports virtuels correspondants a chaud).
- Reassigner quel bouton physique (note/canal) fait basculer vers quelle page.

⚠️ Les pages et leur ORDRE doivent rester coherents avec PAGE_ORDER dans generate_page.py. Les
devices MIDI sont 0-indexes cote Sweetlight (verifie dans ~/TheLightingController/param.ini) :
page 1 = device 0, page 2 = device 1, ... Le device suivant (= nombre de pages) est l'APC40 reel,
utilise directement par Sweetlight pour les faders/changement de page (REAL_APC_DEVICE dans
generate_page.py doit valoir le meme nombre de pages).

Deux modes, au choix dans l'interface web (cle "mode" de pages.json, le programme se relance seul) :
- "v1" = TheLightingController v1 / Sweetlight : le pont decrit ci-dessus.
- "v2" = TheLightingController II : TLC II declenche aussi TOUS les boutons qui ont la meme note, sur
  toutes les pages, et plante avec les 11 entrees MIDI du v1. Donc 1 seule entree : port virtuel
  "SweetLight2-IN" (param.ini MIDIINDEVICE_0), ou le pont recopie l'APC40 en mettant les pads (notes
  0-39) sur CANAL = n° de la page active ; faders et boutons de page passent tels quels.
  Port virtuel "SweetLight2-LED" = sortie MIDI
  de TLC II (param.ini MIDIOUTDEVICE_0), LED de chaque bouton recue sur CANAL = n° de page
  (tools/convert_tlc2_show.py). Pages et couleurs de repos lues dans le projet Boards du show actif.
  TLC II n'envoie une LED qu'au changement d'etat : le programme retient l'etat des pads de chaque
  page et repeint la page active. Apres un changement de mode : relancer TLC II / Sweetlight.

Lancement : apc40_bridge/start.command (service macOS + journal logs/bridge.log), ou a la main :
python3 -u bridge.py [nom_a_chercher_dans_les_ports] [--http-port 8090]
Par defaut cherche "APC40" dans le nom des ports MIDI disponibles.
"""
import sys
import os
import time
import json
import threading
import argparse
from collections import deque
import socket
import logging
import platform
import traceback
import subprocess
import re
import glob
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Journal : tout passe par `log` -> sortie standard, sans tampon (lancer avec python3 -u ; start.command
# / le LaunchAgent redirigent vers apc40_bridge/logs/bridge.log). Une ligne = date, niveau, message ;
# les erreurs ont leur trace complete.
log = logging.getLogger("apc40_bridge")
_h = logging.StreamHandler(sys.stdout)
_h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
log.addHandler(_h)
log.setLevel(logging.INFO)


def _log_uncaught(exc_type, exc, tb):
    log.critical("ERREUR NON GEREE - le pont va s'arreter (le LaunchAgent le relance) :\n%s",
                 "".join(traceback.format_exception(exc_type, exc, tb)).rstrip())


def _log_thread_crash(args):
    log.critical("ERREUR NON GEREE dans le thread %s :\n%s", args.thread.name if args.thread else "?",
                 "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)).rstrip())


sys.excepthook = _log_uncaught
threading.excepthook = _log_thread_crash

# Etat (liste des pages + leurs bindings note/canal), reecrit a chaque ajout/retrait/rebind depuis
# l'interface web. Dans le repo (versionne, suit le show d'un Mac a l'autre) ; l'ancien emplacement
# hors repo n'est plus lu que pour migrer.
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages.json")
OLD_CONFIG_PATH = os.path.expanduser("~/.apc40_bridge_state.json")
TLC2_DIR = os.path.expanduser("~/TheLightingController_II")
TLC2_LED_PORT = "SweetLight2-LED"
TLC2_IN_PORT = "SweetLight2-IN"

try:
    import rtmidi
except ImportError:
    log.critical("Il manque python-rtmidi (%s) : lance apc40_bridge/start.command, ou %s -m pip install python-rtmidi",
                 sys.executable, sys.executable)
    sys.exit(1)

DEFAULT_PAGES = ["DJ LIVE", "COULEUR", "GOBO", "MANUEL", "STROBE", "FX", "MOUVEMENT"]
GRID_NOTE_MIN, GRID_NOTE_MAX = 0, 39   # notes des boutons de grille (5 lignes x 8 colonnes)
DEFAULT_SWITCH_NOTE = 52               # doit matcher buttonstabN_midi_note par defaut dans generate_page.py
DEFAULT_DATA_ON, DEFAULT_DATA_OFF = 1, 0  # LED du bouton de page (= buttonstabN_midiout_data/_off)
LEARN_TIMEOUT = 15                     # s : "Apprendre" abandonne sans appui sur l'APC40
# Palette des pads RGB de l'APC40 mkII : velocity (= Data On/Off) -> (#RRGGBB, nom). Valeurs du
# protocole Akai ("Velocity to RGB Color Chart", identique sur toute la gamme APC mk2), verifiees le
# 2026-10-14. Ne s'applique qu'aux pads de la grille (notes 0-39) et Scene Launch (82-86) ; les
# boutons Clip Stop (52) n'ont qu'une LED : 0 eteint, 1 allume, 2 clignote.
APC_PALETTE = [
    ("000000", "éteint"), ("1E1E1E", "gris très sombre"), ("7F7F7F", "gris"), ("FFFFFF", "blanc"),
    ("FF4C4C", "rouge clair"), ("FF0000", "rouge"), ("590000", "rouge sombre"), ("190000", "rouge très sombre"),
    ("FFBD6C", "orange clair"), ("FF5400", "orange"), ("591D00", "orange sombre"), ("271B00", "brun très sombre"),
    ("FFFF4C", "jaune clair"), ("FFFF00", "jaune"), ("595900", "jaune sombre"), ("191900", "jaune très sombre"),
    ("88FF4C", "vert clair"), ("54FF00", "vert"), ("1D5900", "vert sombre"), ("142B00", "vert très sombre"),
    ("4CFF4C", "vert clair"), ("00FF00", "vert"), ("005900", "vert sombre"), ("001900", "vert très sombre"),
    ("4CFF5E", "vert clair"), ("00FF19", "vert"), ("00590D", "vert sombre"), ("001902", "vert très sombre"),
    ("4CFF88", "vert clair"), ("00FF55", "vert"), ("00591D", "vert sombre"), ("001F12", "turquoise très sombre"),
    ("4CFFB7", "turquoise clair"), ("00FF99", "turquoise"), ("005935", "turquoise sombre"), ("001912", "turquoise très sombre"),
    ("4CC3FF", "bleu clair"), ("00A9FF", "bleu"), ("004152", "turquoise sombre"), ("001019", "bleu très sombre"),
    ("4C88FF", "bleu clair"), ("0055FF", "bleu"), ("001D59", "bleu sombre"), ("000819", "bleu très sombre"),
    ("4C4CFF", "bleu clair"), ("0000FF", "bleu"), ("000059", "bleu sombre"), ("000019", "bleu très sombre"),
    ("874CFF", "violet clair"), ("5400FF", "violet"), ("190064", "violet sombre"), ("0F0030", "violet très sombre"),
    ("FF4CFF", "rose clair"), ("FF00FF", "rose"), ("590059", "rose sombre"), ("190019", "rose très sombre"),
    ("FF4C87", "rose clair"), ("FF0054", "rose"), ("59001D", "rose sombre"), ("220013", "rose très sombre"),
    ("FF1500", "rouge"), ("993500", "orange brûlé"), ("795100", "ocre"), ("436400", "vert olive"),
    ("033900", "vert très sombre"), ("005735", "turquoise sombre"), ("00547F", "bleu sombre"), ("0000FF", "bleu"),
    ("00454F", "turquoise sombre"), ("2500CC", "violet"), ("7F7F7F", "gris"), ("202020", "gris très sombre"),
    ("FF0000", "rouge"), ("BDFF2D", "jaune-vert"), ("AFED06", "jaune-vert"), ("64FF09", "vert"),
    ("108B00", "vert"), ("00FF87", "turquoise"), ("00A9FF", "bleu"), ("002AFF", "bleu"),
    ("3F00FF", "violet"), ("7A00FF", "violet"), ("B21A7D", "rose framboise"), ("402100", "brun"),
    ("FF4A00", "orange"), ("88E106", "vert"), ("72FF15", "vert"), ("00FF00", "vert"),
    ("3BFF26", "vert"), ("59FF71", "vert clair"), ("38FFCC", "turquoise clair"), ("5B8AFF", "bleu clair"),
    ("3151C6", "bleu"), ("877FE9", "bleu clair"), ("D31DFF", "violet"), ("FF005D", "rose"),
    ("FF7F00", "orange"), ("B9B000", "jaune olive"), ("90FF00", "vert"), ("835D07", "ocre"),
    ("392B00", "jaune très sombre"), ("144C10", "vert sombre"), ("0D5038", "turquoise sombre"), ("15152A", "bleu très sombre"),
    ("16205A", "bleu sombre"), ("693C1C", "brun"), ("A8000A", "rouge"), ("DE513D", "rouge"),
    ("D86A1C", "orange"), ("FFE126", "jaune"), ("9EE12F", "vert"), ("67B50F", "vert"),
    ("1E1E30", "gris bleuté sombre"), ("DCFF6B", "vert clair"), ("80FFBD", "vert clair"), ("9A99FF", "lavande"),
    ("8E66FF", "violet clair"), ("404040", "gris sombre"), ("757575", "gris"), ("E0FFFF", "blanc bleuté"),
    ("A00000", "rouge"), ("350000", "rouge très sombre"), ("1AD000", "vert"), ("074200", "vert sombre"),
    ("B9B000", "jaune olive"), ("3F3100", "jaune très sombre"), ("B35F00", "orange"), ("4B1502", "brun rouge"),
]

lock = threading.Lock()
# Les ports virtuels sont recrees a chaque demarrage : un logiciel deja ouvert reste branche sur les
# anciens (constate avec grandMA3 le 2026-11-10) -> heure affichee dans l'interface.
STARTED = time.strftime("%d/%m a %H:%M:%S")


class State:
    """Etat partage entre le thread MIDI et le serveur web (proteger par `lock`)."""
    def __init__(self):
        self.mode = "v1"           # "v1" = pont Sweetlight, "v2" = LED TheLightingController II
        self.led_in = None         # v2 : port virtuel recevant les LED de TLC II
        self.v2_boards = None      # v2 : projet Boards lu
        self.v2_out = None         # v2 : port virtuel vers lequel TLC II ecoute l'APC40
        self.v2_held = {}          # v2 : note -> page de son note on (le note off doit y retourner)
        self.pages = []            # [{"name":..., "device":int, "note":int, "channel":int,
                                    #   "to_sw":MidiOut, "from_sw":MidiIn}]
        self.current_page = 0      # index dans self.pages
        self.events = deque(maxlen=200)   # log pour l'UI web
        self.real_in = None
        self.real_out = None
        self.next_device = 0   # 0-indexe cote Sweetlight (page1=device0, page2=device1...)
        self.apc_connected = False   # APC40 physique detecte et ouvert (cf apc_watcher)
        self.apc_port_name = None
        # "Apprendre" : le prochain appui sur l'APC40 remplit canal/data de cette ligne
        # (index de page, ou "new" = ligne d'ajout) ; learn_result = dernier appui appris.
        self.learn = None              # {"target": idx|"new", "since": time.time()}
        self.learn_result = None       # {"target":..., "note":..., "channel":..., "id": n}
        self.watcher_beat = 0.0        # dernier tour du thread de surveillance de l'APC40
        self.iac = False               # v2 : ports = bus IAC (survivent aux relances du pont)
        self.faders = []               # v2 : [{"name", "channel" (1-16), "cc"}] du projet Boards (APC40 virtuel)

    def log(self, direction, dev_name, msg):
        note = msg[1] if len(msg) > 1 else None
        vel = msg[2] if len(msg) > 2 else None
        status = msg[0] & 0xF0
        chan = (msg[0] & 0x0F) + 1
        kind = {0x90: "note_on", 0x80: "note_off", 0xB0: "cc"}.get(status, "raw(%02x)" % msg[0])
        self.events.appendleft({
            "t": time.strftime("%H:%M:%S"), "dir": direction, "device": dev_name,
            "kind": kind, "channel": chan, "note": note, "value": vel,
        })


ST = State()


def find_port(ports, needle):
    for i, p in enumerate(ports):
        if needle.lower() in p.lower():
            return i
    return None


def make_led_cb(page):
    # Lie a la page elle-meme (dict), pas a son index : l'index change quand on retire une page
    # placee avant elle.
    def cb(event, _data=None):
        try:
            _cb(event)
        except Exception:
            log.exception("Erreur en renvoyant une LED de Sweetlight (page '%s') :", page["name"])

    def _cb(event):
        msg, _dt = event
        with lock:
            if page not in ST.pages:
                return  # page retiree entre-temps
            ST.log("sweetlight->pont", page["name"], msg)
            if len(msg) > 1:
                # Memorise le dernier etat LED de ce pad pour cette page, pour pouvoir tout
                # reafficher d'un coup quand on rebascule sur cette page (cf on_physical).
                page["led_cache"][msg[1]] = list(msg)
            if ST.pages.index(page) == ST.current_page and ST.real_out is not None:
                ST.real_out.send_message(msg)
    return cb


def save_config():
    if ST.mode != "v1":
        return  # v2 : pages lues dans le projet Boards, pages.json (pages du pont v1) n'est pas touche
    try:
        data = {"mode": ST.mode, "pages": [dict({"name": p["name"], "note": p["note"], "channel": p["channel"],
                                "data_on": p["data_on"], "data_off": p["data_off"]},
                               **({"sl_device": p["sl_device"]} if p.get("sl_device") is not None else {}))
                          for p in ST.pages]}
        with open(CONFIG_PATH, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, indent=2)
    except Exception as e:
        log.error("Impossible de sauvegarder les pages dans %s : %s", CONFIG_PATH, e)


def load_config():
    for path in (CONFIG_PATH, OLD_CONFIG_PATH):
        if os.path.isfile(path):
            try:
                with open(path, encoding='utf-8') as fh:
                    return json.load(fh).get("pages")
            except Exception as e:
                log.error("Fichier de pages illisible (%s) : %s - pages par defaut utilisees", path, e)
    return None


def read_mode():
    try:
        with open(CONFIG_PATH, encoding='utf-8') as fh:
            return "v2" if json.load(fh).get("mode") == "v2" else "v1"
    except Exception:
        return "v1"


def write_mode(mode):
    with open(CONFIG_PATH, encoding='utf-8') as fh:
        data = json.load(fh)
    data = dict({"mode": mode}, **{k: v for k, v in data.items() if k != "mode"})
    with open(CONFIG_PATH, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=2)


def restart_self():
    """Relance le programme a l'identique : referme les ports MIDI de l'ancien mode, ouvre ceux du nouveau."""
    log.info("Relance du programme pour changer de mode.")
    os.execv(sys.executable, [sys.executable, "-u"] + sys.argv)


def v2_boards_path():
    """Projet Boards du show actif de TLC II (param.ini PROJECT)."""
    with open(os.path.join(TLC2_DIR, "param.ini"), encoding='utf-8') as fh:
        project = re.search(r"^PROJECT\s*=\s*(.+?)\s*$", fh.read(), re.M).group(1)
    files = glob.glob(os.path.join(TLC2_DIR, "LightShows", project, "boards", "projects", "*.xml"))
    if not files:
        raise FileNotFoundError("aucun projet Boards dans le show " + project)
    return max(files, key=os.path.getmtime)


def setup_v2():
    """Pages (boutons de page = <Item id="boardsPage|K">, ordre des onglets) et couleurs de repos
    (data2Off) depuis le projet Boards ; couleurs du bouton de page reprises de pages.json (meme
    note/canal), sinon 1/0 (Clip Stop) ou 21/0 (Scene Launch). Puis ouvre le port des LED."""
    known = {(p.get("note"), p.get("channel")): p for p in (load_config() or [])}
    try:
        ST.v2_boards = v2_boards_path()
        root = ET.parse(ST.v2_boards).getroot()
        page_nodes = list(root.iter("Page"))
        items = root.find("Items")
        buttons = [it for it in (list(items) if items is not None else [])
                   if it.get("id", "").startswith("boardsPage|")]
        for it in sorted(buttons, key=lambda i: int(i.get("id").split("|")[1])):
            k = int(it.get("id").split("|")[1])
            mt = it.find("MidiTrigger")
            note, ch = int(mt.get("data1")), int(mt.get("channel")) + 1
            ref = known.get((note, ch), {})
            page = {"name": page_nodes[k - 1].get("name") if k <= len(page_nodes) else "page %d" % k,
                    "device": 0, "note": note, "channel": ch,
                    "data_on": ref.get("data_on", 1 if note == 52 else 21),
                    "data_off": ref.get("data_off", 0), "led_cache": {}}
            page["labels"] = {}
            if k <= len(page_nodes):
                for mo in page_nodes[k - 1].iter("MidiOut"):
                    n, off = int(mo.get("data1")), int(mo.get("data2Off"))
                    if GRID_NOTE_MIN <= n <= GRID_NOTE_MAX and off >= 0:
                        page["led_cache"][n] = [0x90, n, off]
                # noms des boutons, pour les pads de l'APC40 virtuel
                for item in page_nodes[k - 1].iter("Item"):
                    for t in item.findall("MidiTrigger"):
                        if t.get("command") == "9" and GRID_NOTE_MIN <= int(t.get("data1", -1)) <= GRID_NOTE_MAX:
                            page["labels"][int(t.get("data1"))] = item.get("name", "")
                # faders (CC) : un curseur par (canal, CC) dans l'APC40 virtuel
                for item in page_nodes[k - 1].iter("Item"):
                    for t in item.findall("MidiTrigger"):
                        if t.get("command") == "11":
                            ch, cc = int(t.get("channel", 0)) + 1, int(t.get("data1", 0))
                            if not any(f["channel"] == ch and f["cc"] == cc for f in ST.faders):
                                ST.faders.append({"name": item.get("name", ""), "channel": ch, "cc": cc})
            ST.pages.append(page)
        log.info("Mode v2 : %d pages lues dans %s : %s", len(ST.pages), ST.v2_boards,
                 ", ".join(p["name"] for p in ST.pages))
    except Exception:
        log.exception("Projet Boards de TLC II illisible : aucune page, pads pilotes par les seuls retours de TLC II")
    ST.led_in = open_v2_port(rtmidi.MidiIn(), TLC2_LED_PORT, "sortie MIDI de TLC II / grandMA3")
    ST.led_in.ignore_types(sysex=False, timing=False, active_sense=False)
    ST.led_in.set_callback(on_tlc2)
    ST.v2_out = open_v2_port(rtmidi.MidiOut(), TLC2_IN_PORT, "entree MIDI de TLC II / grandMA3")


def open_v2_port(handle, name, role):
    """Bus IAC de macOS nomme `name` s'il existe (Configuration audio et MIDI > IAC Driver) : il
    appartient au systeme et survit aux relances du pont, donc TLC II / grandMA3 restent branches.
    Sinon port virtuel du pont : recree a chaque relance, et un logiciel deja ouvert reste sur
    l'ancien (grandMA3 ne declenchait plus apres une relance, 2026-11-10)."""
    ports = list_ports(type(handle))
    for i, p in enumerate(ports):
        if "IAC" in p and name.lower() in p.lower():
            handle.open_port(i)
            log.info('Bus IAC "%s" ouvert (= %s) : survit aux relances du pont', p, role)
            ST.iac = True
            return handle
    handle.open_virtual_port(name)
    log.warning('Port virtuel "%s" ouvert (= %s). Pas de bus IAC "%s" : apres chaque relance du pont, '
                're-selectionner ce port dans le logiciel de lumiere.', name, role, name)
    return handle


def v2_forward(msg):
    """Recopie un message de l'APC40 vers TLC II ; pads : canal = page active, et le note off suit son
    note on meme si la page a change entre-temps. Appeler avec `lock` tenu."""
    if ST.v2_out is None:
        return
    status = msg[0] & 0xF0
    if status in (0x90, 0x80) and len(msg) > 2 and GRID_NOTE_MIN <= msg[1] <= GRID_NOTE_MAX:
        note = msg[1]
        if status == 0x90 and msg[2] > 0:
            page = ST.v2_held[note] = ST.current_page
        else:
            page = ST.v2_held.pop(note, ST.current_page)
        msg = [status | (page & 0x0F)] + list(msg[1:])
    ST.v2_out.send_message(list(msg))


def on_tlc2(event, _data=None):
    try:
        _on_tlc2(event)
    except Exception:
        log.exception("Erreur en renvoyant une LED de TLC II %s :", event[0] if event else "?")


def _on_tlc2(event):
    """LED envoyee par TLC II : canal = rang de la page."""
    msg = event[0]
    if len(msg) < 3 or msg[0] & 0xF0 not in (0x80, 0x90):
        log.info("LED TLC II ignoree : %s", msg)
        return
    idx, note = msg[0] & 0x0F, msg[1]
    val = msg[2] if msg[0] & 0xF0 == 0x90 else 0
    with lock:
        name = ST.pages[idx]["name"] if idx < len(ST.pages) else "?"
        ST.log("tlc2->pont", name, msg)
        log.info("LED TLC II : page %s, note %d -> %d", name, note, val)
        if idx >= len(ST.pages) or not GRID_NOTE_MIN <= note <= GRID_NOTE_MAX:
            return
        ST.pages[idx]["led_cache"][note] = [0x90, note, val]
        if idx == ST.current_page and ST.real_out is not None:
            ST.real_out.send_message([0x90, note, val])


def add_page(name, note=DEFAULT_SWITCH_NOTE, channel=None, data_on=DEFAULT_DATA_ON,
             data_off=DEFAULT_DATA_OFF, _save=True):
    with lock:
        idx = len(ST.pages)
        device = ST.next_device        # 0-indexe (device MIDI reel cote Sweetlight)
        ST.next_device += 1
        page_num = device + 1          # 1-indexe, juste pour le nom du port (compat avec l'existant)
        if channel is None:
            channel = page_num         # canal MIDI du Clip Stop de cette page - independant du device
        to_sw = rtmidi.MidiOut()
        to_sw.open_virtual_port("SweetLight-P%d-%s" % (page_num, name))
        from_sw = rtmidi.MidiIn()
        from_sw.open_virtual_port("SweetLight-P%d-%s-Out" % (page_num, name))
        from_sw.ignore_types(sysex=False, timing=False, active_sense=False)
        page = {"name": name, "device": device, "note": note, "channel": channel,
                "data_on": data_on, "data_off": data_off, "to_sw": to_sw, "from_sw": from_sw, "led_cache": {}}
        from_sw.set_callback(make_led_cb(page))
        ST.pages.append(page)
        send_switch_leds()
    if _save: save_config()
    return idx


def remove_page(idx):
    with lock:
        if not (0 <= idx < len(ST.pages)):
            return False
        p = ST.pages.pop(idx)
        p["to_sw"].close_port()
        p["from_sw"].close_port()
        # Le prochain ajout reprend juste apres le plus grand device restant (sinon retirer puis
        # rajouter une page decale les devices de 1 par rapport a Sweetlight).
        ST.next_device = max((q["device"] for q in ST.pages), default=-1) + 1
        if idx < ST.current_page:
            ST.current_page -= 1
        if ST.current_page >= len(ST.pages):
            ST.current_page = max(0, len(ST.pages) - 1)
        if ST.real_out is not None:
            ST.real_out.send_message([0x90 | (p["channel"] - 1), p["note"], p["data_off"]])
        send_switch_leds()
    save_config()
    return True


# LED "au repos" de chaque bouton, lues dans le show Sweetlight (live.ini) : Sweetlight n'envoie la
# couleur d'une LED que quand le bouton change d'etat ; sans ca, une page jamais touchee depuis le
# demarrage du pont restait noire sur l'APC40 (constate sur la page COULEUR+).
LED_DEFAULTS = {}          # device MIDI Sweetlight -> {note: [status, note, data_off]}
PAD_LABELS = {}            # device MIDI Sweetlight -> {note: titre du bouton} (APC40 virtuel)
_LED_SRC = {"path": None, "mtime": None}


def show_live_ini():
    base = os.path.expanduser("~/TheLightingController")
    proj = None
    try:
        for line in open(os.path.join(base, "param.ini"), encoding="utf-8-sig", errors="replace"):
            if line.startswith("PROJECT"):
                proj = line.split("=", 1)[1].strip()
    except OSError:
        return None
    if not proj:
        return None
    d = proj if os.path.isabs(proj) else os.path.join(base, "LightShows", proj)
    return os.path.join(d, "Live", "live.ini")


def load_led_defaults():
    """(Re)lit live.ini si son chemin ou sa date ont change."""
    path = show_live_ini()
    if not path or not os.path.isfile(path):
        return
    mtime = os.path.getmtime(path)
    if (path, mtime) == (_LED_SRC["path"], _LED_SRC["mtime"]):
        return
    import re
    text = open(path, encoding="utf-8-sig", errors="replace").read()
    defaults, labels = {}, {}
    for body in re.findall(r"(?ms)^\[page\d+_button\d+\]\n(.*?)(?=^\[|\Z)", text):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", body))
        try:   # nom du bouton, pour les pads de l'APC40 virtuel
            if kv.get("trigger_midi_type", "0") == "0":
                n = int(kv["trigger_midi_note"])
                if GRID_NOTE_MIN <= n <= GRID_NOTE_MAX:
                    labels.setdefault(int(kv["trigger_midi_device"]), {})[n] = (
                        kv.get("title") or kv.get("name", "").rsplit(".", 1)[0])
        except (KeyError, ValueError):
            pass
        try:
            if kv.get("trigger_midiout_type", "0") != "0":
                continue                       # LED pilotee en CC (fader...) : pas une case de la grille
            dev, note = int(kv["trigger_midiout_device"]), int(kv["trigger_midiout_note"])
            ch, off = int(kv["trigger_midiout_channel"]), int(kv["trigger_midiout_data_off"])
        except (KeyError, ValueError):
            continue
        if GRID_NOTE_MIN <= note <= GRID_NOTE_MAX and off >= 0:
            defaults.setdefault(dev, {})[note] = [0x90 | ((ch - 1) & 0x0F), note, off & 0x7F]
    with lock:
        LED_DEFAULTS.clear(); LED_DEFAULTS.update(defaults)
        PAD_LABELS.clear(); PAD_LABELS.update(labels)
        _LED_SRC.update(path=path, mtime=mtime)
        refresh_grid()
    log.info("LED de repos lues dans %s : %s", path,
             ", ".join("device %d = %d" % (d, len(v)) for d, v in sorted(defaults.items())) or "aucune")


def refresh_grid():
    """Reaffiche les 40 pads de la page active : dernier etat recu de Sweetlight, sinon LED de
    repos du show, sinon eteint. Appeler avec `lock` tenu."""
    if ST.real_out is None or not ST.pages:
        return
    p = ST.pages[ST.current_page]
    # sl_device : numero du peripherique MIDI cote Sweetlight quand il differe de celui du pont (ex.
    # PAR ADJ : port P8 du pont = 10e peripherique de Sweetlight, le 8e etant l'APC40 lui-meme)
    base = LED_DEFAULTS.get(p.get("sl_device", p["device"]), {})
    for n in range(GRID_NOTE_MIN, GRID_NOTE_MAX + 1):
        ST.real_out.send_message(p["led_cache"].get(n) or base.get(n) or [0x90, n, 0])


def page_view(p):
    """Couleur (velocity APC) et nom des 40 pads d'une page, comme sur l'APC40 physique (meme
    logique que refresh_grid). Appeler avec `lock` tenu."""
    dev = p.get("sl_device", p["device"])
    base = LED_DEFAULTS.get(dev, {})
    grid = []
    for n in range(GRID_NOTE_MIN, GRID_NOTE_MAX + 1):
        m = p["led_cache"].get(n) or base.get(n)
        grid.append(0 if not m or len(m) < 3 or m[0] & 0xF0 == 0x80 else m[2])
    labels = p.get("labels") or PAD_LABELS.get(dev, {})
    return grid, {str(n): t for n, t in labels.items()}


def virtual_press(msg):
    """Appui simule depuis l'APC40 virtuel de l'interface web : traite exactement comme un message
    venant de l'APC40 physique (routage vers la page active, changement de page, Apprendre...)."""
    with lock:
        ST.log("web->pont", "APC40 virtuel", msg)
    _on_physical((msg, 0.0))


def send_switch_leds():
    """Allume (data_on) le bouton de la page active sur l'APC40, eteint (data_off) les autres.
    Appeler avec `lock` tenu."""
    if ST.real_out is None:
        return
    for i, p in enumerate(ST.pages):
        val = p["data_on"] if i == ST.current_page else p["data_off"]
        ST.real_out.send_message([0x90 | ((p["channel"] - 1) & 0x0F), p["note"] & 0x7F, val & 0x7F])


def on_physical(event, _data=None):
    try:
        _on_physical(event)
    except Exception:
        log.exception("Erreur en traitant un message de l'APC40 %s :", event[0] if event else "?")


def _on_physical(event):
    msg, _dt = event
    if not msg:
        return
    with lock:
        status = msg[0] & 0xF0
        note = msg[1] if len(msg) > 1 else None
        chan = (msg[0] & 0x0F) + 1
        if ST.learn is not None and time.time() - ST.learn["since"] > LEARN_TIMEOUT:
            ST.learn = None
        if ST.learn is not None and status == 0x90 and len(msg) > 2 and msg[2] > 0:
            # Mode "Apprendre" : cet appui sert a remplir canal/data, il n'est ni route ni
            # interprete comme un changement de page.
            target = ST.learn["target"]
            ST.learn = None
            ST.learn_result = {"target": target, "note": note, "channel": chan,
                               "id": (ST.learn_result or {}).get("id", 0) + 1}
            if target != "new" and 0 <= target < len(ST.pages):
                ST.pages[target]["note"], ST.pages[target]["channel"] = note, chan
            ST.log("apc40->appris", "Apprendre", msg)
            log.info("Apprendre : %s <- canal %d, data %d",
                     "nouvelle page" if target == "new" else "page '%s'" % ST.pages[target]["name"], chan, note)
            if target != "new":
                send_switch_leds()
                threading.Thread(target=save_config, daemon=True).start()
            return
        matched_switch = None
        if status in (0x90, 0x80):
            for i, p in enumerate(ST.pages):
                if p["note"] == note and p["channel"] == chan:
                    matched_switch = i
                    break
        if matched_switch is not None:
            # Changement de page : deja recu directement par Sweetlight depuis l'APC40 reel (pas
            # besoin de reemettre) - le pont note juste quelle page devient active, et reaffiche
            # d'un coup l'etat LED memorise de chaque pad de la grille pour cette page (sinon les
            # pads restent figes sur l'etat de la page precedente tant que Sweetlight ne retouche
            # pas chaque bouton individuellement).
            ST.current_page = matched_switch
            ST.log("apc40->observe", "Global (reel)", msg)
            log.info("Page active : %s", ST.pages[matched_switch]["name"])
            send_switch_leds()
            refresh_grid()
            if ST.mode == "v2":
                v2_forward(msg)
        elif status in (0x90, 0x80) and note is not None and GRID_NOTE_MIN <= note <= GRID_NOTE_MAX:
            name = ST.pages[ST.current_page]["name"] if ST.pages else "?"
            ST.log("apc40->page", name, msg)
            if ST.mode == "v2":
                v2_forward(msg)
            elif ST.pages:
                ST.pages[ST.current_page]["to_sw"].send_message(msg)
        else:
            # Faders (CC) et tout le reste : deja recus directement par Sweetlight depuis l'APC40
            # reel, rien a faire (v2 : TLC II n'ecoute que le port virtuel, on recopie).
            ST.log("apc40->observe", "Global (reel)", msg)
            if ST.mode == "v2":
                v2_forward(msg)


def list_ports(cls, tries=5):
    """Liste des ports MIDI. Un port qui disparait PENDANT la lecture (TLC II / Sweetlight qui se
    ferme, APC40 debranche) fait lever InvalidPortError a rtmidi : on relit quelques fois."""
    for i in range(tries):
        try:
            return cls().get_ports()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(0.3)


def apc_watcher(needle, poll_interval=4):
    """Tourne en permanence dans un thread a part : cherche/ouvre l'APC40 physique, et redetecte
    une deconnexion/reconnexion (rtmidi ne notifie pas les branchements/debranchements - on
    reinterroge periodiquement la liste des ports). Ne fait jamais sys.exit() : le serveur web doit
    rester joignable meme si l'APC40 n'est jamais trouve (LaunchAgent + interface de supervision).
    Une erreur pendant un tour est journalisee puis on recommence au tour suivant : avant, une
    InvalidPortError (port disparu pendant la lecture) tuait ce thread et l'APC40 n'etait plus
    jamais reconnecte, alors que l'interface web restait en ligne (constate 3 fois en octobre-novembre)."""
    first = True
    last_err = None
    while True:
        ST.watcher_beat = time.time()
        try:
            _watch_once(needle, poll_interval, first)
            first = False
            if last_err:
                log.info("Surveillance de l'APC40 retablie.")
            last_err = None
        except Exception as e:
            if repr(e) != last_err:   # pas la meme trace toutes les 4 s
                log.exception("Erreur pendant la surveillance de l'APC40 (nouvel essai dans %d s) :", poll_interval)
            last_err = repr(e)
        time.sleep(poll_interval)


def _watch_once(needle, poll_interval, first):
    in_ports, out_ports = list_ports(rtmidi.MidiIn), list_ports(rtmidi.MidiOut)
    ii, oi = find_port(in_ports, needle), find_port(out_ports, needle)
    if first:
        log.info("Ports MIDI vus au demarrage - entrees : %s | sorties : %s", in_ports or "aucune", out_ports or "aucune")
        if ii is None or oi is None:
            log.warning("APC40 introuvable (recherche de '%s' dans les noms ci-dessus) : branche-le, "
                        "le pont le detecte tout seul (verification toutes les %d s).", needle, poll_interval)
        first = False
    with lock:
        was_connected = ST.apc_connected
    if ii is not None and oi is not None:
        if not was_connected:
            try:
                real_in = rtmidi.MidiIn()
                real_in.open_port(ii)
                real_in.ignore_types(sysex=False, timing=False, active_sense=False)
                real_in.set_callback(on_physical)
                real_out = rtmidi.MidiOut()
                real_out.open_port(oi)
                with lock:
                    ST.real_in, ST.real_out = real_in, real_out
                    ST.apc_connected = True
                    ST.apc_port_name = in_ports[ii]
                    send_switch_leds()
                    refresh_grid()
                log.info("APC40 connecte : entree '%s', sortie '%s'", in_ports[ii], out_ports[oi])
            except Exception:
                log.exception("Impossible d'ouvrir l'APC40 ('%s') - un autre logiciel l'utilise-t-il en "
                              "exclusivite ? Nouvel essai dans %d s.", in_ports[ii], poll_interval)
    else:
        if was_connected:
            log.warning("APC40 deconnecte (debranche ?) - en attente de rebranchement.")
            with lock:
                old_in, old_out = ST.real_in, ST.real_out
                ST.real_in = ST.real_out = None
                ST.apc_connected = False
                ST.apc_port_name = None
            for h in (old_in, old_out):
                try:
                    if h: h.close_port()
                except Exception:
                    pass
    try:
        if ST.mode == "v1":
            load_led_defaults()    # relit live.ini s'il a change (Sweetlight l'a enregistre)
    except Exception:
        log.exception("Lecture des LED de repos dans le show Sweetlight impossible :")


# ===================== Serveur web =====================
HTML = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>APC40 Bridge</title>
<style>
body{font-family:-apple-system,sans-serif;background:#111;color:#eee;margin:0;padding:16px}
h1{font-size:18px}
h2{font-size:16px;margin:0 0 10px}
.row{display:flex;gap:16px;flex-wrap:wrap}
.box{background:#1c1c1c;border-radius:10px;padding:14px;flex:1;min-width:300px}
table{width:100%;border-collapse:collapse;font-size:14px}
th{font-size:12px;font-weight:600;color:#999;text-transform:uppercase;letter-spacing:.04em}
td,th{padding:7px 8px;text-align:left;border-bottom:1px solid #2c2c2c}
td.num{color:#888;width:24px}
td.dev{color:#888;width:56px}
tbody tr.active{background:#1f3d2a}
tbody tr.active td.name::after{content:"active";margin-left:8px;font-size:11px;color:#7f7;border:1px solid #3a6;border-radius:8px;padding:1px 6px}
input{background:#222;color:#eee;border:1px solid #444;border-radius:6px;padding:6px 8px;font-size:14px;box-sizing:border-box}
input:focus{outline:none;border-color:#2a6;box-shadow:0 0 0 2px #2a64}
input.small{width:64px}
input.name{width:100%;min-width:120px}
button{color:#fff;border:none;border-radius:6px;padding:7px 14px;cursor:pointer;font-size:13px;white-space:nowrap}
button.add{background:#2a6}
button.add:hover{background:#3b7}
button.danger{background:transparent;color:#f88;border:1px solid #733}
button.danger:hover{background:#a33;color:#fff}
button.learn{background:#333;color:#ddd;border:1px solid #555}
button.learn:hover{background:#444}
button.learn.on{background:#c80;color:#111;border-color:#fb3;animation:pulse 1s infinite}
@keyframes pulse{50%{opacity:.6}}
tr.learning{outline:2px solid #fb3;outline-offset:-2px}
td.acts{white-space:nowrap;text-align:right}
td.acts button{margin-left:6px}
input.flash{animation:flash 1.2s}
@keyframes flash{0%{background:#fb3;color:#111}100%{background:#222}}
button.sw{background:#222;border:1px solid #444;color:#eee;padding:5px 9px;display:inline-flex;align-items:center;gap:6px;min-width:64px}
button.sw:hover{border-color:#888}
.dot{width:14px;height:14px;border-radius:50%;display:inline-block;border:1px solid #555;flex:none}
select{background:#222;color:#eee;border:1px solid #444;border-radius:6px;padding:6px;font-size:13px}
#palette{position:fixed;display:none;z-index:10;background:#1a1a1a;border:1px solid #555;border-radius:10px;padding:10px;box-shadow:0 8px 30px #000a}
#palette .ph{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#aaa;margin-bottom:8px;gap:12px}
#palette .grid{display:grid;grid-template-columns:repeat(16,22px);gap:3px}
#palette .grid div{width:22px;height:22px;border-radius:4px;cursor:pointer;border:1px solid #333;box-sizing:border-box}
#palette .grid div:hover{outline:2px solid #fff}
#palette .grid div.cur{outline:2px solid #fb3}
#palette .info{font-size:12px;color:#ddd;margin-top:8px;min-height:16px}
tfoot tr.newrow td{border-bottom:none;padding-top:12px}
tfoot tr.newrow{background:#181f1a}
tfoot td.hint{font-size:12px;color:#888;padding-top:2px}
.log{max-height:400px;overflow:auto;font-family:monospace;font-size:11px}
.log div.in{color:#7c7}
.log div.out{color:#79f}
#apcstatus{display:inline-block;padding:3px 10px;border-radius:12px;font-size:12px;margin-left:10px}
#apcstatus.ok{background:#264;color:#7f7}
#apcstatus.ko{background:#422;color:#f77}
#modebox{margin:0 0 16px;display:flex;gap:18px;flex-wrap:wrap;align-items:center;background:#1c1c1c;border-radius:10px;padding:12px 14px;font-size:14px}
#modebox label{cursor:pointer}
#modeinfo{font-size:12px;color:#fb3}
body.v2 #pages tfoot,body.v2 #pages td.acts,body.v2 #pages th:last-child,body.v2 #pages td.dev,body.v2 #pages th:nth-child(3){display:none}
body.v2 #pages tbody{pointer-events:none}
#vbox{margin:0 0 16px}
#vbox h2 span{font-weight:400;color:#7f7;margin-left:6px}
#vapc{display:grid;grid-template-columns:repeat(8,minmax(0,1fr)) minmax(0,.8fr);gap:6px;max-width:760px;user-select:none;-webkit-user-select:none}
.pad{aspect-ratio:1.35;border-radius:6px;background:#000;border:1px solid #333;display:flex;align-items:center;justify-content:center;
  text-align:center;font-size:10px;line-height:1.15;padding:3px;box-sizing:border-box;overflow:hidden;word-break:break-word;cursor:pointer;touch-action:none;transition:transform .05s}
.pad.down{transform:scale(.92);outline:2px solid #fff}
.pad.side{border-radius:50%;aspect-ratio:1;max-width:46px;justify-self:center;align-self:center;width:100%;font-size:0}
.pad.stop{aspect-ratio:2.2;margin-top:8px;font-size:10px}
.pad.pg{border-color:#888}
.pad.blink{animation:pulse .6s infinite}
#vfaders{display:flex;flex-wrap:wrap;gap:10px 18px;margin-top:14px;max-width:760px}
#vfaders label{display:flex;flex-direction:column;font-size:12px;color:#bbb;gap:4px;min-width:140px;flex:1}
#vfaders input{padding:0;accent-color:#2a6}
#vhint{font-size:12px;color:#888;margin-top:10px;max-width:760px}
#vextra{max-width:760px;margin-top:8px}
#vextra .trk{display:grid;grid-template-columns:repeat(8,minmax(0,1fr)) minmax(0,.8fr);gap:6px;margin-top:6px}
#vextra .btn{border-radius:5px;background:#222;border:1px solid #444;color:#ccc;font-size:10px;text-align:center;padding:4px 2px;cursor:pointer;user-select:none;touch-action:none}
#vextra .btn.down{background:#e8a000;color:#111;border-color:#fff}
#vextra .lbl{font-size:10px;color:#888;align-self:center}
#vextra .fd{display:flex;flex-direction:column;align-items:center;font-size:10px;color:#bbb;gap:3px;min-width:0}
#vextra .fd input{writing-mode:vertical-lr;direction:rtl;height:110px;width:24px;accent-color:#2a6;padding:0}
#vextra .kn{display:flex;flex-direction:column;font-size:10px;color:#bbb;gap:2px;min-width:0;overflow:hidden}
#vextra .kn input{width:100%;padding:0;accent-color:#68f}
#vextra h3{font-size:12px;color:#999;margin:12px 0 2px;font-weight:600;text-transform:uppercase;letter-spacing:.04em}
#vextra .bar{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
#vextra .bar .btn{min-width:58px}
</style></head><body>
<h1>APC40 Bridge - SweetLight <span id="apcstatus">...</span></h1>
<div id="started" style="font-size:12px;color:#fb3;margin:-6px 0 12px"></div>
<div id="modebox"><b>Logiciel :</b>
<label><input type="radio" name="mode" value="v1" onchange="setMode('v1')"> TheLightingController v1 / Sweetlight</label>
<label><input type="radio" name="mode" value="v2" onchange="setMode('v2')"> TheLightingController II</label>
<span id="modeinfo"></span></div>
<div class="box" id="vbox"><h2>APC40 virtuel — page <span id="vpage"></span></h2>
<div id="vapc"></div><div id="vextra"></div><div id="vfaders"></div><div id="vhint"></div></div>
<div class="row">
<div class="box">
<h2>Pages</h2>
<table id="pages">
<thead><tr><th>#</th><th>Page</th><th>Device</th><th>Canal</th><th>Data</th><th>Data On</th><th>Data Off</th><th></th></tr></thead>
<tbody></tbody>
<tfoot>
<tr class="newrow">
<td class="num" id="newnum"></td>
<td><input id="newname" class="name" placeholder="Nouvelle page" autocomplete="off"></td>
<td class="dev" id="newdev"></td>
<td><input id="newchan" class="small" type="number" min="1" max="16"></td>
<td><input id="newnote" class="small" type="number" min="0" max="127" value="52"></td>
<td><input id="newon" type="hidden" value="1"><span id="newon-ui"></span></td>
<td><input id="newoff" type="hidden" value="0"><span id="newoff-ui"></span></td>
<td class="acts"><button class="learn" id="learn-new" onclick="learn('new')">Apprendre</button><button class="add" onclick="addPage()">+ Ajouter</button></td>
</tr>
<tr><td></td><td colspan="7" class="hint" id="adderr">Nom de la page, puis Apprendre (appuie sur le bouton de l'APC40 qui affichera la page) et + Ajouter.</td></tr>
</tfoot>
</table>
</div>
<div class="box">
<h2>Journal MIDI (derniers messages)</h2>
<div class="log" id="log"></div>
</div>
</div>
<div id="palette"><div class="ph"><span id="paltitle"></span><button class="learn" onclick="closePal()">Fermer</button></div>
<div class="grid" id="palgrid"></div><div class="info" id="palinfo">Survole une couleur, clique pour la choisir.</div></div>
<script>
// Palette Akai des pads RGB : index = velocity = Data On/Off.
const PAL = __PALETTE__;
const isRGB = n => (n >= 0 && n <= 39) || (n >= 82 && n <= 86);
// Boutons a LED simple : Clip Stop (52) a aussi le clignotement, les autres seulement on/off.
const singleOpts = n => n === 52 ? [[0,'Éteint'],[1,'Allumé'],[2,'Clignote']] : [[0,'Éteint'],[1,'Allumé']];
// Cellule Data On / Data Off : nuancier si pad RGB, sinon liste deroulante. `attrs` dit ou ecrire
// le choix : data-row/data-key (page existante) ou data-input (ligne d'ajout).
function ledCell(note, v, attrs){
  if(isRGB(note)){
    const [hex, name] = PAL[v] || ['000000', '?'];
    return `<button class="sw" ${attrs} title="${v} · ${name}" onclick="openPal(this)"><span class="dot" style="background:#${hex}"></span>${v}</button>`;
  }
  const opts = singleOpts(note);
  if(!opts.some(o => o[0] === v)) opts.push([v, String(v)]);
  return `<select ${attrs} onchange="pickLed(this, parseInt(this.value))">` +
    opts.map(([val, lab]) => `<option value="${val}"${val === v ? ' selected' : ''}>${lab}</option>`).join('') + '</select>';
}
let palBtn = null;
function openPal(btn){
  palBtn = btn;
  const cur = parseInt(btn.textContent), key = btn.dataset.key || (btn.dataset.input === 'newon' ? 'data_on' : 'data_off');
  $('paltitle').textContent = (key === 'data_on' ? 'Data On' : 'Data Off') + ' — couleur du pad';
  $('palgrid').innerHTML = PAL.map(([hex, name], i) =>
    `<div style="background:#${hex}" class="${i === cur ? 'cur' : ''}" title="${i} · ${name} · #${hex}"
      onmouseenter="$('palinfo').textContent='${i} · ${name} · #${hex}'" onclick="pickLed(palBtn, ${i})"></div>`).join('');
  const p = $('palette'), r = btn.getBoundingClientRect();
  p.style.display = 'block';
  p.style.left = Math.max(8, Math.min(r.left, innerWidth - p.offsetWidth - 8)) + 'px';
  p.style.top = (r.bottom + 6 + p.offsetHeight > innerHeight ? Math.max(8, r.top - p.offsetHeight - 6) : r.bottom + 6) + 'px';
}
function closePal(){ $('palette').style.display = 'none'; palBtn = null; }
document.addEventListener('mousedown', e => {
  if(palBtn && !$('palette').contains(e.target) && e.target.closest('button.sw') !== palBtn) closePal();
});
function pickLed(el, v){
  if(el.dataset.input){ $(el.dataset.input).value = v; $(el.dataset.input).dataset.touched = '1'; renderNewLeds(); }
  else rebind(parseInt(el.dataset.row), el.dataset.key, v);
  if(el === palBtn) closePal();
}
function renderNewLeds(){
  const note = parseInt($('newnote').value);
  // Valeurs par defaut adaptees au type de bouton tant que l'utilisateur n'a rien choisi.
  if(!$('newon').dataset.touched) $('newon').value = isRGB(note) ? 21 : 1;
  if(!$('newoff').dataset.touched) $('newoff').value = 0;
  $('newon-ui').innerHTML = ledCell(note, parseInt($('newon').value), 'data-input="newon"');
  $('newoff-ui').innerHTML = ledCell(note, parseInt($('newoff').value), 'data-input="newoff"');
}
const $ = id => document.getElementById(id);
const HINT = $('adderr').textContent;
let lastSig = '', lastLearnId = null, learnWanted = null, apcConnected = false;
function esc(s){ const d = document.createElement('div'); d.textContent = s; return d.innerHTML; }
async function refresh(){
  const r = await fetch('/state'); const s = await r.json();
  if(!modePending){ document.querySelectorAll('input[name=mode]').forEach(i => i.checked = i.value === s.mode); }
  else if(s.mode === modePending){ modePending = null; $('modeinfo').textContent = 'Mode change : relance le logiciel de lumiere pour qu\\'il retrouve ses ports MIDI.'; }
  document.body.classList.toggle('v2', s.mode === 'v2');
  const st = $('apcstatus');
  apcConnected = s.apc_connected;
  if(!s.watcher_ok){ st.textContent = 'Surveillance de l\\'APC40 bloquee - relance start.command'; st.className='ko'; }
  else if(s.apc_connected){ st.textContent = 'APC40 connecte (' + s.apc_port_name + ')'; st.className='ok'; }
  else { st.textContent = 'APC40 non detecte - branche-le et attends quelques secondes (l\\'APC40 virtuel ci-dessous marche sans)'; st.className='ko'; }
  $('started').textContent = s.iac ? '' : 'Pont demarre le ' + s.started + ' : si le logiciel de lumiere (TLC II, grandMA3...) tournait deja avant, ' +
    'il ecoute encore les anciens ports SweetLight2-IN / -LED -> re-selectionne-les dans ses reglages MIDI (ou relance-le).';
  renderVirtual(s);
  // Ne reconstruit le tableau que s'il a change, et jamais pendant qu'on tape dans une case
  // (sinon la saisie est effacee toutes les 500 ms).
  const tb = document.querySelector('#pages tbody');
  const sig = JSON.stringify([s.pages, s.current_page, s.learn && s.learn.target]);
  const f = document.activeElement, typing = f && (f.tagName === 'INPUT' || f.tagName === 'SELECT') && tb.contains(f);
  if(sig !== lastSig && !typing){
    lastSig = sig; tb.innerHTML = '';
    s.pages.forEach((p,i)=>{
      const tr = document.createElement('tr');
      const learning = s.learn && s.learn.target === i;
      tr.className = (i===s.current_page ? 'active' : '') + (learning ? ' learning' : '');
      const f = (k, lo, hi) => `<td><input class="small" type="number" min="${lo}" max="${hi}" value="${p[k]}" onchange="rebind(${i},'${k}',this.value)"></td>`;
      const led = k => `<td>${ledCell(p.note, p[k], `data-row="${i}" data-key="${k}"`)}</td>`;
      tr.innerHTML = `<td class="num">${i+1}</td><td class="name">${esc(p.name)}</td><td class="dev">${p.device}</td>
        ${f('channel',1,16)}${f('note',0,127)}${led('data_on')}${led('data_off')}
        <td class="acts"><button class="learn${learning ? ' on' : ''}" onclick="learn(${i})">${learning ? 'Appuie sur l’APC40…' : 'Apprendre'}</button><button class="danger" onclick="removePage(${i})">Retirer</button></td>`;
      tb.appendChild(tr);
    });
  }
  $('newnum').textContent = s.pages.length + 1;
  if(!$('newon-ui').contains(document.activeElement) && !$('newoff-ui').contains(document.activeElement) && !palBtn) renderNewLeds();
  $('newdev').textContent = s.next_device;
  if(!$('newchan').dataset.touched) $('newchan').value = Math.min(16, s.pages.length + 1);
  // Apprendre : bouton de la ligne d'ajout + resultat (remplit les cases de la ligne d'ajout)
  const ln = $('learn-new'), lnOn = s.learn && s.learn.target === 'new';
  ln.className = 'learn' + (lnOn ? ' on' : '');
  ln.textContent = lnOn ? "Appuie sur l'APC40… (" + s.learn.remaining + ' s)' : 'Apprendre';
  document.querySelector('tfoot tr.newrow').classList.toggle('learning', !!lnOn);
  const lr = s.learn_result;
  if(lr && lr.id !== lastLearnId){
    if(lastLearnId !== null){
      if(lr.target === 'new'){
        $('newnote').value = lr.note; $('newchan').value = lr.channel; $('newchan').dataset.touched = '1';
        ['newnote','newchan'].forEach(id => { $(id).classList.remove('flash'); void $(id).offsetWidth; $(id).classList.add('flash'); });
      }
      showErr('');
      $('adderr').textContent = 'Appris : canal ' + lr.channel + ', data ' + lr.note + '.';
    }
    lastLearnId = lr.id;
  } else if(lastLearnId === null) lastLearnId = lr ? lr.id : 0;
  if(learnWanted && !s.learn && !(lr && lr.id !== learnWanted.prevId)){ learnWanted = null; showErr('Rien recu de l’APC40 : apprentissage annule.'); }
  if(learnWanted && lr && lr.id !== learnWanted.prevId) learnWanted = null;
  const log = $('log'); log.innerHTML='';
  s.events.forEach(e=>{
    const d = document.createElement('div');
    d.className = e.dir.startsWith('apc40') ? 'in' : 'out';
    d.textContent = `${e.t} [${e.device}] ${e.dir} ${e.kind} ch${e.channel} note=${e.note} val=${e.value}`;
    log.appendChild(d);
  });
}
// ---------- APC40 virtuel : meme disposition que l'APC40 mkII ----------
// Grille : rangee du haut = notes 32-39 ... rangee du bas = 0-7 ; a droite Scene Launch 82-86 ;
// dessous les 8 Clip Stop (note 52, canaux 1-8) et Stop All Clips (81).
const vpads = [];
function buildVirtual(){
  const box = $('vapc');
  const mk = (note, ch, cls) => {
    const d = document.createElement('div');
    d.className = 'pad ' + cls; d.dataset.note = note; d.dataset.ch = ch;
    d.addEventListener('pointerdown', e => { e.preventDefault(); d.setPointerCapture(e.pointerId); d.classList.add('down'); vpress(note, ch, true); });
    const up = () => { if(!d.classList.contains('down')) return; d.classList.remove('down'); vpress(note, ch, false); };
    d.addEventListener('pointerup', up); d.addEventListener('pointercancel', up);
    d.addEventListener('contextmenu', e => e.preventDefault());
    box.appendChild(d); vpads.push(d);
  };
  for(let r = 0; r < 5; r++){
    for(let c = 0; c < 8; c++) mk((4 - r) * 8 + c, 1, 'grid');
    mk(82 + r, 1, 'side');
  }
  for(let c = 0; c < 8; c++) mk(52, c + 1, 'stop');
  mk(81, 1, 'stop');
}
// ---------- Le reste de l'APC40 mkII (carte MIDI Akai) : boutons de piste, molettes, faders, transport ----------
// Tout part par /virtual/press (notes) et /virtual/cc (CC) : le pont les traite comme l'APC40 physique.
let vextraBuilt = false;
function vbtn(parent, label, note, ch, title){
  const d = document.createElement('div');
  d.className = 'btn'; d.textContent = label; d.title = (title || label) + ' — note ' + note + ', canal ' + ch;
  d.addEventListener('pointerdown', e => { e.preventDefault(); d.setPointerCapture(e.pointerId); d.classList.add('down'); vpress(note, ch, true); });
  const up = () => { if(!d.classList.contains('down')) return; d.classList.remove('down'); vpress(note, ch, false); };
  d.addEventListener('pointerup', up); d.addEventListener('pointercancel', up);
  parent.appendChild(d);
}
function vrange(parent, cls, label, ch, cc){
  const l = document.createElement('label');
  l.className = cls; l.dataset.key = ch + ':' + cc;
  l.innerHTML = `<span>${esc(label)}</span><input type="range" min="0" max="127" value="0">`;
  l.title = 'canal ' + ch + ', CC' + cc;
  l.querySelector('input').addEventListener('input', e => vcc({channel: ch, cc}, +e.target.value));
  parent.appendChild(l);
}
function buildExtra(){
  const box = $('vextra'); box.innerHTML = '';
  const sec = (t) => { const h = document.createElement('h3'); h.textContent = t; box.appendChild(h); };
  const grid = () => { const g = document.createElement('div'); g.className = 'trk'; box.appendChild(g); return g; };
  sec('Boutons de piste (canal = piste 1-8)');
  [['Select', 51], ['Activator', 50], ['Solo', 49], ['Rec arm', 48], ['A | B', 66]].forEach(([n, note]) => {
    const g = grid();
    for(let c = 1; c <= 8; c++) vbtn(g, n + ' ' + c, note, c);
    if(note === 51) vbtn(g, 'Master', 80, 1, 'Master track select'); else { const x = document.createElement('div'); g.appendChild(x); }
  });
  sec('Faders (CC7 canaux 1-8, Master CC14)');
  let g = grid();
  for(let c = 1; c <= 8; c++) vrange(g, 'fd', 'Fader ' + c, c, 7);
  vrange(g, 'fd', 'Master', 1, 14);
  sec('Molettes de piste (CC48-55) et device (CC16-23), canal 1');
  g = grid(); for(let i = 0; i < 8; i++) vrange(g, 'kn', 'Piste ' + (i + 1), 1, 48 + i);
  g = grid(); for(let i = 0; i < 8; i++) vrange(g, 'kn', 'Device ' + (i + 1), 1, 16 + i);
  sec('Crossfader (CC15) / Tempo (CC13) / Cue level (CC47)');
  g = document.createElement('div'); g.className = 'bar'; box.appendChild(g);
  vrange(g, 'kn', 'Crossfader', 1, 15);
  const rel = (lab, cc, v) => { const d = document.createElement('div'); d.className = 'btn'; d.textContent = lab;
    d.title = 'encodeur relatif : CC' + cc + ' = ' + v; d.addEventListener('click', () => vcc({channel: 1, cc}, v)); g.appendChild(d); };
  rel('Tempo −', 13, 127); rel('Tempo +', 13, 1); rel('Cue −', 47, 127); rel('Cue +', 47, 1);
  sec('Device / navigation / transport (canal 1)');
  g = document.createElement('div'); g.className = 'bar'; box.appendChild(g);
  [['Shift', 98], ['Bank', 103], ['Bank ↑', 94], ['Bank ↓', 95], ['Bank ←', 97], ['Bank →', 96],
   ['Pan', 87], ['Sends', 88], ['User', 89], ['Device ←', 58], ['Device →', 59], ['Dev. bank ←', 60],
   ['Dev. bank →', 61], ['Device on/off', 62], ['Device lock', 63], ['Clip/Dev view', 64], ['Detail view', 65],
   ['Play', 91], ['Record', 93], ['Session', 102], ['Metronome', 90], ['Tap tempo', 99], ['Nudge −', 100],
   ['Nudge +', 101]].forEach(([n, note]) => vbtn(g, n, note, 1));
  vextraBuilt = true;
}
// noms des faders/molettes utilises par le show (projet Boards en v2)
function labelExtra(faders){
  $('vextra').querySelectorAll('label[data-key]').forEach(l => {
    const f = faders.find(f => (f.channel + ':' + f.cc) === l.dataset.key);
    const sp = l.querySelector('span');
    if(!sp.dataset.base) sp.dataset.base = sp.textContent;
    sp.textContent = f ? f.name.replace(/_/g, ' ') : sp.dataset.base;
    l.style.color = f ? '#7f7' : '';
  });
}
function vpress(note, channel, on){
  fetch('/virtual/press', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({note, channel, on})})
    .then(() => setTimeout(() => refresh().catch(() => {}), 120)).catch(() => {});
}
const lum = hex => { const v = parseInt(hex, 16); return 0.3 * (v >> 16) + 0.59 * ((v >> 8) & 255) + 0.11 * (v & 255); };
let fadersSig = '';
function renderVirtual(s){
  if(!vpads.length) buildVirtual();
  const cur = s.pages[s.current_page];
  $('vpage').textContent = cur ? cur.name : '-';
  vpads.forEach(d => {
    const note = +d.dataset.note, ch = +d.dataset.ch;
    let vel = 0, label = '';
    d.classList.remove('pg', 'blink');
    if(note <= 39){ vel = s.grid[note] || 0; label = (s.labels[note] || '').replace(/_/g, ' '); }
    else {
      const i = s.pages.findIndex(p => p.note === note && p.channel === ch);
      if(i >= 0){ const p = s.pages[i]; vel = i === s.current_page ? p.data_on : p.data_off; label = p.name; d.classList.add('pg'); }
    }
    let bg = '#000';
    if(isRGB(note)) bg = '#' + (PAL[vel] || PAL[0])[0];
    else if(vel > 0){ bg = '#e8a000'; if(vel === 2) d.classList.add('blink'); }
    d.style.background = bg;
    d.style.color = lum(bg.slice(1)) > 140 ? '#111' : '#ddd';
    d.title = (label ? label + ' — ' : '') + 'note ' + note + ', canal ' + ch;
    if(d.textContent !== label) d.textContent = label;
  });
  // Faders : ceux du projet Boards (v2) ; en v1 Sweetlight lit les faders directement sur l'APC40.
  if(!vextraBuilt) buildExtra();
  const sig = JSON.stringify(s.faders);
  if(sig !== fadersSig){
    fadersSig = sig;
    labelExtra(s.faders);
    const std = k => /^([1-8]):7$|^1:(14|15|1[6-9]|2[0-3]|4[89]|5[0-5])$/.test(k);
    $('vfaders').innerHTML = s.faders.map((f, i) => std(f.channel + ':' + f.cc) ? '' :
      `<label>${esc(f.name)} <small>(canal ${f.channel}, CC${f.cc})</small><input type="range" min="0" max="127" value="0" data-i="${i}"></label>`).join('');
    $('vfaders').querySelectorAll('input').forEach(inp => inp.addEventListener('input', () => vcc(s.faders[+inp.dataset.i], +inp.value)));
  }
  $('vhint').textContent = s.mode === 'v2'
    ? 'Clique (ou maintiens, pour les boutons flash) : c\\'est exactement comme appuyer sur l\\'APC40. Clip Stop / Scene Launch changent de page.'
    : 'Clique (ou maintiens, pour les boutons flash) : les pads partent vers la page active comme depuis l\\'APC40. ' +
      'Mode v1 : Sweetlight lit les boutons de page et les faders directement sur l\\'APC40 physique - un clic sur un bouton de page ' +
      'change la page routee par le pont, mais pas l\\'onglet affiche par Sweetlight.';
}
// Faders : un seul envoi en vol, on envoie toujours la derniere valeur.
const ccState = {};
function vcc(f, value){
  const k = f.channel + ':' + f.cc, st = ccState[k] || (ccState[k] = {busy: false, next: null});
  st.next = value;
  if(st.busy) return;
  const send = () => {
    if(st.next === null){ st.busy = false; return; }
    const v = st.next; st.next = null; st.busy = true;
    fetch('/virtual/cc', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({channel: f.channel, cc: f.cc, value: v})})
      .catch(() => {}).finally(send);
  };
  send();
}
let modePending = null;
async function setMode(mode){
  modePending = mode; $('modeinfo').textContent = 'Changement de mode...';
  try { await fetch('/mode', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({mode})}); }
  catch(e) { modePending = null; $('modeinfo').textContent = 'Echec : ' + e.message; }
  lastSig = '';
}
function showErr(msg){ const e = $('adderr'); e.textContent = msg || HINT; e.style.color = msg ? '#f77' : ''; }
async function addPage(){
  const name = $('newname').value.trim();
  const note = parseInt($('newnote').value), channel = parseInt($('newchan').value);
  const data_on = parseInt($('newon').value), data_off = parseInt($('newoff').value);
  if(!name){ showErr('Donne un nom a la page.'); $('newname').focus(); return; }
  if(!(note >= 0 && note <= 127)){ showErr('Note entre 0 et 127.'); $('newnote').focus(); return; }
  if(!(channel >= 1 && channel <= 16)){ showErr('Canal entre 1 et 16.'); $('newchan').focus(); return; }
  if(!(data_on >= 0 && data_on <= 127 && data_off >= 0 && data_off <= 127)){ showErr('Data On / Off entre 0 et 127.'); return; }
  try {
    const r = await fetch('/pages/add', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name, note, channel, data_on, data_off})});
    const j = await r.json();
    if(!r.ok || !j.ok) throw new Error(j.error || ('HTTP ' + r.status));
  } catch(e) { showErr('Ajout impossible : ' + e.message); return; }
  showErr(''); $('newname').value = ''; $('newnote').value = 52;
  ['newchan','newon','newoff'].forEach(id => delete $(id).dataset.touched); renderNewLeds();
  $('newname').focus(); refresh();
}
async function removePage(i){
  await fetch('/pages/remove', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({index:i})});
  lastSig = ''; refresh();
}
async function learn(target){
  // Re-cliquer sur le bouton qui clignote annule.
  const cancel = learnWanted && learnWanted.target === target;
  if(!cancel && !apcConnected){ showErr("APC40 non detecte : branche-le pour utiliser Apprendre."); return; }
  learnWanted = cancel ? null : {target, prevId: lastLearnId};
  await fetch('/pages/learn', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({target: cancel ? null : target})});
  if(!cancel) { showErr(''); $('adderr').textContent = "Appuie sur le bouton de l'APC40 a associer..."; }
  lastSig = ''; refresh();
}
async function rebind(i, key, value){
  const body = {index:i}; body[key] = parseInt(value);
  await fetch('/pages/bind', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  lastSig = ''; refresh();
}
$('newchan').addEventListener('input', () => { $('newchan').dataset.touched = '1'; });
document.querySelector('tfoot').addEventListener('keydown', e => { if(e.key === 'Enter') addPage(); });
setInterval(() => refresh().catch(() => {}), 500); refresh().catch(() => {});
</script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass  # silence les logs http par defaut

    def _json(self, obj, code=200):
        if getattr(self, "_req", None):  # action de l'interface (POST) : tracee dans le journal
            path, data = self._req
            (log.info if code < 400 else log.warning)("Interface web : %s %s -> %s %s", path,
                                                      json.dumps(data, ensure_ascii=False), code,
                                                      json.dumps(obj, ensure_ascii=False))
        body = json.dumps(obj).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/':
            body = HTML.replace('__PALETTE__', json.dumps(APC_PALETTE, ensure_ascii=False)).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == '/state':
            with lock:
                grid, labels = page_view(ST.pages[ST.current_page]) if ST.pages else ([0] * 40, {})
                self._json({
                    "grid": grid, "labels": labels, "faders": ST.faders,
                    "watcher_ok": time.time() - ST.watcher_beat < 30,
                    "started": STARTED, "iac": ST.iac,
                    "mode": ST.mode,
                    "current_page": ST.current_page,
                    "pages": [{"name": p["name"], "device": p["device"], "note": p["note"],
                               "channel": p["channel"], "data_on": p["data_on"],
                               "data_off": p["data_off"], "sl_device": p.get("sl_device", p["device"])}
                              for p in ST.pages],
                    "events": list(ST.events),
                    "apc_connected": ST.apc_connected,
                    "apc_port_name": ST.apc_port_name,
                    "next_device": ST.next_device,
                    "learn": ({"target": ST.learn["target"],
                               "remaining": max(0, int(LEARN_TIMEOUT - (time.time() - ST.learn["since"])))}
                              if ST.learn and time.time() - ST.learn["since"] <= LEARN_TIMEOUT else None),
                    "learn_result": ST.learn_result,
                })
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        try:
            data = json.loads(self.rfile.read(length) or b'{}')
        except Exception:
            data = {}
        self._req = (self.path, data)
        if self.path == '/mode':
            mode = data.get("mode")
            if mode not in ("v1", "v2"):
                self._json({"ok": False, "error": "mode inconnu"}, 400)
                return
            if mode == ST.mode:
                self._json({"ok": True, "changed": False})
                return
            try:
                write_mode(mode)
            except Exception as e:
                log.exception("Ecriture du mode impossible :")
                self._json({"ok": False, "error": str(e)}, 500)
                return
            self._json({"ok": True, "changed": True})
            threading.Timer(0.3, restart_self).start()
        elif self.path in ('/virtual/press', '/virtual/cc'):
            # APC40 virtuel : {"note", "channel" (1-16), "on": bool} ou {"cc", "channel", "value"}
            try:
                ch = int(data.get("channel", 1))
                if not 1 <= ch <= 16:
                    raise ValueError
                if self.path == '/virtual/press':
                    note = int(data["note"])
                    msg = [0x90 | (ch - 1), note, 127] if data.get("on") else [0x80 | (ch - 1), note, 0]
                else:
                    msg = [0xB0 | (ch - 1), int(data["cc"]), max(0, min(127, int(data["value"])))]
                if not 0 <= msg[1] <= 127:
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                self.send_response(400); self.end_headers()
                return
            virtual_press(msg)
            self.send_response(204); self.end_headers()   # pas de _json : pas de ligne de journal par appui
        elif self.path.startswith('/pages/') and ST.mode != "v1":
            self._json({"ok": False, "error": "pages du projet Boards en mode v2 : non modifiables ici"}, 409)
        elif self.path == '/pages/add':
            name = str(data.get("name", "")).strip()
            try:
                note = int(data.get("note", DEFAULT_SWITCH_NOTE))
                channel = int(data["channel"]) if data.get("channel") is not None else None
                d_on = int(data.get("data_on", DEFAULT_DATA_ON))
                d_off = int(data.get("data_off", DEFAULT_DATA_OFF))
            except (TypeError, ValueError):
                self._json({"ok": False, "error": "valeurs invalides"}, 400)
                return
            if (not name or not 0 <= note <= 127 or (channel is not None and not 1 <= channel <= 16)
                    or not 0 <= d_on <= 127 or not 0 <= d_off <= 127):
                self._json({"ok": False, "error": "nom vide, data/data on/off hors 0-127 ou canal hors 1-16"}, 400)
                return
            try:
                idx = add_page(name, note=note, channel=channel, data_on=d_on, data_off=d_off)
            except Exception as e:
                log.exception("Echec de la creation de la page '%s' (ports MIDI virtuels) :", name)
                self._json({"ok": False, "error": str(e)}, 500)
                return
            self._json({"ok": True, "index": idx})
        elif self.path == '/pages/learn':
            # {"target": index de page | "new"} lance l'apprentissage ; {"target": null} l'annule.
            target = data.get("target")
            with lock:
                if target is None:
                    ST.learn = None
                    ok = True
                else:
                    ok = target == "new" or (isinstance(target, int) and 0 <= target < len(ST.pages))
                    if ok:
                        ST.learn = {"target": target, "since": time.time()}
            self._json({"ok": ok, "apc_connected": ST.apc_connected}, 200 if ok else 400)
        elif self.path == '/pages/remove':
            ok = remove_page(int(data.get("index", -1)))
            self._json({"ok": ok})
        elif self.path == '/pages/bind':
            with lock:
                i = int(data.get("index", -1))
                ok = 0 <= i < len(ST.pages)
                if ok:
                    p = ST.pages[i]
                    if ST.real_out is not None:  # eteint l'ancien bouton avant de changer
                        ST.real_out.send_message([0x90 | (p["channel"] - 1), p["note"], p["data_off"]])
                    for k, lo, hi in (("note", 0, 127), ("channel", 1, 16), ("data_on", 0, 127), ("data_off", 0, 127)):
                        if k in data:
                            p[k] = max(lo, min(hi, int(data[k])))
                    send_switch_leds()
            if ok: save_config()
            self._json({"ok": ok}, 200 if ok else 400)
        else:
            self._json({"error": "not found"}, 404)


def check_port_free(port):
    """macOS laisse ouvrir '::' sur un port qu'un autre programme tient deja sur 127.0.0.1 : le pont
    demarrerait, mais http://localhost:<port> arriverait chez l'autre programme. On teste donc
    explicitement 127.0.0.1 et ::1 avant d'ouvrir le serveur."""
    for family, addr in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        sock = socket.socket(family, socket.SOCK_STREAM)
        # SO_REUSEADDR : ignore les connexions TIME_WAIT laissees par l'instance precedente, mais
        # refuse toujours un port ou un autre programme ECOUTE deja sur cette adresse.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((addr, port))
        except OSError as e:
            raise OSError(e.errno, "%s:%d deja pris (%s)" % (addr, port, e.strerror))
        finally:
            sock.close()


class DualStackServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            return  # le navigateur (ou start.command) a raccroche avant la reponse : sans gravite
        log.error("Erreur en traitant une requete de l'interface web (%s) :\n%s",
                  client_address[0], traceback.format_exc().rstrip())

    # Ecoute en IPv6 ET IPv4 : "localhost" peut se resoudre en ::1 (Safari...), pas seulement 127.0.0.1.
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def main_runloop_pump():
    """macOS : la liste des ports MIDI (CoreMIDI) d'un programme ne se met a jour - APC40 branche
    ou debranche apres le demarrage - que si la boucle d'evenements du thread principal tourne (les
    ports virtuels du pont y sont crees). Un simple sleep la bloque : l'APC40 branche apres coup
    n'etait jamais vu. On fait donc tourner CFRunLoop 1 s a la fois. Ailleurs : simple sleep."""
    if sys.platform != "darwin":
        return lambda: time.sleep(1)
    try:
        import ctypes
        cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        mode = ctypes.c_void_p.in_dll(cf, "kCFRunLoopDefaultMode")
        cf.CFRunLoopRunInMode.restype = ctypes.c_int32
        cf.CFRunLoopRunInMode.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_bool]

        def pump():
            # rend la main tout de suite s'il n'y a rien a traiter (aucune source) : on dort alors
            if cf.CFRunLoopRunInMode(mode, 1.0, False) in (1, 2):   # Finished / Stopped
                time.sleep(1)
        return pump
    except Exception as e:
        log.warning("Boucle d'evenements macOS indisponible (%s) : un APC40 branche apres le "
                    "demarrage ne sera vu qu'au prochain redemarrage du pont.", e)
        return lambda: time.sleep(1)


def setup_v1():
    saved = load_config()
    if saved:
        log.info("%d pages chargees : %s", len(saved), ", ".join(p["name"] for p in saved))
        for p in saved:
            add_page(p["name"], note=p.get("note", DEFAULT_SWITCH_NOTE), channel=p.get("channel"),
                     data_on=p.get("data_on", DEFAULT_DATA_ON), data_off=p.get("data_off", DEFAULT_DATA_OFF),
                     _save=False)
            if p.get("sl_device") is not None:
                ST.pages[-1]["sl_device"] = int(p["sl_device"])
        save_config()  # (re)cree apc40_pages.json dans le repo, y compris apres migration
    else:
        log.warning("Aucune page sauvegardee : creation des %d pages par defaut.", len(DEFAULT_PAGES))
        for i, name in enumerate(DEFAULT_PAGES, start=1):
            add_page(name, note=DEFAULT_SWITCH_NOTE, channel=i, _save=False)
        save_config()
    log.info("Ports MIDI virtuels crees pour Sweetlight : %s",
             ", ".join("SweetLight-P%d-%s" % (p["device"] + 1, p["name"]) for p in ST.pages))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("needle", nargs="?", default="APC40")
    ap.add_argument("--http-port", type=int, default=8090)
    args = ap.parse_args()

    log.info("===== Demarrage du pont APC40 (PID %d) =====", os.getpid())
    log.info("Python %s (%s) | python-rtmidi %s | macOS %s", platform.python_version(), sys.executable,
             getattr(rtmidi, "__version__", "?"), platform.mac_ver()[0] or platform.platform())
    log.info("Fichier des pages : %s", CONFIG_PATH)
    # Port web verifie avant de creer les ports MIDI : en cas d'echec, Sweetlight ne voit rien bouger.
    try:
        check_port_free(args.http_port)
        server = DualStackServer(('::', args.http_port), Handler)
    except OSError as e:
        who = ""
        try:
            who = subprocess.run(["lsof", "-nP", "-iTCP:%d" % args.http_port, "-sTCP:LISTEN"],
                                 capture_output=True, text=True, timeout=5).stdout.strip()
        except Exception:
            pass
        log.critical("Impossible d'ouvrir l'interface web sur le port %d : %s.\n%s\n"
                     "-> Ferme le programme qui utilise ce port (ci-dessus), ou lance le pont avec "
                     "--http-port <autre port>.", args.http_port, e,
                     ("Programme qui occupe deja ce port :\n" + who) if who else "(aucun detail lsof)")
        sys.exit(2)

    ST.mode = read_mode()
    log.info("Mode : %s", ST.mode)
    if ST.mode == "v2":
        setup_v2()
    else:
        setup_v1()

    # Le serveur web demarre toujours, meme si l'APC40 n'est pas (encore) branche : c'est le seul
    # moyen de superviser/diagnostiquer l'etat de connexion depuis l'interface.
    threading.Thread(target=server.serve_forever, daemon=True, name="web").start()
    log.info("Interface web : http://localhost:%d", args.http_port)

    # Recherche/(re)connexion de l'APC40 en tache de fond, en boucle - jamais de sys.exit() ici :
    # le pont doit rester joignable (et pret a se brancher tout seul) meme sans l'APC40.
    watcher = threading.Thread(target=apc_watcher, args=(args.needle,), daemon=True, name="apc40")
    watcher.start()

    log.info("Pont actif (page active : %s).", ST.pages[0]["name"] if ST.pages else "aucune")
    pump = main_runloop_pump()
    try:
        while True:
            pump()
            if not watcher.is_alive():
                # filet de securite : sans ce thread, l'APC40 ne serait plus jamais (re)connecte
                log.critical("Thread de surveillance de l'APC40 arrete : relance du pont.")
                restart_self()
    except KeyboardInterrupt:
        log.info("Arret demande (Ctrl+C).")


if __name__ == "__main__":
    main()
