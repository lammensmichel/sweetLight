# artnet2dmx : de l'Art-Net au DMX avec un Raspberry Pi

Le Pi reçoit l'Art-Net (dot2, grandMA, Sweetlight…) et le sort en DMX par un boîtier USB Enttec Open DMX.

```bash
sudo apt install git
git clone https://github.com/lammensmichel/sweetLight
cd sweetLight/usb-tools/artnet-pi/pi
sudo ./install.sh
```

`install.sh` installe les outils, compile, et crée deux services qui démarrent à chaque allumage :

- **artnet2dmx** : reçoit l'Art-Net et sort le DMX. Page web : `http://<adresse-du-pi>:9090`.
- **artnet-ma** : ajoute au Pi une deuxième adresse en 2.x.x.x, parce que dot2 et grandMA envoient depuis 2.x.x.x.
  C'est l'adresse normale avec 2 devant (192.168.8.192 → 2.168.8.192). Pas de dot2 ni de grandMA ? `sudo systemctl disable --now artnet-ma`

Sur la page web, **tampon** lisse les à-coups du Wi-Fi (120 ms par défaut, donc 0,12 s de retard). L'**univers** porte le même numéro que dans Sweetlight, dot2 et grandMA3 : 1 = 1. (Dans le réseau, la norme Art-Net l'écrit 0 : le programme s'en occupe.)

Relancer `sudo ./install.sh` met à jour sans perdre les réglages. Montage maison : pour un gros spectacle, garder un boîtier du commerce en secours.
