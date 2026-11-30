# Matter Casting (bêta)

Audio Station détecte les lecteurs Matter sur le réseau local, s’associe en utilisant le code affiché par le lecteur et lui envoie l’adresse d’une radio. L’appareil cible ouvre le flux audio. Le lecteur du Pi, sa file d’attente et son volume sont indépendants de cette diffusion.

## Récepteurs et sources

- La bêta vise les lecteurs Matter Casting qui génèrent un code d’association numérique et exposent les commandes `Content Launcher / LaunchURL` et `Media Playback / Stop`. La longueur du code peut varier selon le lecteur. Audio Station utilise la longueur annoncée quand elle est disponible.
- Les radios doivent fournir un flux audio direct et public en HTTPS. France Inter ou FIP peuvent servir de premier essai. Le récepteur doit prendre en charge le format audio du flux.
- La découverte d’un Echo Show ou d’un Fire TV confirme son annonce Matter. La lecture sur ces appareils dépend de l’application de contenu disponible sur l’appareil et de l’identité Matter autorisée par cette application. Le moteur de cette bêta utilise les certificats de développement du SDK. La lecture sur Echo Show et Fire TV reste à valider. [Rôles Matter Casting chez Amazon](https://developer.amazon.com/docs/fire-tv/overview-of-matter-casting), [attestation des applications](https://developer.amazon.com/docs/fire-tv/matter-casting-app-attestation).

## Installer le moteur sur le Pi

Le paquet GitHub 1.10.0 fournit un moteur ARM64. L’installation et les mises à jour l’intègrent automatiquement quand les bibliothèques du Pi sont compatibles. Le moteur démarre à la demande depuis les réglages Matter Casting.

Pour compiler votre propre moteur, utilisez Python 3.11 ou plus récent et prévoyez environ 8 Go d’espace libre. La compilation prend du temps sur un Pi 3. Vous pouvez aussi compiler sur un Linux de la même architecture. Une installation manuelle dans `/usr/local/libexec/audio-station` est prioritaire.

```sh
sudo apt install git build-essential pkg-config libssl-dev libdbus-1-dev \
  libglib2.0-dev ninja-build python3-venv python3-dev unzip
git clone --depth 1 --branch v1.5.1.0 https://github.com/project-chip/connectedhomeip.git
cd connectedhomeip
python3 scripts/checkout_submodules.py --shallow --platform linux
source scripts/activate.sh
MATTER_BUILD_JOBS=1 bash /opt/audio-station/build-matter-casting.sh "$PWD" "$PWD/matter-casting"
sudo install -D -m 0755 "$PWD/matter-casting" /usr/local/libexec/audio-station/matter-casting
sudo systemctl restart audio-station
```

Pour une installation Desktop, redémarrez avec `systemctl --user restart audio-station-desktop`. L’exemple Linux du SDK propose un récepteur de développement pour tester l’association et les commandes. [SDK Matter 1.5.1](https://github.com/project-chip/connectedhomeip/releases/tag/v1.5.1.0), [exemple de récepteur Linux](https://github.com/project-chip/connectedhomeip/blob/v1.5.1.0/examples/tv-app/linux/README.md).

## Envoyer et arrêter une radio

1. Ouvrez **Réglages → Sortie audio → Matter Casting (bêta)** et cliquez sur **Détecter les récepteurs**.
2. Choisissez un appareil et cliquez sur **Associer le récepteur**. Saisissez dans Audio Station le code affiché sur l’appareil quand il est demandé.
3. Dans **Radios**, cliquez sur l’icône de diffusion à côté de la radio. Le bouton d’écoute habituel continue de piloter Audio Station.
4. Cliquez sur **Arrêter la diffusion Matter** pour arrêter le flux sur le récepteur.

Les réglages de confiance du SDK sont conservés sur le Pi. Audio Station demande de sélectionner à nouveau la destination après un redémarrage et réutilise l’association si le récepteur l’accepte encore.
