# Installer Audio Station sur Raspberry Pi

Audio Station s’installe sur Raspberry Pi OS Bookworm ou Trixie. Il faut un accès au Terminal du Pi, un compte autorisé à utiliser `sudo` et une connexion Internet pendant l’installation. Le mode Lite convient à un lecteur sans écran. Le mode Desktop permet aussi d’ouvrir les services web dans Chromium sur le Pi.

## Installation en une ligne

Exécutez cette commande dans le Terminal du Raspberry Pi. Le script télécharge la dernière version stable d’Audio Station, vérifie son empreinte SHA-256 et lance l’installation.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash
```

Pour activer aussi le récepteur Bluetooth en mode Lite, ajoutez `-s -- --bluetooth` après `bash`.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash -s -- --bluetooth
```

Avec Raspberry Pi OS Desktop, indiquez le compte qui ouvre le bureau du Pi.

```sh
curl -fsSL https://raw.githubusercontent.com/Cyril-E/audio-station/main/deployment/bootstrap.sh | bash -s -- --desktop votre_compte
```

En mode Desktop, lancez `/opt/audio-station/start-desktop` dans le Terminal du bureau ou reconnectez la session graphique. Audio Station démarre aux prochaines ouvertures du bureau.

Pour installer depuis une copie du dépôt, exécutez `sudo bash deployment/install.sh` depuis sa racine. Les options `--bluetooth`, `--desktop` et `--alsa` sont les mêmes.

## Première connexion

1. Depuis un appareil sur le même réseau, ouvrez `http://nom-du-pi.local:8080` ou `http://ADRESSE_DU_PI:8080`. Utilisez l’adresse indiquée à la fin de l’installation.
2. Connectez-vous avec l’identifiant **station** et le mot de passe initial généré pour ce Pi. En mode Lite, affichez-le dans le Terminal avec `sudo cat /var/lib/audio-station/access-code`. En mode Desktop, lisez `~/.local/state/audio-station/access-code` depuis le compte du bureau après son premier démarrage.
3. Choisissez un nouveau mot de passe d’au moins douze caractères. Audio Station l’exige avant de donner accès au lecteur. Vous pouvez ensuite le modifier dans **Réglages → Compte**.

Lors de la mise à niveau d’une ancienne installation, le code d’accès existant sert de mot de passe initial. L’interface web est conçue pour le réseau local ou un accès privé.

## Sortie audio et noms des récepteurs

Dans **Réglages → Sortie audio**, choisissez le jack, le HDMI, le DAC USB, la carte d’amplification I²S ou une autre sortie de lecture détectée sur le Pi. Après un branchement, cliquez sur **Redétecter**. Arrêtez une diffusion AirPlay, Bluetooth ou un service ouvert sur le bureau avant de changer de sortie. En mode Lite, le pilote de la carte doit être actif dans Raspberry Pi OS pour que la sortie apparaisse dans la liste.

Vous pouvez également définir la sortie dès l’installation en mode Lite avec `--alsa PÉRIPHÉRIQUE`. Utilisez `aplay -L` pour afficher les périphériques ALSA. Par exemple, une HiFiBerry DAC+ détectée sous le nom `sndrpihifiberry` peut être sélectionnée avec `--alsa plughw:CARD=sndrpihifiberry,DEV=0`.

Dans **Réglages**, renseignez séparément le nom de la pièce et les noms AirPlay et Bluetooth. Si une diffusion AirPlay est en cours, le récepteur annonce le nouveau nom après cette diffusion. Le nom Bluetooth s’applique à la prochaine activation du mode.

Pour écouter avec AirPlay depuis un iPhone, ouvrez le Centre de contrôle, touchez l’icône AirPlay de la lecture et choisissez le nom configuré. Pour jumeler un appareil Bluetooth, ouvrez **Bluetooth** dans Audio Station, activez le mode et cliquez sur **Jumeler un appareil**. Sur l’iPhone, choisissez son nom dans **Réglages → Bluetooth** dans les deux minutes. Réglez le volume sur l’appareil qui diffuse. Quittez le mode Bluetooth dans Audio Station pour retrouver AirPlay et le lecteur réseau.

Les paquets standard fournissent AirPlay classique. AirPlay 2 nécessite une compilation appropriée de Shairport Sync et le service NQPTP. Vous pouvez choisir ce binaire via `AUDIO_STATION_SHAIRPORT` dans `/etc/audio-station.env`. [Installation AirPlay 2 et NQPTP](https://github.com/mikebrady/shairport-sync/blob/master/BUILD.md).

## Bibliothèque NAS

Montez le partage en lecture seule sur `/srv/audio-station/music` avec le compte du service. Dans **Bibliothèque**, cliquez sur **Indexer le NAS**. Le point de montage peut être défini avec `AUDIO_STATION_MUSIC` dans `/etc/audio-station.env`.

Exemple d’entrée SMB dans `/etc/fstab`. Remplacez le NAS, le partage et les identifiants numériques. Utilisez ceux du compte `audio-station` en mode Lite ou ceux du compte du bureau en mode Desktop.

```fstab
//nas.local/Musique /srv/audio-station/music cifs credentials=/etc/audio-station-nas,ro,_netdev,nofail,x-systemd.automount,uid=UID,gid=GID,file_mode=0640,dir_mode=0750 0 0
```

Placez `username=…` et `password=…` dans `/etc/audio-station-nas`, accessible à root avec le mode `0600`. Avec NFS, utilisez le chemin d’export et des droits de lecture pour le compte du service.

## Services web

En mode Desktop, **Services → Ouvrir sur le Pi** lance le site officiel dans Chromium sur le Pi. Les comptes et playlists privées se gèrent dans ce navigateur. Apple Music demande un abonnement et une prise en charge du contenu protégé sur ce Pi. Pour contrôler la session graphique à distance, le Pi doit être associé à votre compte Raspberry Pi Connect et disposer d’une session Wayland ouverte. [Partage d’écran Raspberry Pi Connect](https://www.raspberrypi.com/documentation/services/connect.html#screen-sharing), [Apple Music sur le web](https://support.apple.com/en-gb/guide/music-web-review/apdm8de77edb/web).

## Mettre à jour

La version est affichée dans l’interface. Ouvrez **Réglages → Mises à jour**, vérifiez la dernière version stable, puis lancez l’installation quand le bouton est disponible. La station redémarre pour charger la nouvelle version. Les réglages et données sont conservés.

Vous pouvez aussi relancer la commande d’installation GitHub avec le mode correspondant à l’installation. [Versions publiées](https://github.com/Cyril-E/audio-station/releases).

## Exploitation

- En mode Lite, redémarrez la station avec `sudo systemctl restart audio-station`. Consultez les journaux avec `journalctl -u audio-station -n 60`.
- En mode Desktop, utilisez `systemctl --user restart audio-station-desktop` et `journalctl --user -u audio-station-desktop -n 60`.
- Audio Station gère ses propres instances de MPD et de Shairport Sync. Si les unités système de ces logiciels sont déjà actives, décidez quelle installation doit gérer votre sortie audio avant de les désactiver.
