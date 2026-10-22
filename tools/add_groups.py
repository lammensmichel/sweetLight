#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Groupes de machines (comme sur une console pro) pour un show EXISTANT : Editor/groups.ini + champ
`group =` de chaque machine dans fixtures.ini.

Format Sweetlight : groups.ini [Groups] associe une lettre a un nom (a..z, puis ^A..^Z = 52 groupes
max) ; dans fixtures.ini, `group = acF` = la machine est dans les groupes a, c et ^F (majuscule = ^).
Les groupes servent dans l'editeur (selection rapide d'une famille, des paires, des impaires...).

Groupes construits a partir du patch (modele + numero "#k" de la machine), donc une machine ajoutee
par un autre script (add_badboy, add_krypton, add_shehds...) rejoint ses groupes au prochain passage :
  TOUT, LYRES (tout ce qui a un pan), LEDS_FIXES (Compact + PAR), EFFETS (hazer + etincelles),
  par famille : <FAMILLE>, <FAMILLE>_PAIRES, <FAMILLE>_IMPAIRES (+ moities pour Compact / PAR,
  univers pour les Bad Boy), MIROIR_LYRES (lyres Ali + SHEHDS, qui font les memes mouvements).
Les groupes crees a la main dans Sweetlight (nom absent de la liste ci-dessous) sont gardes, avec
leurs machines.

Re-executable. A RELANCER apres tout script qui ajoute ou renomme des machines.
Sur le show reel : ferme Sweetlight proprement, sauvegarde, applique, commite le show, le relance.

Usage : python3 tools/add_groups.py [dossier_du_show]   (defaut : copie de test v2/)
"""
import os, re, sys, subprocess, time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
BASE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(REPO, "v2")
FIXTURES = os.path.join(BASE, "fixtures.ini")
GROUPS = os.path.join(BASE, "Editor", "groups.ini")
SWEETLIGHT_APP = "/Applications/SweetLight/TheLightingController.app"

# modele Sweetlight -> nom de famille dans les groupes
FAMILY = {
    "Lyre Ali express": "LYRE_ALI",
    "SHEHDS Beam 12x12 (16ch)": "SHEHDS",
    "MAC250_KRYPTON": "KRYPTON",
    "prg": "BADBOY",
    "minibeamstpotled": "MINIBEAM",
    "7R230WBeam_(20ch)": "BEAM_7R",
    "JB systems Accu-Compact": "COMPACT",
    "par adj ": "PAR_ADJ",
    "hazer": "HAZER",
    "machine étincelles": "ETINCELLES",
}
LEDS_FIXES = {"COMPACT", "PAR_ADJ"}
EFFETS = {"HAZER", "ETINCELLES"}
MIROIR = {"LYRE_ALI", "SHEHDS"}
HALVES = {"COMPACT", "PAR_ADJ"}                    # + <FAMILLE>_1_6 / _7_12 (moitie du nombre)
KEYS = [chr(c) for c in range(ord("a"), ord("z") + 1)] + ["^" + chr(c) for c in range(ord("A"), ord("Z") + 1)]


def die(msg):
    sys.exit("add_groups : " + msg)


# ---------- Sweetlight : arret -> application -> redemarrage (cf add_shehds.py) ----------
def sweetlight_running():
    return subprocess.run(["pgrep", "-f", "MacOS/TheLightingController"], capture_output=True).returncode == 0


def sweetlight_quit():
    if not sweetlight_running(): return False
    print("add_groups : fermeture de Sweetlight...")
    subprocess.run(["osascript", "-e", 'tell application "%s" to quit' % SWEETLIGHT_APP], capture_output=True)
    for _ in range(60):
        if not sweetlight_running(): return True
        time.sleep(1)
    die("Sweetlight ne se ferme pas (fenetre de dialogue ouverte ?) : rien n'a ete modifie")


def ini_blocks(text):
    return re.findall(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", text)


def has_pan(model):
    f = os.path.join(BASE, "fixtures", model + ".txt")
    return os.path.isfile(f) and any(l.strip() == "Channel = pan" for l in open(f, encoding="utf-8-sig"))


def fixture_key(k):                                # cle groups.ini -> lettre dans fixtures.ini
    return k[1] if k.startswith("^") else k


def wanted_groups(fixtures):
    """fixtures = [(name, model, address)] -> {nom_de_groupe: set(noms de machines)} (ordre d'insertion)."""
    groups = {"TOUT": set(), "LYRES": set(), "LEDS_FIXES": set(), "EFFETS": set()}
    fam = {}
    for name, model, addr in fixtures:
        groups["TOUT"].add(name)
        if has_pan(model): groups["LYRES"].add(name)
        f = FAMILY.get(model)
        if not f: continue
        m = re.search(r" #(\d+)$", name)
        fam.setdefault(f, []).append((int(m.group(1)) if m else 1, name, addr))
        if f in LEDS_FIXES: groups["LEDS_FIXES"].add(name)
        if f in EFFETS: groups["EFFETS"].add(name)
    for f in FAMILY.values():
        members = sorted(fam.get(f, []))
        if not members: continue
        groups[f] = {n for _, n, _ in members}
        if len(members) > 2:
            groups[f + "_IMPAIRES"] = {n for k, n, _ in members if k % 2}
            groups[f + "_PAIRES"] = {n for k, n, _ in members if not k % 2}
        if f in HALVES and len(members) > 1:
            h = len(members) // 2
            groups["%s_1_%d" % (f, h)] = {n for _, n, _ in members[:h]}
            groups["%s_%d_%d" % (f, h + 1, len(members))] = {n for _, n, _ in members[h:]}
        univ = sorted({(a - 1) // 512 + 1 for _, _, a in members})
        if len(univ) > 1:                          # famille a cheval sur plusieurs univers (Bad Boy)
            for u in univ:
                groups["%s_U%d" % (f, u)] = {n for _, n, a in members if (a - 1) // 512 + 1 == u}
    groups["MIROIR_LYRES"] = set().union(*(groups.get(f, set()) for f in MIROIR))
    return {g: s for g, s in groups.items() if s}


def main():
    if not os.path.exists(FIXTURES): die("introuvable : " + FIXTURES)
    real = os.path.realpath(BASE).startswith(os.path.realpath(os.path.expanduser("~/TheLightingController")) + os.sep)
    reopen = False
    if real:
        reopen = sweetlight_quit()
        if subprocess.call([os.path.join(SCRIPT_DIR, "save_show.sh"), "Sauvegarde avant add_groups.py"]) != 0:
            die("sauvegarde impossible : rien n'a ete modifie")

    raw = open(FIXTURES, "rb").read(); bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    fixtures = []
    for sec, b in ini_blocks(txt):
        kv = dict(re.findall(r"(?m)^(\w+) = (.*)$", b))
        if re.fullmatch(r"Fixture\d+", sec) and "name" in kv:
            fixtures.append((kv["name"], kv.get("model", ""), int(kv.get("address", "1"))))
    wanted = wanted_groups(fixtures)

    # groupes existants : ceux du script sont recalcules, ceux faits a la main gardent lettre + machines
    old = {}
    if os.path.isfile(GROUPS):
        g = open(GROUPS, encoding="utf-8-sig").read()
        m = re.search(r"(?ms)^\[Groups\]\n(.*?)(?=^\[|\Z)", g)
        old = dict(re.findall(r"(?m)^(\^?[A-Za-z]) = (.*)$", m.group(1))) if m else {}
    own = re.compile(r"(TOUT|LYRES|LEDS_FIXES|EFFETS|MIROIR_LYRES|(%s)(_PAIRES|_IMPAIRES|_\d+_\d+|_U\d+)?)$"
                     % "|".join(map(re.escape, FAMILY.values())))
    manual = {k: n for k, n in old.items() if not own.fullmatch(n)}   # noms du script : jamais "a la main"
    by_name = {n: k for k, n in old.items() if n in wanted}
    free = [k for k in KEYS if k not in manual and k not in by_name.values()]
    for n in wanted:
        if n not in by_name:
            if not free: die("plus de 52 groupes : limite Sweetlight atteinte")
            by_name[n] = free.pop(0)
    keys = {**manual, **{k: n for n, k in by_name.items()}}

    def regroup(m):
        sec, b = m.group(1), m.group(2)
        nm = re.search(r"(?m)^name = (.*)$", b)
        if not re.fullmatch(r"Fixture\d+", sec) or not nm: return m.group(0)
        cur = re.search(r"(?m)^group = (.*)$", b)
        cur = cur.group(1) if cur else ""
        letters = {c for c in cur if any(fixture_key(k) == c for k in manual)}
        letters |= {fixture_key(by_name[g]) for g, s in wanted.items() if nm.group(1) in s}
        val = "".join(sorted(letters, key=lambda c: (c.isupper(), c)))
        if re.search(r"(?m)^group = ", b):
            b = re.sub(r"(?m)^group = .*$", lambda _: "group = " + val, b)
        else:
            b = re.sub(r"(?m)^(quantity = .*\n)", lambda q: q.group(1) + "group = %s\n" % val, b, count=1)
        return "[%s]\n%s" % (sec, b)

    txt = re.sub(r"(?ms)^\[([^\]\n]+)\]\n(.*?)(?=^\[|\Z)", regroup, txt)
    open(FIXTURES, "wb").write((b"\xef\xbb\xbf" if bom else b"") + txt.encode("utf-8"))

    order = sorted(keys, key=KEYS.index)
    os.makedirs(os.path.dirname(GROUPS), exist_ok=True)
    out = "\n[Groups]\n" + "".join("%s = %s\n" % (k, keys[k]) for k in order) \
        + "[NotUsedInLC]\n" + "".join("%s = 0\n" % k for k in order)
    open(GROUPS, "wb").write(b"\xef\xbb\xbf" + out.encode("utf-8"))

    for n in wanted:
        print("  %-3s %-18s %2d machines" % (by_name[n], n, len(wanted[n])))
    print("add_groups : %d groupes (%d faits a la main gardes), %d machines" % (len(wanted), len(manual), len(fixtures)))
    if real:
        if os.path.isdir(os.path.join(BASE, ".git")):
            subprocess.run(["git", "add", "-A"], cwd=BASE)
            subprocess.run(["git", "commit", "-qm", "Groupes de machines (tools/add_groups.py)"], cwd=BASE)
        if reopen: subprocess.run(["open", "-a", SWEETLIGHT_APP])


if __name__ == "__main__":
    main()
