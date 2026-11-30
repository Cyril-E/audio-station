# Audio Station

Lecteur réseau pour les enceintes reliées à un Raspberry Pi. L’iPhone peut diffuser vers le Pi par AirPlay. Pour le NAS et les podcasts publics, le Raspberry Pi lit le son directement et continue lorsque vous fermez l’interface web.

| Source | Lecture |
| --- | --- |
| AirPlay | Récepteur Shairport Sync pour iPhone, iPad et Mac. Avec AirPlay 2, l’iPhone peut diffuser sur le Pi et d’autres enceintes en même temps. [Configuration AirPlay 2](docs/installation.md#airplay-2-et-multiroom). |
| Bluetooth | Récepteur audio A2DP pour les téléphones, tablettes et ordinateurs compatibles. Activez le mode Bluetooth depuis l’interface en mode Lite. |
| Bibliothèque locale | Déposez vos fichiers audio depuis le navigateur pour les stocker et les écouter sur le Pi. |
| Bibliothèque NAS | Ajoutez vos partages SMB ou NFS par adresse depuis les réglages. MPD indexe les fichiers pour la recherche et la lecture. |
| DLNA / UPnP | Détectez et ajoutez les serveurs multimédias du réseau local, puis parcourez leurs dossiers et écoutez leurs fichiers audio. |
| Radios Internet | Recherchez une station par nom ou par pays et écoutez son flux en direct sur le Pi. |
| Apple Podcasts | Recherche dans le catalogue Apple et écoute depuis le flux RSS de l’éditeur, avec favoris et suivi des épisodes non lus. |
| YouTube et YouTube Music | Lecteurs officiels dans Chromium sur le Pi en mode Desktop. Ouvrez le service ou collez un lien de playlist. Les listes privées demandent une connexion dans Chromium. |
| Apple Music | Lecteur web officiel en mode Desktop. La lecture du catalogue nécessite un abonnement et dépend de la prise en charge du contenu protégé par Chromium sur ce Pi. |

Sources techniques [Shairport Sync](https://github.com/mikebrady/shairport-sync), [MPD](https://mpd.readthedocs.io/en/stable/user.html), [catalogue Apple](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/Searching.html), [RSS Apple Podcasts](https://podcasters.apple.com/support/823-podcast-requirements), [lecteur web Apple Music](https://support.apple.com/en-gb/guide/music-web-review/apdm8de77edb/web).

## Installation sur le Pi

Depuis le Terminal d’un Raspberry Pi sous Raspberry Pi OS Bookworm ou Trixie.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash
```

Le compte initial est `station`. Le mot de passe de démarrage est généré pour chaque Pi et doit être remplacé lors de la première connexion. Le guide décrit les variantes Bluetooth et Desktop, la sélection de la sortie audio, le montage du NAS et les mises à jour. [Guide d’installation](docs/installation.md), [versions publiées](https://github.com/Cyril-E/audio-station/releases).

Le serveur MCP permet à un agent IA du réseau local de rechercher des morceaux, de lancer un album et de piloter la lecture. [Connexion d’un agent MCP](docs/installation.md#pilotage-par-un-agent-ia).

L’API HTTP permet à une télécommande, à un système domotique ou à un logiciel de consulter le titre en cours et de piloter le lecteur. [API de lecture et exemples](docs/api.md).

Les stations détectées sur le réseau peuvent recevoir les réglages d’une autre Audio Station à l’aide d’un code temporaire. [Partage des réglages](docs/installation.md#partager-les-réglages-entre-stations).

## Aperçu sur le Mac

Avec Python 3.10 ou plus récent, depuis le dossier du projet.

```sh
python3 -m audio_station.server --demo
```

Ouvrez [l’aperçu local](http://127.0.0.1:8080). Les titres de démonstration simulent les commandes de lecture. La recherche de podcasts interroge le catalogue et les flux publics.

## Pochette de démonstration

La pochette `audio_station/web/assets/demo-cover.jpg` a été créée avec l’outil ImageGen intégré.

<details>
<summary>Prompt de génération</summary>

> Asset for a French local-network hifi player: one square album cover entirely filled by an editorial still-life photograph. A broad translucent forest-green vinyl record, grooves clearly visible, with a small burnt-orange blank center label and tiny spindle hole, seen straight overhead at a slight diagonal perspective, crossing over simple deep pine-green and dusty sage sheets of textured paper. A strong warm slanted ray of evening sunlight breaks across the composition, leaving sharp olive shadows. Subtle analog grain, fine record grooves, understated minimal contemporary record-shop art direction. Close-up crop, record occupies most of the square, visually bold and legible at 120 px. The image is a flat full-bleed album cover suitable as digital artwork, with no packaging, no border, no lettering, no logos, no hands, no other objects.

</details>
