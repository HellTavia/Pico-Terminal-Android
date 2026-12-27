# Pico-Terminal pour Android : couche d'émulation

Fait tourner sur un téléphone Android le programme du Pico-Terminal, un appareil à
fabriquer soi-même autour d'un Raspberry Pi Pico 2 W.

> **Ce dépôt ne contient que l'émulation du matériel.** Le programme du Pico-Terminal, ses
> images et le contenu de la carte SD appartiennent à leurs auteurs et ne sont pas fournis :
> il faut déjà les avoir.

## Pourquoi ce projet

Le Pico-Terminal demande d'acheter une carte, un écran, des boutons et un lecteur NFC, puis
de tout souder. Un téléphone a déjà tout cela. Plutôt que de réécrire le programme, ce
projet **imite le matériel** : le code Python d'origine tourne sans modification, et une
nouvelle version du programme peut être reprise telle quelle.

## Comment ça marche

- Le code Python d'origine (`boot.py`, `code.py`, `lib/…`) s'exécute dans
  un interpréteur Python (Brython 3.15) placé dans un Web Worker de la
  WebView.
- Les modules natifs de CircuitPython (`board`, `digitalio`, `analogio`,
  `displayio`, `busdisplay`, `bitmaptools`, `rp2pio`, `pwmio`,
  `audiopwmio`, `audiomp3`, `storage`, `microcontroller`, `supervisor`,
  `rtc`, `wifi`…) sont réimplémentés dans `web/py/` et `web/hw.js`.
  Ils imitent le matériel : rendu displayio, quantification RGB565,
  rétroéclairage PWM, échelle de résistances des boutons (GP28), boutons
  A/B/C, mesure VSYS/STDBY (reprend la batterie du téléphone) et horloge
  DS3231 sur l'I2C (reprend l'heure du téléphone).
- Le son passe par le vrai programme PIO de `sound.py`, exécuté par un
  petit interpréteur PIO. Les MP3 sont lus par le téléphone, et le volume
  suit le PWM de GP15.
- La carte SD (`/sd`) et CIRCUITPY (`/`) sont intégrées à l'APK. Les
  écritures (config.json, sauvegardes d'album, nvm) vont dans le stockage
  privé de l'appli.
- `supervisor.reload()` et `microcontroller.reset()` redémarrent
  l'interpréteur, comme un vrai redémarrage logiciel ou matériel.

Sans rien de branché, les fonctions qui demandent une connexion se
comportent comme sur un Pico seul : Analyzer, Colosseum, SwanLink et
prises dmcomm/IR attendent puis expirent, et le WiFi ne trouve aucun réseau.

## NFC (PN532) et fente carte (v1.1)

- Le module PN532 (I2C 0x24 sur GP18/GP13) est émulé au niveau du protocole
  de trames. La bibliothèque `adafruit_pn532` et `pico_terminal/pn532.py`
  tournent donc sans modification. Le côté radio est le lecteur NFC du
  téléphone (mode lecteur NfcA) : InListPassiveTarget, InDataExchange et
  InCommunicateThru passent par `NfcA.transceive()`. Sur un téléphone sans
  NFC, le module est absent, comme sur un Pico où il n'est pas branché.
- `aesio` est un vrai AES (ECB/CBC/CTR), nécessaire pour déchiffrer les
  données du bracelet.
- Un appui long sur l'écran ouvre le choix de la fente : carte microSD
  fournie, carte DiM (image .bin de 2 Mo, puce MX25L1606E C2 20 16 imitée,
  écritures conservées) ou fente vide. Changer de carte redémarre le Pico.
  Le menu DiMCard, et donc « NFC Battle », n'apparaît qu'avec une carte DiM
  dans la fente, comme sur l'appareil.

Commandes physiques : flèches, Entrée ou Espace (B), Échap ou Retour arrière (C), manettes
et claviers Bluetooth. Haut+C redémarre, Bas+C coupe ou remet le son.

## Organisation

| Dossier | Contenu |
|---|---|
| `web/py/` | modules CircuitPython réécrits (`board`, `displayio`, `busio`…) |
| `web/hw.js`, `web/worker.js` | écran, son, boutons, exécution de Python |
| `android/` | coquille Android : WebView, fichiers, NFC |
| `tools/devserver.py` | même chose dans un navigateur, pour tester |

## Préparer et compiler (Linux)

1. **Programme** : copie le contenu de ta mémoire `CIRCUITPY` dans `fs/CIRCUITPY/` et celui de
   ta carte SD dans `fs/sd/`.
2. **Brython 3.15.0** : place-le dans `web/brython/`, avec la correction décrite dans
   `web/BRYTHON_PATCH.txt`.
3. **Outils** : dans `toolchain/`, mets `aapt2`, `android.jar` (API 35), `dx.jar` et
   `apksigner.jar`. Il faut aussi un JDK, Python 3 et `zip`.
4. Compile :

```bash
KS_PASS='ton-mot-de-passe' ./android/build.sh      # -> android/out/Pico-Terminal.apk
```

Le premier lancement crée ta clé `android/release.p12`. Garde-la hors du dépôt : une mise à
jour doit être signée avec la même.

Pour tester dans un navigateur : `python3 tools/devserver.py`, puis http://localhost:8800.
Le faux bracelet NFC de cet outil a besoin de deux clés, qui ne sont pas fournies : passe les
tiennes dans les variables `VB_KEY1` et `VB_KEY2`. Le reste fonctionne sans elles.

## À savoir avant de partager un APK

L'APK produit contient le programme et les images que tu as fournis. Il est donc réservé à
ton usage personnel, sauf accord de leurs auteurs. Il dépasse aussi 100 Mo.

Les chemins de `android/build.sh` et `tools/devserver.py` ont été rendus génériques pour ce
dépôt. Cette version des scripts n'a pas encore servi à recompiler l'APK.

## Licences

`wificom-lib`, `dmcomm-python` et les bibliothèques Adafruit sont sous licence MIT. Certains
fichiers de `web/py/` en viennent et gardent leur en-tête. Projet de fan, sans lien avec
Bandai ni Raspberry Pi.
