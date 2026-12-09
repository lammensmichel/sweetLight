# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Projet SweetLight — pages DJ pour le rig « BSW + PAR »

Ce dépôt contient **`generate_page.py`** (~510 lignes, sans dépendances), le script qui génère pour
**Sweetlight / TheLightingController** :
- les **scènes** `.scex` (couleurs, gobos, prisme, strobe, effets, impacts) — XML,
- les **générateurs de mouvement** `.gpj` (à partir des courbes `curves_pantilt/*.gcv`, pour les BSW) — INI,
- **7 pages** dans `live.ini` (boutons + MIDI APC40 mkII) — INI :
  `DJ LIVE` (busking BSW+PAR tout-en-un : L1 couleurs, L2 mouvements, L3 effets animés, L4 looks, L5 impacts),
  `COULEUR`, `GOBO`, `MANUEL`, `STROBE`, `FX`, `MOUVEMENT`.
  Le script **remplace INTÉGRALEMENT** les pages existantes par les siennes (idempotent) et **réécrit
  `[board]`/`[screenN]`** pour que les onglets collent 1:1 aux pages (un onglet par page, titre = nom
  de page ; DJ LIVE est le 1ᵉʳ onglet).
- Vignettes de boutons : `assets/gobos/` (vrai projeté du gobo), `assets/moves/` (tracé pan/tilt de la
  courbe), `assets/icons/` (Twemoji). Générées par **`tools/gen_thumbs.py`** (nécessite Pillow, hors
  script principal) ; format imposé = PNG palettisé + chunk tRNS ~72px sinon bouton blanc.

## Commandes
- `python3 generate_page.py` → génère dans la copie de travail `v1/` (cible par défaut). **Toujours tester ici d'abord.**
- `python3 generate_page.py ~/TheLightingController/LightShows/Summer_stromming` → applique au show réel.
- `python3 tools/gen_thumbs.py` → régénère les vignettes `assets/gobos` + `assets/moves` (si la planche
  gobo ou les `.gcv` changent).
- Pas de tests, lint, ni build : la validation se fait en ouvrant le show dans Sweetlight et en vérifiant boutons/MIDI.

## Cible
- Show actif : `~/TheLightingController/LightShows/Summer_stromming` (défini par `PROJECT` dans `~/TheLightingController/param.ini`).
- Matériel : **8 JB Systems ChallengerBSW (20 c., adr 1/21/41/61/81/101/121/141)**, **8 PAR ADJ (adr 267…323, pas de 8)**, 1 hazer (adr ~298), 1 machine à étincelles. Contrôleur APC40 mkII.
- **Les IDs fixtures et adresses DMX sont codés en dur** en haut de `generate_page.py` (`BSW`/`PAR`/`HAZER`/`SPARK`). Ce sont **les IDs réels du show** lus dans `fixtures.ini` — ne jamais les inventer ; les vérifier dans le show si du matériel change.

## ⚠️ Règles techniques
- Sweetlight **réécrit `live.ini` en quittant** : l'app doit être **FERMÉE** avant d'appliquer le script au show réel, sinon les modifs sont écrasées.
- Le script **lit `live.ini` existant et le réécrit** (il n'en crée pas un de zéro) : la cible doit déjà contenir un `live.ini` valide avec `[live]` et `[board]`.
- Les `.gpj` de mouvement sont générés à partir des courbes `<cible>/Editor/Generator/curves_pantilt/*.gcv` : ces fichiers doivent exister dans le show cible (et dans `v1/`).

## Architecture de `generate_page.py`
Script linéaire et **idempotent** : il accumule des boutons dans `pages` puis réécrit les sections concernées de `live.ini`.

- **Constantes fixtures** (haut du fichier) : `BSW`/`PAR` = `[(id, nom), …]` pour les scènes ; `BSW_GEN`/`PAR_GEN` = `(id, dmx=addr-1, nom)` + chaînes de canaux `BSW_CH`/`PAR_CH` (+ `*_OTHER`) pour les `.gpj`. `HAZER`, `SPARK` idem. Les **IDs sont ceux du show** lus dans `fixtures.ini` (ne pas inventer).
- **Canaux BSW ChallengerBSW(20ch)** (index positionnel) : 0 pan, 2 tilt, 4 pantilt_speed, 8 color (roue), 9 gobo, 10 gobo2, 11 gobo_rotate2, 12 iris (= Angle/Frost : 0-63 Beam, 64-127 Spot, 128-255 Frost), 13 prism, 14 prism_rotate, 15 focus, 16 shutter (0-7 fermé, 8-15 ouvert, 16-131 strobe), 17 dimmer. **PAR par adj** : 0 red, 1 green, 2 blue, 3 amber, 4 dimmer, 5 strobe_effect, 6/7 color_macro mode.
- **Scènes `.scex`** : `write_scene(fichier, fixtures, model, steps)` (une famille) où `steps = [(durée_ms, func)]`, `func(fid)` → liste de `chan(index, nom, val, fade)`. `uniform(channels)` = même état pour toutes.
- **Scènes multi-machines** : `write_multi(fichier, groups, length=500)` = 1 pas ; `write_seq(fichier, steps)` = anim (`steps = [(length, groups), …]`, le 1ᵉʳ pas doit lister toutes les fixtures). `groups = [(fixtures, model, cf)]` où `cf` = liste de `chan(...)` **ou** `func(i, fid)` (varier par fixture : chenillards, vagues, looks alternés).
- **Générateurs `.gpj`** : `make_gpj_from_curve(courbe, out, fixtures_gen, channels_str, other_channels, duration=None)` lit `<courbe>.gcv`, garde sa courbe pan/tilt et réécrit les `[Fixture_N]` pour les BSW. `make_gpj_curve(...)` est la version générique (peut piloter une autre section, ex. `dimmer` pour FX_PULSE via `curves/pulse.gcv`). `duration` remplace le `Duration` de la courbe.
- **Pages** (dans `PAGE_ORDER`, réécrites intégralement) :
  - `DJ LIVE` : busking BSW+PAR, 5 lignes × 8 colonnes. L1 couleurs (BSW roue + PAR RGBA, `dj_col`/`par_c`), L2 mouvements (réutilise les `.gpj` de MOUVEMENT via `move_files`, suivent le fader Vitesse), L3 effets animés (`dj_dim`/`dj_chase`/`dj_police`/`dj_strobe` + `DJ_FX_BUILD` = bouton-curseur via `machines_step`), L4 looks (`dj_look` = teinte alternée fixture par fixture), L5 impacts 1 pas (`dj_full`, blinders, strobe, prisme, étincelles, blackout).
  - `COULEUR`, `GOBO` (2 roues + rotations, `FORCE_TITLE` sur les 4 boutons rotation), `MANUEL` (prisme, Beam/Spot/Wash), `STROBE`, `FX`, `MOUVEMENT` (`MOVE_LAYOUT` = 1 famille/colonne, 1 ligne/variante de forme).
- **MIDI auto** (boucle commune) : `MIDI[titre] = (note, led_on, led_off)` avec `note = (5-ligne)*8 + (colonne-1)` — grille clip APC40 mkII numérotée **de bas en haut** : ligne 1 affichée en haut → rangée du haut (32-39), ligne 5 → rangée du bas (0-7). LED : couleur nommée dans le titre (`led_for`) sinon `LINE_LED` par ligne. **Les titres doivent être uniques toutes pages confondues** (`MIDI` est indexé par titre → tous les boutons DJ sont préfixés `DJ_`).
- **`build_page_block`** : `title` affiché caché quand il y a une image, SAUF pages `FX`/`MANUEL`/`STROBE` (icône pas assez parlante) et `FORCE_TITLE` (texte court imposé). `fader = yes` si titre dans `FADER_BUTTONS` ; sinon `masterspeedfader = 1` si le fichier est un `.gpj` **ou** si le titre est dans `SPEED_TITLES` (scènes `.scex` animées dont la vitesse doit suivre le fader Vitesse : effets DJ LIVE L3 sauf BUILD, chases/paires FX).
- **Réécriture de `live.ini`** : remplace tout de `[page1]` à `[board]` par nos blocs ; **`[page] number` = NOMBRE de pages** (⚠️ pas l'onglet actif — mettre moins que le nombre réel de blocs `[pageN]` fait **supprimer** les pages en trop par SweetLight au chargement suivant). Puis :
  - **`[master_faders]`** entièrement réécrit : F0 **Vitesse** (`type_fader0 = 1` = *speed*, liste vide → scale la vitesse de **tout ce qui est animé** : `.gpj` de mouvement + effets `.scex` marqués `SPEED_TITLES`, tous en `masterspeedfader = 1`), F1 Puissance faisceau (BSW+PAR dimmer), F2 Hazer Fog, F3 Hazer Fan.
  - **Bindings `faderN_midi` = préservation** : injectés (défaut `canal N, CC7, type 1`) **seulement** si `live.ini` n'en contient aucun. ⚠️ Ne jamais re-forcer : ça écraserait le MIDI-learn de l'utilisateur.
  - **`fade_time = 0`** forcé (focus réactif ; effet de bord assumé : les fondus deviennent des coupures).
  - **`buttonstabN`** (bascule de page depuis l'APC40) : les blocs sont créés si absents ; le script active **seulement** le retour LED (`_midiout_data = 1` / `_data_off = 0`) des N pages, **sans toucher l'entrée** `buttonstabN_midi_*` (préservation MIDI-learn). Défaut note 52 / canal N = les 8 boutons **CLIP STOP** de l'APC40 mkII → Clip Stop k affiche la page k.
  - **`[board]`/`[screenN]`** entièrement réécrits : un onglet par page, `screenN title` = nom de page, board k → page k.

## Conventions métier (régressions faciles)
- **Gobos** : roue 1 (canal 9) plages 8-15 G1 … 56-62 G7 (G1-G5 = réducteurs de faisceau, G6/G7 motifs) ; roue 2 (canal 10) 9-17 G1 … 54-63 G6. Valeurs = centre de plage du manuel AYRA ERO 150BSW MKII (= Challenger BSW rebrandé). Vignettes = vrai projeté découpé de `assets/gobos/_source_montage.png`.
- **Strobe BSW** : canal shutter, plage 16-131 (bas = lent, haut = rapide).
- **Rotation gobo/prisme** : 128-190 CCW rapide→lent, 194-255 CW lent→rapide.
- **MIDI APC40 mkII** : `note` = pad (0-39 grille) ; `led_on`/`led_off` = codes LED APC (`APC` dict, relevés sur l'install). Protocole : `note 0x34 canaux 1-8` = boutons CLIP STOP (bascule d'onglet).
- **Format image de bouton** : PNG **palettisé + chunk tRNS**, ~72×72, sinon le bouton s'affiche **blanc** (même un RGB 128×128 identique à la biblio SweetLight ne marche pas). `tools/gen_thumbs.py` (`save_icon`) produit ce format.
- **Vitesse (mouvements ET effets)** : plus de boutons Lent/Rapide — chaque `.gpj` de mouvement + chaque effet animé de `SPEED_TITLES` a `masterspeedfader = 1` et suit le **même** master fader **Vitesse** (type *speed*). La vitesse propre de la scène = le « 100 % ». SweetLight n'a qu'un seul fader *speed* actif (`masterspeedfader = 1` = booléen « suit la vitesse », pas un index) → un seul fader physique pilote toute l'animation.

## Règles de travail
- **Commit à chaque demande** : après chaque demande entraînant une modification (script, scènes, config, doc), faire un `git commit` avec un message clair décrivant le changement.
- **Le show réel a son propre historique git local** (`~/TheLightingController/LightShows/<Show>/.git`,
  dépôt séparé de celui-ci, jamais poussé nulle part) : après chaque `generate_page.py <show>` appliqué
  au show réel, ou après une modif manuelle faite dans Sweetlight qu'on veut tracer, faire un
  `git add -A && git commit` **dans ce dossier**. Ça permet un vrai `git diff`/`git log` sur TOUS les
  fichiers du show (scènes, générateurs, fixtures, pas seulement `live.ini`) plutôt que le diff
  ad-hoc du script — utile pour retrouver ce qui a changé après une manip dans l'appli, y compris
  a posteriori si quelque chose semble perdu.
- **Sauvegarde Sweetlight dans git** : `tools/save_show.sh` copie tout `~/TheLightingController` (shows + `param.ini`)
  (+ `apc40_bridge/pages.json`) dans `TheLightingController/` de ce repo et commite. Appelé automatiquement par `generate_page.py` avant
  d'écrire dans un show réel (abandon si la sauvegarde échoue). `SAVE_SHOW_PUSH=1` pour pousser.
- **Pont MIDI APC40 ↔ Sweetlight** : tout dans `apc40_bridge/` — `bridge.py` (le programme), `pages.json`
  (pages, réécrit par l'interface web http://localhost:8090), **`start.command`** = le seul fichier à lancer
  (installe/relance le service macOS `com.sweetlight.apc40bridge`), journal `apc40_bridge/logs/bridge.log`
  (hors git). Après toute modif de `bridge.py` : relancer `apc40_bridge/start.command --no-open`.
  **APC40 virtuel** en haut de l'interface web : grille 5×8 + Scene Launch + Clip Stop cliquables (maintenir = flash),
  LED et noms des boutons de la page active, faders du projet Boards (v2) ; un clic = `POST /virtual/press`
  (`/virtual/cc`) traité exactement comme un message de l'APC40 physique. En v1, boutons de page et faders
  virtuels ne changent que le routage du pont (Sweetlight les lit sur l'APC40 réel).
  **Bus IAC** : si des bus IAC nommés `SweetLight2-IN` / `SweetLight2-LED` existent (Configuration audio et MIDI > IAC Driver),
  le mode v2 les utilise à la place de ses ports virtuels → TLC II / grandMA3 restent branchés quand le pont redémarre
  (sinon : re-sélectionner les ports dans le logiciel après chaque relance du pont ou changement de mode).
  ⚠️ `HTML` est une chaîne Python non brute : une apostrophe JS s'écrit `\\'` (un `\'` casse tout le script de la page).
- **Show Generaliste — scripts additifs** (`tools/add_*.py`) : `add_badboy.py` (page BAD BOY + patch des 14
  Bad Boy en Art-Net, univers 2-3) et `add_shehds.py` (6 lyres SHEHDS en **miroir** des lyres Ali Express,
  couleurs sur les boutons Krypton). ⚠️ `add_shehds.py` est à **relancer après** tout script qui régénère
  des scènes de lyres ou de Krypton (sinon les SHEHDS en disparaissent). `add_pro_show.py` (à lancer
  **en dernier**, après `add_shehds.py`) : Krypton/PAR/Bad Boy recopient l'Accu-Compact dans les scènes
  « tout le rig » (DJ LIVE, FX, FXT_TOUT_*, CP_TOUT_*, CD_*), blackouts = tout noir + étincelles coupées,
  Bad Boy dans les MV_TOUT_*.gpj (utilisés aussi par DJ LIVE L2), mouvements ONDE_* (Shift = délai entre
  machines), corrections MIDI (doubles commandes de faders, onglet COULEUR+ note 81, impacts en flash)
  et page MANUEL complétée (SHOW_*, TEST_PATCH, LAMPES_ON/OFF, NOIR_TOTAL). `add_groups.py` : groupes
  de machines (`Editor/groups.ini` = lettre → nom, `a`…`z` puis `^A`…`^Z`, 52 max ; `fixtures.ini`
  `group = abK` = lettres des groupes, `^K` s'écrit `K`) calculés depuis le patch : TOUT, LYRES,
  LEDS_FIXES, EFFETS, chaque famille + `_PAIRES`/`_IMPAIRES` (+ moitiés Compact/PAR, `BADBOY_U2/U3`),
  MIROIR_LYRES ; les groupes créés à la main dans Sweetlight sont gardés. À relancer après tout script
  qui ajoute/renomme des machines (add_badboy, add_krypton, add_shehds). `add_or_noir.py` : palette
  décor or & noir sur COULEUR+ (TOUT_OR / TOUT_CHAMPAGNE / TOUT_AMBRE, cases (3,8) (4,6) (4,7), scènes
  `ON_*.scex`, toutes les machines) — à relancer après `add_couleur_plus.py` (qui réécrit la page). Ces scripts ferment
  Sweetlight, sauvegardent, appliquent, commitent le show et le relancent tout seuls.
- **Show Buddha** (`tools/new_buddha.py`) : structure de Generaliste (9 pages APC40 : DJ LIVE, COULEUR, GOBO, MANUEL, STROBE,
  FX, MOUVEMENT, EFFETS, COULEUR+) pour un rig de lyres Mini Beam seules, écrite en v1 (`LightShows/Buddha`) puis convertie en
  TLC II (`TheLightingController_II/LightShows/Buddha`). **Changer le rig = bloc CONFIG en haut du script** (nombre, adresses,
  fiche, rôles de canaux, valeurs DMX) puis relancer : tout est recalculé, ⚠️ retouches faites dans l'appli écrasées (v1 : gardées
  dans l'historique git du show). Ne change jamais le show actif ; refuse si le logiciel est ouvert sur Buddha.
- **Show BadBoy** (`tools/new_badboy.py`) : PRG Bad Boy seules sur l'univers 1 (`NB_BADBOY` = 7 par défaut, adresses 1…253 ;
  12 max, 42 canaux chacune), sans Art-Net forcé. Copie la page BAD BOY de Generaliste et ses scènes/mouvements `BB_*` (machines
  en trop retirées), écrite en v1 (`LightShows/BadBoy`) puis convertie en TLC II (3 pages : BAD BOY, BB COULEURS, BB EFFETS).
  Relancer pour reprendre les modifs de Generaliste ; ⚠️ retouches faites dans l'appli écrasées. Ne change jamais le show actif.
- **Show laser** (`tools/new_laser.py`, dossier `LightShows/Show laser`) : 4 lasers RGB d'animation en mode **22 canaux
  « Pro »** (fiche `laser rgb 22ch` d'après la notice papier ; adresses 1/23/45/67 ; menu du laser : Mode = 0 DMX, Channel = 22CH).
  CH15/16 nommés `pan`/`tilt` (= position du motif) → les courbes `MV_TOUT_*` de Generaliste servent de mouvements (`LZ_MV_*.gpj`,
  décalage 0 = centre). Couleurs = canaux red/green/blue avec `color` = 2 (blanc fixe) ; un motif (`LZ_G*_M*`, `LZ_LOOK_*`) remet la
  géométrie à zéro (recentre, coupe rotations/macros/effets). 5 pages : LASER LIVE, COULEUR, MOTIFS, MOUVEMENT, EFFETS. Écrit en v1
  puis converti en TLC II comme Buddha. Valeurs « à vérifier » dans le CONFIG (centre pan/tilt 128, sens de la taille, blanc fixe = 2).
  **MAJ 09/12 (mesuré sur la sortie DMX et à la caméra)** : lasers 3-4 = fiche `laser rgb 21ch` (autre modèle, valeurs 22CH
  traduites par `convertir()`). 1er onglet **TABLEAUX** (40 rendus club complets et animés : nappes, tunnels, lames, AUTO, drops ;
  cercle = motif 0 et carré = 64 du groupe 1, identiques sur les 2 modèles ; rotation X 32 = 90° → nappe). LASER LIVE L3 =
  shows automatiques `LZ_SHOW_*` (tableaux enchaînés). Durées calées sur `BPM_REF` = 128.
  ⚠️ **`.scex` v1 : `Step length` en CENTIÈMES de seconde** (length 469 → 4,69 s mesuré) — le script divise les ms par 10.
  ⚠️ **Pas de fader type *speed*** : en v1 il ralentit tout le show et reste en bas sans APC40. ⚠️ Les `.gpj` ne tournaient
  pas en v1 → mouvements `LZ_MV_*` en scènes fondues. Page k = port `SweetLight-P<k>` du pont (Clip Stop k = page k).
  `fixtures.ini` : les `artnet_*` réglés dans l'appli sont gardés. `tools/laser_dmx.py` = pilotage Art-Net direct des lasers
  (Sweetlight fermé, D512S en mode artnet sur le Pi) + `play` d'une scène ; REMETTRE `d512s-mode.sh virtualhere` après.
  Banc de mesure : boutons via `POST localhost:8090/virtual/press` (pads sur canal 1, Clip Stop = note 52 canal k),
  lecture de la sortie Sweetlight (Art-Net) sur `http://192.168.8.192:9090/dmx`.
  **Catalogue des dessins (caméra 09/12)** : les 2 modèles n'ont PAS le même contenu aux mêmes valeurs → `LOOKS`
  (dessin → (groupe, motif) par modèle) + rôle `_look` traduit par `convertir()`. Tout le mouvement est fait par Sweetlight
  (fondus d'angle/taille/pan-tilt/couleur : `anim_pos`) car les animations internes (zoom cyclique, vague, tracé, vitesses,
  effets AUTO) diffèrent entre modèles. Pages : TABLEAUX, FORMES (dessin × mouvement × couleur), LASER LIVE, COULEUR, MOTIFS,
  MOUVEMENT, EFFETS (Clip Stop 1-7). 21CH groupe 3 = lettres/chiffres, ILDA = dessins animés : évités.
- **Migration vers TheLightingController II** (`/Applications/TheLightingController_II`, shows dans
  `~/TheLightingController_II/LightShows/`, format XML different, aucun import de l'ancien format) :
  `tools/convert_tlc2.py [show_v1] [show_v2]` convertit le **patch + fiches machines** (`fixtures.ini` +
  `fixtures/*.txt` -> `fixtures.xml` + `fixtures/<modele>.xml`, adresses globales -> univers/adresse,
  noms de canaux v1 -> noms v2 via `CH_MAP`). **`tools/convert_tlc2_show.py`** (étape 2) écrit dans
  une copie `Generaliste_conv` : groupes (`groups.xml`) + 379 scènes `.scex` -> projets Generator
  (pas v1 -> points snap, `fade` -> transition `line`, RGB/CMY -> roue, valeurs différentes ->
  `FixturePoint`), 112 `.gpj` -> Generator (Offset pan/tilt -> `FixturePoint`, durée = Duration×10 ms
  ×nb points, à caler), `live.ini` -> Boards `Generaliste` (MIDI + LED, mêmes n° de périphériques :
  `param.ini` v2 recopié de la v1), onglets = `<Item id="boardsPage|K">` (Clip Stop). Pas encore :
  liens fader SPEED. **MIDI TLC II = 1 seule entrée, port virtuel `SweetLight2-IN` de `bridge.py` mode v2** (⚠️ `bridge.py`
  doit tourner AVANT TLC II ; tout en device 0 ; ancienne config dans `param.ini.pont`) : TLC II déclenche
  une même note sur **toutes** les pages (12 scènes par appui, couleur écrasée, plantage constaté le
  2026-10-31) -> le pont met les pads (notes 0-39) sur **canal = n° de page active** et les triggers des
  boutons sont sur ce canal ; faders et boutons de page passent tels quels.
  TLC II plante (`App::midiInCallback`) avec les 11 entrées du pont v1. Triggers des boutons en
  `control="0"` (le Learn met 1/3 -> le bouton s'éteint au relâchement du pad). Faders OK (2026-10-29).
  **LED** : TLC II n'envoie une LED qu'au changement d'état -> `apc40_bridge/bridge.py` en **mode v2**
  (à cocher dans http://localhost:8090, clé `mode` de `pages.json` ; pas de ports de page) : port virtuel `SweetLight2-LED` = sortie MIDI
  de TLC II, LED des boutons envoyées sur **canal = n° de page**, il repeint l'APC40 à chaque
  Clip Stop / au démarrage (couleurs de repos lues dans le projet Boards).
  **Faders DIMMER v2 = multiplient le canal** : jamais sur `color_wheel`/`color_presets_rainbow` (fausse la couleur) -> fader « Rotation couleur » vidé (inerte) en v2.
  **Mini Beams en v2** : tilt des mouvements recentré (DMX 18) et amplitude ÷2 dans `convert_gpj` (ils éclairaient le plafond).
  Mise en page v2 (convertisseur) : boutons animés en haut de chaque page (notes = position),
  trous comblés (`FILL`), BAD BOY découpée (`SPLIT`) en BAD BOY / BB COULEURS (note 83) / BB EFFETS
  (note 84) ; `bridge.py` (mode v2) lit les boutons de page dans le projet Boards (`boardsPage|K`).
  **Format v2 relevé sur des exemples faits dans l'appli (2026-10-28, show Generaliste)** :
  - Plus de module « scènes » : **scène = projet Generator** `generator/projects/<nom>.xml`
    (`<Params><Duration>` ms, `<Fixtures>` = Id + ReversePan/Tilt, `<Channels><Channel name=…>`
    avec `Selected`, `Type`, `Shift`, `SubGroups`, `<Points>`). `Type 0` = courbe (x = temps 0-65535,
    y = **DMX×257** : 0 = DMX 0, relevé sur la sortie DMX le 2026-10-31, malgré l'allure des exemples), `Type 1` = valeurs discrètes (`time`, `value` = DMX×256),
    `Type 2` = Pan/Tilt (x/y), `3` = RGB (x/y = position sur la roue, centre 32767,
    y vers le haut : **teinte = atan2(y-32767, x-32767)** rouge 0°, jaune 60°, vert 120°, bleu 240° ;
    ⚠️ le moteur sort le **complément** de la position : pour sortir une couleur, viser la position de son complément ; à l'écran la roue affichée est donc l'inverse de la sortie),
    `4` = CMY. **Valeur différente par machine** : `<FixturePoint id=<fixtureId> x y value …/>`
    juste après le `<Point>` qu'il surcharge (les machines sans FixturePoint suivent le Point).
  - **Groupes** : `groups.xml` (`<Group><Name>` + `<Fixture id=…/>`).
  - **Boards** : `boards/projects/<nom>.xml` → `<Page name>` → `<Board type="buttons|faders">` →
    `<Item id name>` : `Color`, `Image` (chemin absolu, jpeg/png OK), `Type` (`GENERATOR`, + `Path` =
    nom du projet Generator), `Flash`/`AutoStart`/`HTP`/`FadeIn`/`FadeOut`. Faders : `Type`
    `DIMMER` (+ `<FixtureChannel channelName fixtureId>`), `SPEED` (From -400 To 400), `CHANNEL`.
  - **MIDI** : par item, `<MidiTrigger channel="0" command="9" control="1" data1="32"/>` (note on,
    canal 0 = canal 1) + `command="8" control="3"` (note off) ; fader = `command="11" control="0"
    data1="7"` (CC7). `<MidiOut command="9" data1=note data2On=couleur data2Off=couleur>` = retour
    LED APC (-1 = non défini). Ports MIDI globaux dans `~/TheLightingController_II/param.ini`
    `[Midi]` (`MIDIINDEVICE_0`, `MIDIOUTDEVICE_0`).
  - **Exemples de référence** (faits dans l'appli, retirés du show) : `tools/tlc2_samples/`.
  - **Doc officielle** : https://download.thelightingcontroller.com/software/V_II/manual/user_guide.pdf.
    Points utiles : canal `Selected=FALSE` = n'écrase pas les autres scènes ; `Shift`/`SubGroups`/Mirror
    = décalage entre machines (chenillards) ; un fader **SPEED** n'agit que sur ses **boutons liés**
    (pas global comme en v1) ; une page a ses propres « Triggers » MIDI (≈ Clip Stop) ; « Generator
    Presets » = 1 bouton par point d'un canal ; option bouton « Static #n » = joue le point n.
- **`generate_page.py` est la source unique de vérité** : ne **jamais** éditer les fichiers générés (`.scex`, `.gpj`, `live.ini`) à la main ; modifier le script puis régénérer.
- Toujours **valider sur la copie `v1/`** avant d'appliquer au show réel (`Summer_stromming`).
- Les valeurs DMX (couleurs, strobes, gobos) se règlent **par essais** ; les messages de commit historiques documentent ces calages — les consulter avant de retoucher une valeur.
