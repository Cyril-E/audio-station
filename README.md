# MAP Station

MAP Station (*Multi-source Audio Player*) est un lecteur réseau pour Raspberry Pi et conteneur Proxmox VE. Le lecteur diffuse les radios, les podcasts et la bibliothèque vers des enceintes AirPlay 2 ou une sortie audio locale, même lorsque l’interface web est fermée.

| Source | Lecture |
| --- | --- |
| AirPlay | Le Pi reçoit le son d’un appareil Apple via Shairport Sync. Avec OwnTone, il peut aussi envoyer la lecture de MAP Station à une ou plusieurs enceintes AirPlay 2. [Réception AirPlay 2](docs/installation.md#airplay-2-et-multiroom), [sortie AirPlay 2](docs/installation.md#envoyer-la-lecture-vers-des-enceintes-airplay-2). |
| Bluetooth | Récepteur audio A2DP pour les téléphones, tablettes et ordinateurs compatibles. Disponible sur Raspberry Pi Lite et via le [relais Proxmox](docs/proxmox.md#recevoir-du-bluetooth-avec-un-adaptateur-de-lhôte). |
| Bibliothèque locale | Déposez vos fichiers audio depuis le navigateur pour les stocker et les écouter sur le Pi. |
| Bibliothèque NAS | Ajoutez vos partages SMB ou NFS par adresse depuis les réglages. MPD indexe les fichiers pour la recherche et la lecture. |
| DLNA / UPnP | Détectez et ajoutez les serveurs multimédias du réseau local, puis parcourez leurs dossiers et écoutez leurs fichiers audio. |
| Radios Internet | Recherchez une station par nom ou par pays. Le lecteur affiche le titre en direct lorsque le flux le transmet. |
| Matter Casting (bêta) | Envoyez une radio HTTPS à un récepteur Matter associé, équipé d’une application de lecture compatible. [Installation et compatibilité](docs/matter-casting.md). |
| Apple Podcasts | Recherche dans le catalogue Apple et écoute RSS, avec favoris, épisodes non lus et reprise à la dernière position. |
| YouTube et YouTube Music | Lecteurs officiels dans Chromium sur le Pi en mode Desktop. En mode Lite ou Desktop, le récepteur audio expérimental utilise [ytcast-open](docs/installation.md#youtube-cast-expérimental). |
| Apple Music | Lecteur web officiel en mode Desktop. La lecture du catalogue nécessite un abonnement et dépend de la prise en charge du contenu protégé par Chromium sur ce Pi. |

Sources techniques [Shairport Sync](https://github.com/mikebrady/shairport-sync), [MPD](https://mpd.readthedocs.io/en/stable/user.html), [catalogue Apple](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/Searching.html), [RSS Apple Podcasts](https://podcasters.apple.com/support/823-podcast-requirements), [lecteur web Apple Music](https://support.apple.com/en-gb/guide/music-web-review/apdm8de77edb/web).

## Piloter la musique

La barre du haut indique la pièce et la version de MAP Station. Utilisez l’icône
d’enceinte pour choisir la sortie audio et la roue dentée pour accéder aux réglages.
Le bouton lune ou soleil change le thème de ce navigateur.

Sur un grand écran, **À l’écoute** place la file d’attente à côté du lecteur.
Le volume et l’égaliseur restent sous les commandes de lecture. Sur téléphone,
un mini-lecteur apparaît en bas de l’écran quand les commandes sortent du champ.
Touchez le titre pour revenir au lecteur.

Sur la station maître, **Stations** regroupe les commandes et le volume de chaque pièce.
La [vue intégrée au tableau de bord](docs/installation.md#intégrer-la-vue-stations-dans-un-tableau-de-bord)
suit son mode clair ou sombre. Chaque pièce garde sa propre interface.

## Analyse audio à l’écoute

La page **À l’écoute** affiche un spectre en barres ou un spectrogramme défilant
pendant la lecture des fichiers, radios et podcasts dans MAP Station. Cela inclut
la lecture envoyée aux enceintes AirPlay 2 via OwnTone. La réception Bluetooth,
AirPlay, YouTube Cast et la lecture dans Chromium passent par leurs propres lecteurs.

L’égaliseur règle dix bandes de 32 Hz à 16 kHz, de −12 à +12 dB. Les réglages
s’appliquent automatiquement après une courte pause lorsque vous déplacez un curseur
ou utilisez le clavier. Le lecteur se recharge brièvement et reprend le titre en cours.
**Remettre à plat** rétablit 0 dB sur toutes les bandes.
Le curseur horizontal **Volume du lecteur** reste accessible lorsque l’égaliseur est replié.
Dans l’égaliseur, la **Balance stéréo** atténue le canal opposé à la direction choisie.
**Centrer** rétablit automatiquement l’équilibre. La station mémorise les réglages.
Les sources multicanales sont mixées en stéréo lorsque la balance est décalée.
**Enregistrer ce réglage** mémorise les dix gains et la balance sous le nom choisi.
Sélectionnez un préréglage dans la liste de l’égaliseur pour le retrouver
et l’appliquer automatiquement. L’égaliseur replié affiche le nom du préréglage actif.
La station conserve les préréglages et le navigateur mémorise la vue du spectre.

## Installation sur le Pi

Depuis le Terminal d’un Raspberry Pi sous Raspberry Pi OS Bookworm ou Trixie.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash
```

Pour installer aussi AirPlay 2 et le multiroom, lancez la commande avec l’option `--airplay2`.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash -s -- --airplay2
```

Au premier accès, créez le compte depuis l’interface web sur le réseau local. Choisissez un identifiant et un mot de passe d’au moins huit caractères. Le guide décrit les variantes Bluetooth et Desktop, la sélection de la sortie audio, le montage du NAS et les mises à jour. [Guide d’installation](docs/installation.md), [versions publiées](https://github.com/Cyril-E/audio-station/releases).

## Installation sur Proxmox VE

Depuis la racine du dépôt ou d’un paquet extrait sur le nœud Proxmox, lancez `bash deployment/proxmox.sh` en tant que root. Le script prépare un conteneur Debian 13 non privilégié sur `amd64` ou `arm64` et installe OwnTone pour la sortie AirPlay 2. [Guide Proxmox](docs/proxmox.md).

Le serveur MCP permet à un agent IA du réseau local de rechercher des morceaux, de lancer un album et de piloter la lecture. [Connexion d’un agent MCP](docs/installation.md#pilotage-par-un-agent-ia).

L’API HTTP permet à une télécommande, à un système domotique ou à un logiciel de consulter le titre en cours et de piloter le lecteur. [API de lecture et exemples](docs/api.md).

Les stations détectées sur le réseau peuvent recevoir les réglages d’une autre instance de MAP Station à l’aide d’un code temporaire. [Partage des réglages](docs/installation.md#partager-les-réglages-entre-stations).

## Aperçu sur le Mac

Avec Python 3.10 ou plus récent, depuis le dossier du projet.

```sh
python3 -m audio_station.server --demo
```

Ouvrez [l’aperçu local](http://127.0.0.1:8080). Les titres de démonstration simulent les commandes de lecture. La recherche de podcasts interroge le catalogue et les flux publics.

### Tests de l’interface

Les tests facultatifs démarrent leur propre serveur de démonstration sur le Mac.
Ils utilisent Node.js et Playwright. Pour les lancer depuis la racine du dépôt
avec les dépendances dans un dossier temporaire, exécutez les commandes suivantes.

```sh
outils=$(mktemp -d)
npm install --prefix "$outils" --no-save playwright@1.58.2
"$outils/node_modules/.bin/playwright" install chromium webkit
NODE_PATH="$outils/node_modules" node --test tests/web.test.cjs
NODE_PATH="$outils/node_modules" MAP_BROWSER=webkit node --test tests/web.test.cjs
```

## Pochette de démonstration

La pochette `audio_station/web/assets/demo-cover.jpg` a été créée avec l’outil ImageGen intégré.
