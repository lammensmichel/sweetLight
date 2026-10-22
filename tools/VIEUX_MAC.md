# Vieux Mac (lumières) — mode d'emploi

MacBook Pro 2012 (`MacBookPro10,1`), **macOS 10.15 Catalina**, utilisateur `light-mimi`,
adresse `192.168.129.27`. Il pilote les lumières avec Sweetlight ; le Mac récent sert au son.

Ce qui tourne dessus :

| Quoi | Rôle | Démarre tout seul |
|---|---|---|
| Sweetlight 9.4.7 (Intel) + correctif Catalina | le logiciel lumière | oui, une fois le D512S connecté |
| VirtualHere 5.4.5 | utilise le boîtier **D512S** branché sur le Raspberry Pi (`192.168.129.47`) | oui |
| Pont APC40 (`apc40_bridge/`) | APC40 mkII ↔ pages Sweetlight, interface http://localhost:8090 | oui |

---

## À faire pour terminer l'installation (dans l'ordre)

- [ ] **Empêcher la mise en veille** (sinon les lumières et l'accès à distance se coupent) :
      Préférences Système → **Économiseur d'énergie** → cocher « Empêcher la suspension d'activité
      automatique lorsque l'écran est éteint » (onglet Adaptateur secteur) et décocher « Suspendre
      l'activité des disques durs ».
- [ ] **Ouverture de session automatique** : voir § 3.
- [ ] **Mettre à jour le dépôt** : les commandes du § 1 (`git stash` puis `git pull`).
- [ ] **Redémarrer le vieux Mac** puis vérifier, sans rien toucher, que VirtualHere, Sweetlight
      (avec le D512S) et le pont APC40 se relancent seuls. Prévenir Claude : il vérifie à distance.
- [ ] **Brancher l'APC40 mkII sur le vieux Mac** : le pont le détecte seul (http://localhost:8090).
- [ ] **Régler les 6 Krypton** (adresse + mode 16-bit Extended) : voir § 3, puis tester
      KR_LAMPE_ON, couleurs, gobos, mouvements ; signaler s'ils partent trop loin ou à l'envers.
- [ ] **Réserver les adresses** du Pi et du vieux Mac dans la box : voir § 3.
- [ ] **Changer le mot de passe du Raspberry Pi** (`raspberry` est connu de tous) :
      `ssh sweetlight-pi passwd` depuis un Mac (les clés SSH continuent de marcher).
- [x] Image `roue-chromatique.png` (show `v1`) : recréée dans `assets/icons/` (dans git, copiée par
      la synchro). Règle : **toute image de bouton doit être dans `assets/`**, jamais dans `~/Pictures`.

---

## 1. Mettre à jour après des changements (git pull)

Dans **Terminal**, sur le vieux Mac :

```bash
cd ~/workspace/sweetLight
git stash push --include-untracked -m "avant pull $(date +%F)"   # met de côté les fichiers modifiés sur ce Mac
git pull
```

- `git stash` est nécessaire : des fichiers ont été copiés sur ce Mac à la main, et Sweetlight
  avait modifié la vieille copie `Generaliste/` du dépôt ; sans ça, `git pull` refuse.
  Rien n'est perdu : `git stash list` / `git stash show -p` pour revoir ce qui a été mis de côté.
- Le dépôt est **privé** : `git pull` demande de se connecter à GitHub (compte `lammensmichel`).
- **Si le vieux Mac n'a pas accès à GitHub** (`Permission denied (publickey)`) : pousser depuis le
  **Mac récent**, puis avancer le dépôt du vieux Mac par SSH :
  ```bash
  git push ssh://light-mimi@192.168.129.27/Users/light-mimi/workspace/sweetLight main:refs/remotes/recent/main
  ssh light-mimi@192.168.129.27 'cd ~/workspace/sweetLight && git stash push --include-untracked -m "avant maj $(date +%F)" && git merge --ff-only recent/main'
  ```

### Ensuite, selon ce qui a changé

| Si le pull a modifié… | À lancer sur le vieux Mac |
|---|---|
| `apc40_bridge/` (pont APC40) | `apc40_bridge/start.command --no-open` |
| `usb-tools/demarrage-auto-vieux-mac.command` | `usb-tools/demarrage-auto-vieux-mac.command` |
| `assets/` (images des boutons) | rien : déjà utilisées directement depuis le dépôt |
| tes shows / pages / Krypton | rien ici : voir § 2 (se fait depuis le Mac récent) |

En cas de doute, lancer les deux premières lignes ne fait aucun mal.

> Les fichiers de `usb-tools/build/` (Sweetlight Intel, bibliothèque corrigée, VirtualHere) ne sont
> **pas** dans git : ils sont fabriqués sur le Mac récent (`usb-tools/preparer-cle-usb.command`) et
> copiés par clé USB ou `scp`. Inutile d'y toucher tant que Sweetlight fonctionne.

---

## 2. Mettre à jour les shows (pages, boutons, scènes, images)

Les shows se modifient sur le **Mac récent**, puis se recopient vers le vieux Mac. Sur le **Mac récent** :

```bash
~/workspace/sweetLight/usb-tools/synchro-shows-vieux-mac.command --quitter
```

Le script sauvegarde l'ancien contenu (`~/TheLightingController-sauvegarde-<date>.tgz` sur le vieux Mac),
copie les shows, corrige les chemins des images, puis relance Sweetlight sur le vieux Mac.

**Ne pas modifier les shows directement sur le vieux Mac** : la prochaine synchro les remplace.

---

## 3. À faire une seule fois

### Ouverture de session automatique (sinon rien ne démarre seul après un redémarrage)
Préférences Système → **Utilisateurs et groupes** → cadenas → **Options** →
**Ouverture de session automatique : light-mimi**.
Vérification : `defaults read /Library/Preferences/com.apple.loginwindow autoLoginUser`
doit afficher `light-mimi`.

### Les 6 MAC 250 Krypton
Sur l'afficheur de chaque machine : mode **16-bit Extended** (17 canaux) et adresse DMX :

| Krypton | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Adresse | 281 | 298 | 315 | 332 | 349 | 366 |

Ce sont des lampes à décharge (manuel Martin, « Lamp power ») :
- **Le plus simple** : dans le menu de chaque Krypton, **ALON = DMX** (« Automatic Lamp On ») : la
  lampe s'allume toute seule dès qu'elle reçoit du DMX, en décalant les allumages selon l'adresse, et
  s'éteint 15 min après la perte du signal. Plus besoin de bouton.
- Sinon **KR_LAMPE_ON** (pages MANUEL et FX, ligne 5) : allume les 6 lampes **une par une, toutes les
  5 s** (~30 s). Ne jamais allumer toutes les lampes en même temps : le pic de courant peut faire
  sauter le disjoncteur ou empêcher l'allumage.
- **KR_LAMPE_OFF_5s** et **KR_RESET_5s** : laisser le bouton actif **5 secondes**. Une lampe éteinte
  ne peut pas être rallumée avant **8 minutes**.

### Réserver les adresses dans la box
Bail DHCP fixe pour le Pi (`192.168.129.47`) et le vieux Mac (`192.168.129.27`) : si elles changent,
VirtualHere et l'accès SSH ne les trouvent plus.

---

## 4. Le boîtier D512S : VirtualHere ou Art-Net

Le D512S (sur le Pi) ne sert qu'à une solution à la fois. Depuis un Mac :

```bash
ssh sweetlight-pi sudo d512s-mode.sh status        # mode actuel
ssh sweetlight-pi sudo d512s-mode.sh virtualhere   # solution 1 (actuelle) : le vieux Mac l'utilise en USB
ssh sweetlight-pi sudo d512s-mode.sh artnet        # solution 2 : Sweetlight envoie de l'Art-Net au Pi
```

L'Enttec Open DMX branché sur le Pi reçoit toujours l'Art-Net (univers 1 dans Sweetlight).
Moniteur du Pi : http://192.168.129.47:9090/

---

## 5. Dépannage

| Problème | Où regarder / quoi faire |
|---|---|
| Sweetlight ne voit pas le D512S | VirtualHere : le D512S doit être « In-use by you ». Sinon clic droit → Use. Puis relancer Sweetlight. |
| « usb library not available » dans Sweetlight | correctif Catalina absent : relancer `bash usb-tools/commun/installer-sweetlight-catalina.sh usb-tools/logs/sweetlight-catalina.log` (Sweetlight fermé) |
| L'APC40 ne fait rien | http://localhost:8090 (APC40 détecté ?) et `apc40_bridge/logs/bridge.log` |
| Rien ne démarre après un redémarrage | ouverture de session automatique (§ 3), puis `usb-tools/demarrage-auto-vieux-mac.command` |
| Images de boutons manquantes | relancer la synchro depuis le Mac récent (§ 2) : elle liste les images introuvables |

Journaux : `usb-tools/logs/` (installations, synchro, démarrage auto) et `apc40_bridge/logs/bridge.log`.
