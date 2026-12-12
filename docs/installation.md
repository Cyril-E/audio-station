# Installer MAP Station sur Raspberry Pi

MAP Station s’installe sur Raspberry Pi OS Bookworm ou Trixie. Il faut un accès au Terminal du Pi, un compte autorisé à utiliser `sudo` et une connexion Internet pendant l’installation. Le mode Lite convient à un lecteur sans écran. Le mode Desktop permet aussi d’ouvrir les services web dans Chromium sur le Pi.

MAP Station peut aussi être hébergée dans un [conteneur Proxmox VE](proxmox.md).

## Installation en une ligne

Exécutez cette commande dans le Terminal du Raspberry Pi. Le script télécharge la dernière version stable de MAP Station, vérifie son empreinte SHA-256 et lance l’installation.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash
```

Pour activer AirPlay 2 dès l’installation, ajoutez `--airplay2`. Le Pi compile Shairport Sync et NQPTP, puis configure le récepteur et le service de synchronisation. Prévoyez quelques minutes de compilation sur un Pi 3B. Vous pouvez combiner cette option avec celles décrites ci-dessous.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash -s -- --airplay2
```

Pour activer aussi le récepteur Bluetooth en mode Lite, ajoutez `-s -- --bluetooth` après `bash`.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash -s -- --bluetooth
```

Avec Raspberry Pi OS Desktop, indiquez le compte qui ouvre le bureau du Pi.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash -s -- --desktop votre_compte
```

En mode Desktop, lancez `/opt/audio-station/start-desktop` dans le Terminal du bureau ou reconnectez la session graphique. MAP Station démarre aux prochaines ouvertures du bureau.

Pour installer depuis une copie du dépôt, exécutez `sudo bash deployment/install.sh` depuis sa racine. Les options `--airplay2`, `--bluetooth`, `--desktop` et `--alsa` sont les mêmes.

## Première connexion

1. Depuis un appareil sur le même réseau, ouvrez `http://nom-du-pi.local:8080` ou `http://ADRESSE_DU_PI:8080`. Utilisez l’adresse indiquée à la fin de l’installation.
2. Sous **Configurer la station**, choisissez votre identifiant et un mot de passe d’au moins huit caractères, puis cliquez sur **Créer le compte**.

Dans **Réglages → Compte**, utilisez votre mot de passe actuel pour modifier votre identifiant ou choisir un nouveau mot de passe. Une modification des identifiants révoque les autres sessions.

Cochez **Rester connecté sur cet appareil** pour garder la session sur ce navigateur pendant un an, même après un redémarrage du Pi. La déconnexion ou la désactivation de la case révoque la session mémorisée.

Après une mise à jour, les comptes déjà créés continuent de fonctionner avec leurs identifiants habituels. La création du compte est disponible sur le réseau local tant que la station attend sa configuration.

## Sortie audio et noms des récepteurs

Dans **Réglages → Sortie audio**, choisissez le jack, le HDMI, le DAC USB, la carte d’amplification I²S ou une autre sortie de lecture détectée sur le Pi. Après un branchement, cliquez sur **Redétecter**. Arrêtez une diffusion AirPlay, Bluetooth ou un service ouvert sur le bureau avant de changer de sortie. En mode Lite, le pilote de la carte doit être actif dans Raspberry Pi OS pour que la sortie apparaisse dans la liste.

Vous pouvez également définir la sortie dès l’installation en mode Lite avec `--alsa PÉRIPHÉRIQUE`. Utilisez `aplay -L` pour afficher les périphériques ALSA. Par exemple, une HiFiBerry DAC+ détectée sous le nom `sndrpihifiberry` peut être sélectionnée avec `--alsa plughw:CARD=sndrpihifiberry,DEV=0`.

Dans **Réglages**, renseignez séparément le nom de la pièce et les noms AirPlay et Bluetooth. Si une diffusion AirPlay est en cours, le récepteur annonce le nouveau nom après cette diffusion. Le nom Bluetooth s’applique à la prochaine activation du mode.

Pour écouter avec AirPlay depuis un iPhone, ouvrez le Centre de contrôle, touchez l’icône AirPlay de la lecture et choisissez le nom configuré.

Pour jumeler un appareil Bluetooth, cliquez sur **Jumeler un appareil** dans la carte **Bluetooth**. Ce bouton active le récepteur et ouvre le jumelage pendant deux minutes. Sur l’iPhone, sélectionnez le nom Bluetooth de la station dans **Réglages → Bluetooth**. Terminez une diffusion AirPlay ou YouTube Cast en cours avant de passer au Bluetooth.

La fenêtre **Bluetooth** affiche les appareils jumelés et leur état de connexion. **Oublier** retire le jumelage de l’appareil choisi. Pour réutiliser un appareil déjà jumelé, cliquez sur **Activer le Bluetooth**. Réglez le volume sur l’appareil qui diffuse. Quittez le mode Bluetooth dans MAP Station pour retrouver AirPlay et le lecteur réseau.

### AirPlay 2 et multiroom

L’installation standard utilise AirPlay classique. À partir de la version 1.8.0, utilisez `--airplay2` avec la commande d’installation pour ajouter Shairport Sync et NQPTP, en mode Lite ou Desktop. Vous pouvez relancer la commande avec cette option sur une station déjà installée en reprenant son mode actuel. La diffusion simultanée depuis un iPhone vers le Pi et des HomePod a été validée sur un Raspberry Pi 3B sous Trixie 64 bits, équipé d’un HiFiBerry DAC+, avec Shairport Sync 5.6.3 et NQPTP 1.2.9. [Installation en une ligne](#installation-en-une-ligne), [Multiroom dans Shairport Sync](https://github.com/mikebrady/shairport-sync/blob/5.6.3/AIRPLAY2.md#what-works).

#### Installation manuelle en mode Lite

Installez d’abord les dépendances de compilation indiquées pour Debian, dont `libplist-utils`, ainsi que `systemd-dev` sur Trixie. Suivez le guide Linux de NQPTP pour compiler et installer son service système à partir du tag `1.2.9`. Compilez ensuite Shairport Sync avec les commandes ci-dessous. MAP Station lance le récepteur avec la sortie audio sélectionnée dans ses réglages. [Dépendances de compilation](https://github.com/mikebrady/shairport-sync/blob/5.6.3/BUILD.md#2-get-tools-and-libraries), [Installation de NQPTP](https://github.com/mikebrady/nqptp/blob/1.2.9/README.md#build-and-install).

```sh
git clone --branch 5.6.3 --depth 1 https://github.com/mikebrady/shairport-sync.git
cd shairport-sync
autoreconf -fi
./configure --prefix=/usr/local --sysconfdir=/etc --with-alsa --with-soxr \
    --with-avahi --with-ssl=openssl --with-airplay-2
make
sudo install -D -m 0755 ./shairport-sync /usr/local/libexec/audio-station-airplay2/shairport-sync
```

Créez le dossier `/etc/systemd/system/audio-station.service.d` si nécessaire, puis ajoutez-y un fichier `91-airplay2.conf` avec le contenu suivant. Si `AUDIO_STATION_SHAIRPORT` est déjà défini dans `/etc/audio-station.env`, mettez aussi ce chemin à jour dans ce fichier.

```ini
[Unit]
Wants=nqptp.service
After=nqptp.service

[Service]
Environment=AUDIO_STATION_SHAIRPORT=/usr/local/libexec/audio-station-airplay2/shairport-sync
```

Arrêtez la lecture sur le Pi avant de démarrer NQPTP et de redémarrer MAP Station.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now nqptp.service
sudo systemctl restart audio-station.service
```

Vérifiez que `nqptp.service` est actif avec `systemctl is-active nqptp.service` et que `avahi-browse -rt _airplay._tcp` affiche le nom AirPlay de la station sur le port TCP 7000. Sur l’iPhone relié au même réseau, lancez un morceau, puis sélectionnez le Pi et les autres enceintes dans **Centre de contrôle → AirPlay**. Vérifiez que les enceintes restent synchronisées pendant la lecture, la pause et la reprise. [Sélection de plusieurs enceintes depuis l’iPhone](https://support.apple.com/fr-ca/105068).

## Envoyer la lecture vers des enceintes AirPlay 2

La sortie AirPlay 2 envoie la lecture de MAP Station vers une ou plusieurs enceintes du réseau, comme des HomePod. Elle utilise une instance d’OwnTone réservée à la station. MPD lui transmet le son des radios, des podcasts et des bibliothèques. L’API d’OwnTone écoute en local sur le Pi. [OwnTone et AirPlay](https://owntone.github.io/owntone-server/audio-outputs/airplay/).

Sur Raspberry Pi OS Trixie 64 bits, le paquet GitHub installe OwnTone et ses bibliothèques lors de l’installation ou de la mise à jour de MAP Station. La station lance OwnTone à la première détection des enceintes.

Sur un Pi qui utilise une autre version du système, compilez OwnTone depuis votre compte ordinaire après avoir installé ses dépendances. Une installation manuelle conserve la priorité sur le moteur fourni dans le paquet.

```sh
sudo apt install build-essential ca-certificates curl pkg-config python3 xz-utils \
  libconfuse-dev libunistring-dev libsqlite3-dev libavcodec-dev libavformat-dev \
  libavfilter-dev libavutil-dev libswscale-dev libasound2-dev libxml2-dev \
  libgcrypt20-dev libavahi-client-dev zlib1g-dev libevent-dev libplist-dev \
  libsodium-dev libjson-c-dev libcurl4-openssl-dev libprotobuf-c-dev uuid-dev libmount-dev
bash /opt/audio-station/build-owntone.sh "$HOME/audio-station-owntone"
sudo install -D -m 0755 "$HOME/audio-station-owntone/sbin/owntone" \
  /usr/local/libexec/audio-station/owntone/sbin/owntone
sudo install -D -m 0644 "$HOME/audio-station-owntone/lib/owntone/owntone-sqlext.so" \
  /usr/local/libexec/audio-station/owntone/lib/owntone/owntone-sqlext.so
sudo systemctl restart audio-station
```

En mode Desktop, redémarrez avec `systemctl --user restart audio-station-desktop`. Dans **Réglages → Sortie audio → Enceintes AirPlay 2**, cliquez sur **Détecter les enceintes**, cochez les destinations et cliquez sur **Utiliser les enceintes choisies**. Pour un premier essai, cochez un seul HomePod et lancez une radio. Le volume dans MAP Station règle le niveau du flux envoyé.

**Retirer les enceintes sélectionnées** rétablit la sortie locale. Au redémarrage de MAP Station, le lecteur reprend la sortie du Pi. Si OwnTone s’arrête pendant l’écoute, la station met le lecteur en pause.

## Matter Casting (bêta)

La bêta permet de choisir un récepteur et de lui envoyer une radio publique HTTPS. Le récepteur ouvre lui-même le flux. [Guide Matter Casting](matter-casting.md).

## Bibliothèque locale et file d’attente

Dans **Bibliothèque**, déposez des fichiers audio sur la zone d’import ou cliquez pour les sélectionner. La station les conserve dans `/srv/audio-station/music/audio-station-imports` et les indexe dans **Fichiers déposés sur le Pi**. La limite est de 512 Mio par fichier. Un fichier portant le même nom est refusé pour préserver le morceau enregistré.

Dans **Bibliothèque → Gérer les fichiers déposés**, utilisez la corbeille à côté du fichier, puis confirmez sa suppression définitive du Pi. La liste affiche aussi les fichiers en attente d’indexation. MAP Station retire le titre de la bibliothèque et de la file d’attente lors de la réindexation. Pour supprimer le titre sélectionné pendant la lecture ou la pause, arrêtez le lecteur ou choisissez un autre morceau.

Si le dossier musical principal du Pi correspond à un montage NAS, utilisez un dossier musical local et ajoutez le NAS dans les réglages de bibliothèques réseau pour activer le dépôt sur le Pi.

Dans la file d’attente, utilisez la poignée d’un morceau pour le déplacer sans interrompre le morceau en cours. Au clavier, la poignée permet aussi de déplacer un titre.

### Partager le dossier des dépôts sur le réseau

À partir de la version 1.7.0, ouvrez **Réglages → Partage réseau des fichiers déposés**, puis cliquez sur **Activer le partage SMB**. La première activation installe Samba et vérifie l’accès au partage sur le Pi.

Quand le partage est actif, copiez son adresse et son nom d’utilisateur. Cliquez sur **Afficher le mot de passe** pour le copier. Le mot de passe s’affiche une fois. Vous pouvez en générer un nouveau depuis les mêmes réglages.

Sur le Mac, choisissez **Finder → Aller → Se connecter au serveur**, puis saisissez l’adresse affichée, par exemple `smb://nom-du-pi.local/AudioStation`. Sélectionnez **Utilisateur référencé** et utilisez le compte et le mot de passe SMB. Le partage est chiffré et accessible depuis le réseau local. [Connexion SMB depuis le Finder](https://support.apple.com/guide/mac-help/connect-mac-shared-computers-servers-mchlp1140/mac).

Vous pouvez copier des fichiers et des sous-dossiers dans le partage. MAP Station indexe les changements dans **Bibliothèque → Fichiers déposés sur le Pi**. Pour fermer le partage, utilisez **Désactiver le partage SMB** dans les réglages.

## Bibliothèque NAS

Dans **Réglages → Bibliothèques réseau**, donnez un nom à votre partage et saisissez son adresse, par exemple `smb://nas.local/Musique` ou `nfs://nas.local/export/musique?version=4`. Si SMB exige une connexion, indiquez le nom d’utilisateur et le mot de passe dans **Identifiants SMB**. Préférez un compte NAS en lecture seule. Les données du compte restent dans le dossier de données privé de la station.

Une fois le partage connecté, ouvrez-le dans **Bibliothèque → Dossiers et partages NAS**. La première indexation peut prendre du temps. Le bouton **Indexer la bibliothèque** actualise les dossiers et les partages enregistrés. Pour NFS, l’export doit autoriser la lecture depuis le Pi. [Accès aux partages réseau avec MPD](https://mpd.readthedocs.io/en/stable/protocol.html#mounts-and-neighbors).

Un partage déjà monté par le système reste accessible sous `/srv/audio-station/music`. Le point de montage peut être défini avec `AUDIO_STATION_MUSIC` dans `/etc/audio-station.env`. Pour cette méthode, voici un exemple SMB dans `/etc/fstab`. Remplacez le NAS, le partage et les identifiants numériques. Utilisez ceux du compte `audio-station` en mode Lite ou ceux du compte du bureau en mode Desktop.

```fstab
//nas.local/Musique /srv/audio-station/music cifs credentials=/etc/audio-station-nas,ro,_netdev,nofail,x-systemd.automount,uid=UID,gid=GID,file_mode=0640,dir_mode=0750 0 0
```

Placez `username=…` et `password=…` dans `/etc/audio-station-nas`, accessible à root avec le mode `0600`. Avec NFS, utilisez le chemin d’export et des droits de lecture pour le compte du service.

## Serveurs DLNA / UPnP

Dans **Réglages → Serveurs DLNA / UPnP**, cliquez sur **Détecter les serveurs**, puis ajoutez le serveur voulu. Il apparaît ensuite dans le sélecteur de **Bibliothèque**. Parcourez ses dossiers, lancez un titre ou ajoutez-le à la file d’attente. Le Pi et le serveur doivent partager un réseau local IPv4 où la découverte SSDP circule. L’interface affiche les ressources audio proposées par le serveur via HTTP.

Dans un dossier DLNA, **Lire le dossier** lance le premier morceau et poursuit dans l’ordre fourni par le serveur. Cette action désactive la lecture aléatoire. **Ajouter le dossier à la file** place tous ses morceaux en fin de file et laisse la lecture en cours continuer. Les deux actions incluent les sous-dossiers.

Pendant la lecture ou la pause, le mini-lecteur apparaît en bas de l’écran si vous faites défiler **À l’écoute** au-delà du lecteur ou si vous ouvrez la bibliothèque, les podcasts, les radios, les services ou les réglages. Touchez le titre pour revenir à **À l’écoute**. Dans **Stations**, chaque pièce dispose de ses propres commandes.

## Radios Internet

Dans **Radios**, choisissez **France** pour retrouver d’abord les antennes nationales, régionales et thématiques dont les flux ont été vérifiés. **Afficher plus de radios** ouvre la suite des résultats de l’annuaire. Vous pouvez aussi chercher une station par nom ou choisir un autre pays. **Écouter** lance le direct sur le Pi. Les stations que vous ajoutez aux **Favoris** restent accessibles depuis le haut de la page.

Pour une station absente du catalogue, utilisez **Ajouter une radio par URL**. Donnez-lui un nom et saisissez l’adresse publique d’un flux MP3, AAC ou Ogg, ou d’une liste M3U ou PLS qui mène à un flux direct. Quand plusieurs adresses sont disponibles pour une station, MAP Station essaie une autre adresse si la première échoue. [Annuaire Radio Browser](https://www.radio-browser.info/).

Quand le flux transmet un titre au format ICY, MAP Station l’affiche dans le lecteur et le mini-lecteur avec le nom de la station. Pour les autres flux, le lecteur affiche le nom de la station. [Métadonnées ICY dans MPD](https://mpd.readthedocs.io/en/stable/user.html#icy-metadata).

## Favoris de podcasts

Dans **Podcasts**, ouvrez une émission ou son flux RSS, puis choisissez **Ajouter aux favoris**. Le nombre d’épisodes non lus est actualisé à l’ouverture du flux. Dès qu’un épisode commence à jouer, la station le marque comme lu. Le bouton **Tout marquer comme lu** agit sur le flux ouvert. Chaque épisode peut également être marqué comme lu ou non lu.

Lorsque vous rouvrez un épisode interrompu, **Reprendre à…** indique la position mémorisée sur le Pi. La reprise fonctionne aussi pour les épisodes hors favoris et après redémarrage. À la fin d’un épisode, MAP Station efface son point de reprise. Le serveur du podcast doit permettre le déplacement dans le flux.

## Apparence et sauvegarde

En haut de l’écran, utilisez le bouton en forme d’enceinte pour accéder à **Sortie audio** et la roue dentée pour ouvrir **Réglages**. Les raccourcis des réglages donnent directement accès aux partages réseau, aux serveurs DLNA, à l’apparence, aux mises à jour et au mode multi-stations.

Le bouton lune ou soleil passe du mode clair au mode sombre et inversement. Dans **Réglages → Apparence**, choisissez le mode clair, sombre ou celui du système et une palette. **Maison** reprend les couleurs des tableaux de bord Maison et s’applique par défaut. Le navigateur mémorise ce choix et la dernière vue de l’analyse audio, **Barres** ou **Spectrogramme**.

Dans **Réglages → Sauvegarde des réglages**, téléchargez le fichier JSON ou restaurez une sauvegarde. Le fichier contient l’identité, la sortie audio, les bibliothèques et l’apparence. La restauration ajoute les bibliothèques sauvegardées et conserve les autres. Elle conserve les identifiants SMB déjà enregistrés pour une adresse et demande de les ressaisir si le partage protégé n’existe pas sur le Pi. Les identifiants, sessions, jetons MCP et API, fichiers audio, favoris de podcasts et états de lecture restent sur la station.

Dans **Réglages → Stations sur le réseau**, lancez la détection des autres instances de MAP Station. Les stations doivent partager un réseau où les annonces mDNS sont transmises.

## Piloter plusieurs MAP Stations

Sur la station qui servira de maître, ouvrez **Réglages → Interface multi-stations → Activer**.
L’onglet **Stations** affiche la lecture et le volume par pièce, avec les commandes de lecture et un lien vers chaque interface.
Chaque station garde son lecteur et sa file d’attente. Pour une diffusion AirPlay, Bluetooth ou YouTube Cast, les commandes restent sur l’appareil qui diffuse.

1. Dans l’onglet **Stations**, choisissez **Ajouter une station**. Sélectionnez une station détectée ou saisissez son adresse locale, par exemple `http://chambre.local:8080`.
2. Sur cette station, ouvrez **Réglages → API de lecture** et créez un jeton dédié à la station maître.
3. Copiez le jeton et cliquez sur **Associer**. La station maître vérifie l’accès avant de l’enregistrer et les autres navigateurs qui se connectent au maître retrouvent la même liste.

Le jeton est conservé sur le maître. Vous pouvez le remplacer avec **Modifier** sur la carte de la pièce et le révoquer dans les réglages de la station associée.
Le maître et les autres stations doivent pouvoir se joindre sur le réseau privé.

### Écouter la même musique dans plusieurs pièces

1. Sur la station maître, choisissez un morceau, une radio ou un podcast.
2. Dans **Stations → Lecture synchronisée**, cochez au moins deux pièces disponibles, puis choisissez **Lire en groupe**. La file d’attente de la station maître alimente toutes les pièces cochées.
3. Réglez le **Volume par pièce**, ou suspendez la lecture de tout le groupe avec **Mettre en pause**. **Arrêter le groupe** rend les commandes individuelles aux pièces.

Si le maître ne parvient plus à actualiser l’état du groupe, il affiche un avertissement et réessaie automatiquement. **Arrêter le groupe** reste accessible si un groupe était actif au dernier relevé.

La lecture synchronisée nécessite MAP Station 1.15.1 ou une version ultérieure sur le maître et dans chaque pièce sélectionnée. Lisez le groupe depuis la bibliothèque, les radios ou les podcasts du maître.

### Intégrer la vue Stations dans un tableau de bord

La vue **Stations** sans menu est accessible sous `/embed/stations/` sur le maître. Elle s’intègre dans une iframe de même origine via le serveur web du tableau de bord. Au premier accès sur ce tableau de bord, connectez-vous avec le compte MAP Station.

La vue reprend le mode clair ou sombre du tableau de bord si la page parente de même origine utilise `data-theme="light"` ou `data-theme="dark"` sur la balise `<html>`. Elle suit les changements de thème à l’écran et conserve les préférences de l’interface individuelle. En l’absence de thème explicite, elle suit celui du système.

Exemple pour Nginx. Remplacez `map-station.local` par l’adresse du maître.

```nginx
location = /map-station {
    return 308 /map-station/;
}

location = /map-station/open {
    return 302 http://map-station.local:8080/;
}

location ^~ /map-station/ {
    proxy_pass http://map-station.local:8080/embed/stations/;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_cookie_path /embed/stations/ /map-station/;
}
```

Utilisez `<iframe src="/map-station/" title="MAP Station"></iframe>`. Le proxy conserve le contrôle d’origine des commandes et limite le cookie de la vue à son sous-chemin. Le lien vers le lecteur complet utilise la route `/map-station/open`.

## Partager les réglages entre stations

Les deux stations doivent utiliser la version 1.4.0 ou une version ultérieure.

1. Sur la station qui reçoit les réglages, ouvrez **Réglages → Stations sur le réseau** et cliquez sur **Créer un code de réception**.
2. Sur la station qui envoie, cliquez sur **Détecter les stations**, puis sur **Partager les réglages** à côté de la destination. Saisissez le code, choisissez les réglages à inclure et cliquez sur **Envoyer les réglages**.
3. Sur la station destinataire, vérifiez le nom de l’expéditeur et le contenu proposé, puis cliquez sur **Accepter les réglages**.

Les bibliothèques sont ajoutées à celles déjà présentes. Le nom de la pièce, ses noms AirPlay et Bluetooth et sa sortie audio sont conservés par défaut. Cochez les options correspondantes pour les partager. L’apparence s’applique au navigateur qui accepte le transfert.

Le code à usage unique expire au bout de cinq minutes. Les réglages sont chiffrés pendant le transfert. Les mots de passe, les sessions, les jetons MCP et les fichiers audio restent sur leur station. Comme lors d’une restauration JSON, les identifiants d’un partage SMB protégé sont à saisir sur la destination si ce partage y était absent.

## Pilotage par un agent IA

Dans **Réglages → Pilotage par un agent IA**, créez un jeton et copiez-le dans le client MCP. Utilisez l’adresse de la station avec le chemin `/mcp` et le transport **Streamable HTTP**. Configurez l’en-tête `Authorization: Bearer VOTRE_JETON`. Le jeton s’affiche à sa création. Régénérer le jeton révoque le précédent.

Utilisez ce point de connexion depuis le réseau local ou via un accès privé. Avec un client hors de ce réseau, vous pouvez établir un tunnel SSH et utiliser `http://127.0.0.1:18080/mcp`.

```sh
ssh -N -L 18080:127.0.0.1:8080 votre_compte@nom-du-pi.local
```

Connectez l’agent à la station de la pièce voulue, puis demandez par exemple « Lance l’album *Arrival* d’ABBA dans la salle de bain ». Le serveur identifie la pièce, cherche des titres et albums dans la bibliothèque locale et les sources réseau, puis pilote la lecture. Pour un serveur DLNA dépourvu de fonction de recherche, MAP Station parcourt un nombre limité de dossiers. [Transport Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports#streamable-http).

## Connecter un périphérique externe

À partir de la version 1.6.0, ouvrez **Réglages → API de lecture** pour créer un jeton par appareil. Votre périphérique peut lire l’état de la station et piloter son lecteur avec des requêtes HTTP. [Adresses, commandes et exemples](api.md).

## Services web

En mode Desktop, **Services → Ouvrir sur le Pi** lance le site officiel dans Chromium sur le Pi. Les comptes et playlists privées se gèrent dans ce navigateur. Apple Music demande un abonnement et une prise en charge du contenu protégé sur ce Pi. Pour contrôler la session graphique à distance, le Pi doit être associé à votre compte Raspberry Pi Connect et disposer d’une session Wayland ouverte. [Partage d’écran Raspberry Pi Connect](https://www.raspberrypi.com/documentation/services/connect.html#screen-sharing), [Apple Music sur le web](https://support.apple.com/en-gb/guide/music-web-review/apdm8de77edb/web).

## YouTube Cast expérimental

Cette option utilise `ytcast-open` pour recevoir l’audio de YouTube et de YouTube Music via DIAL sur le réseau local. La détection dans l’application et la lecture dépendent de la compatibilité de YouTube. Utilisez cette option sur un réseau de confiance, avec le téléphone et le Pi sur le même réseau IPv4. La découverte utilise SSDP (UDP 1900) et DIAL (TCP 8008).

Sur le Pi, installez les outils de compilation et [Rust](https://rustup.rs/) en version 1.89 ou plus récente. Compilez ensuite depuis votre compte ordinaire. La compilation peut prendre plusieurs minutes sur un Pi 3B.

```sh
sudo apt install build-essential ca-certificates curl protobuf-compiler python3
bash /opt/audio-station/build-ytcast.sh "$HOME/audio-station-receiver"
sudo install -D -m 0755 "$HOME/audio-station-receiver/ytcast-open" /usr/local/libexec/audio-station/ytcast-open
```

Dans **À l’écoute → YouTube Cast**, choisissez **Activer le récepteur**. Une fois le récepteur prêt, ouvrez la liste Cast dans YouTube ou YouTube Music et sélectionnez le nom de la pièce. Le volume et la lecture se pilotent depuis l’application de diffusion. **Quitter YouTube Cast** rend la sortie à la station. La file locale est conservée et la lecture interrompue reste en pause.

Le récepteur utilise une instance MPD séparée accessible uniquement depuis le Pi. Le script prépare une version précise de `ytcast-open` avec le flux audio local au Pi. [Code de ytcast-open](https://github.com/mthwJsmith/ytcast-open).

## Mettre à jour

La version figure en haut de la page, à côté du nom MAP Station, au-dessus du nom de la pièce. Quand une mise à jour est disponible, cliquez sur son indication pour ouvrir **Mises à jour** dans les réglages. Vous pouvez aussi y vérifier la dernière version stable et lancer son installation. La station redémarre pour charger la nouvelle version. Les réglages et données sont conservés.

Vous pouvez aussi relancer la commande d’installation GitHub avec le mode correspondant à l’installation. [Versions publiées](https://github.com/Cyril-E/audio-station/releases).

### Lancer une mise à jour par SSH

Sur Raspberry Pi Lite ou dans un conteneur LXC, la commande suivante demande au service de mise à jour d’installer la dernière version stable publiée sur GitHub.

```sh
sudo -u audio-station /opt/audio-station/map-station-update
```

Pour autoriser cette seule commande sans saisie de mot de passe, ouvrez `sudo visudo -f /etc/sudoers.d/map-station-update` et ajoutez la règle suivante en remplaçant `mon_compte` par le compte SSH autorisé.

```sudoers
mon_compte ALL=(audio-station) NOPASSWD: NOSETENV: /opt/audio-station/map-station-update ""
```

La commande s’exécute avec le compte du service, sans argument. Elle utilise la même vérification de la publication et du paquet que le bouton de mise à jour. La règle se retire en supprimant ce fichier dédié avec les droits d’administration.

## Exploitation

- En mode Lite, redémarrez la station avec `sudo systemctl restart audio-station`. Consultez les journaux avec `journalctl -u audio-station -n 60`.
- En mode Desktop, utilisez `systemctl --user restart audio-station-desktop` et `journalctl --user -u audio-station-desktop -n 60`.
- MAP Station gère ses propres instances de MPD et de Shairport Sync. Si les unités système de ces logiciels sont déjà actives, décidez quelle installation doit gérer votre sortie audio avant de les désactiver.
