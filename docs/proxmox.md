# Installer MAP Station sur Proxmox VE

MAP Station s’installe dans un conteneur LXC Debian 13 **non privilégié**, en `amd64` ou `arm64`. Le modèle Debian doit cibler la même architecture que le nœud Proxmox. Sur ARM, vérifiez que votre installation de Proxmox VE sait créer des conteneurs natifs Debian 13. [Prise en charge ARM64 par Proxmox](https://proxmox.com/en/about/company-details/press-releases/proxmox-virtual-environment-launches-official-arm64-support).

## Créer un conteneur

Copiez sur le nœud Proxmox les sources de la branche `main` ou un paquet MAP Station qui contient `deployment/proxmox.sh`. En tant que root, ouvrez ce dossier et lancez la commande suivante.

```sh
bash deployment/proxmox.sh
```

Le script choisit un ID libre, télécharge le modèle Debian 13 adapté et crée le conteneur `audio-station` avec 2 cœurs, 1 Gio de RAM et 6 Gio de disque. Le stockage du disque est `local-lvm`, le stockage des modèles est `local` et le pont réseau est `vmbr0` avec IPv4 en DHCP. Le conteneur garde l’isolation LXC et active `nesting` pour les espaces de noms utilisés par systemd.

Adaptez les paramètres aux stockages et au pont de votre nœud. Choisissez un stockage qui accepte les disques de conteneurs (`rootdir`). Vous pouvez aussi désigner un modèle Debian 13 déjà présent sous forme de volume `vztmpl`.

```sh
bash deployment/proxmox.sh --ctid 220 --storage local-lvm --bridge vmbr0 --vlan 10
bash deployment/proxmox.sh --help
```

Ouvrez l’adresse affichée par le script sur le port **8080**. Connectez-vous avec le compte **station** et le code unique du conteneur. Affichez le code dans votre terminal Proxmox en remplaçant `220` par son ID.

```sh
pct exec 220 -- cat /var/lib/audio-station/access-code
```

Choisissez un mot de passe lors de la première connexion. Les nouvelles publications de MAP Station s’installent depuis **Réglages → Mises à jour** dans le conteneur.

## Installer dans un conteneur existant

Dans la console root d’un conteneur Debian 13 non privilégié, ouvrez le dossier contenant les sources ou le paquet extrait et lancez `bash deployment/install.sh --lxc`. Conservez `--lxc` pour les installations manuelles suivantes. Les mises à jour lancées depuis l’interface réutilisent ce mode.

## Sortie AirPlay 2 et accès au NAS

- Pour un conteneur sans carte son, cherchez vos enceintes dans **Réglages → Sortie audio → Enceintes AirPlay 2**. Le moteur OwnTone est installé avec la station. La première installation compile OwnTone lorsque le paquet ne contient aucun binaire compatible, ce qui peut prendre quelques minutes. Après un redémarrage, sélectionnez à nouveau les enceintes dans les réglages.
- Pour découvrir les enceintes et les serveurs DLNA, utilisez un pont relié à un réseau qui laisse passer mDNS et SSDP. Pour un NAS monté sur l’hôte, ajoutez un point de montage du conteneur sous `/srv/audio-station/music`, accessible en lecture par le compte `audio-station`. [Points de montage LXC](https://pve.proxmox.com/pve-docs/pct.1.html#_bind_mount_points).

Les services qui s’ouvrent sur un bureau nécessitent une installation avec environnement de bureau. Le moteur Matter Casting est facultatif et reste en bêta. [Guide Matter Casting](matter-casting.md).

## Carte son, DAC USB ou sortie HDMI

1. Sur le nœud Proxmox, vérifiez que le pilote ALSA expose la carte sous `/dev/snd`. La commande `aplay -l`, fournie par `alsa-utils`, indique le numéro de la carte et de chaque sortie.
2. Dans **Conteneur → Ressources → Ajouter → Device Passthrough**, ajoutez le périphérique de contrôle de la carte et celui de chaque sortie à utiliser. Pour la carte 1 et la sortie 0, ajoutez `/dev/snd/controlC1` et `/dev/snd/pcmC1D0p`. Affectez à chaque périphérique le GID du groupe `audio` dans le conteneur et le mode `0660`. La commande `pct exec 220 -- getent group audio` donne ce GID pour le conteneur 220. Redémarrez le conteneur après l’ajout. [Paramètres de passage des périphériques Proxmox](https://github.com/proxmox/pve-docs/blob/master/generated/pct.conf.5-opts.adoc).
3. Dans la console root du conteneur, depuis la racine des sources ou du paquet extrait, activez ALSA. MAP Station peut ensuite détecter la carte avec **Réglages → Sortie audio → Redétecter**.

   ```sh
   bash deployment/install.sh --lxc --alsa default
   ```

Pour vérifier les droits avec le compte du service, exécutez `pct exec 220 -- runuser -u audio-station -g audio-station -G audio -- aplay -l` sur le nœud. Remplacez `220` par l’ID de votre conteneur. La réception AirPlay est également disponible avec une sortie locale et Shairport Sync.

Dans **Réglages → Sortie audio**, le mixeur matériel apparaît quand la sortie locale expose un volume ou un interrupteur ALSA. Le réglage est mémorisé par sortie et réappliqué au démarrage. Il agit sur la sortie physique, y compris pour AirPlay et le relais Bluetooth. **Réglages → Système → Redémarrer** redémarre le conteneur après confirmation.

## Recevoir du Bluetooth avec un adaptateur de l’hôte

Le nœud Proxmox reçoit le flux Bluetooth avec BlueZ et BlueALSA et joue l’audio sur sa carte ALSA. MAP Station ouvre le jumelage et sélectionne la sortie par une socket Unix dédiée. Le conteneur reste non privilégié et utilise la même carte son pour les autres sources.

Préparez la sortie ALSA du conteneur comme ci-dessus. Sur le nœud Proxmox, réservez un adaptateur Bluetooth au relais et relevez son adresse avec `bluetoothctl list` après installation de BlueZ. Son adresse reste valable si l’identifiant `hciX` change. Les identifiants ALSA autorisés pour le relais doivent être disponibles à la fois sur le nœud et dans le conteneur. Un passage au relais réserve la sortie locale pendant son utilisation.

Depuis la racine du paquet ou des sources, lancez ces commandes en root sur le nœud. Adaptez le numéro de conteneur, l’adaptateur et les sorties à votre installation. L’exemple utilise une sortie analogique.

```bash
apt-get install --no-install-recommends bluez bluez-alsa-utils alsa-utils python3-dbus python3-gi
systemctl disable --now bluealsa-aplay.service
bluetoothctl list

ctid=220
adapter=00:11:22:33:44:55
outputs='plughw:CARD=PCH,DEV=0'
guest_uid=$(pct exec "$ctid" -- id -u audio-station)
guest_pid=$(lxc-info -n "$ctid" -pH)
host_uid=$(awk -v uid="$guest_uid" '$1 <= uid && uid < $1 + $3 {print $2 + uid - $1}' "/proc/$guest_pid/uid_map")
test "$host_uid" -gt 0

install -d -m 0755 /var/lib/map-station-bluetooth /opt/map-station-bluetooth/audio_station
install -m 0644 audio_station/{__init__,bluetooth,bluetooth_relay}.py /opt/map-station-bluetooth/audio_station/
install -m 0644 deployment/map-station-bluetooth.service /etc/systemd/system/
install -D -m 0644 deployment/bluealsa-proxmox.conf /etc/systemd/system/bluealsa.service.d/90-map-station.conf
printf 'MAP_BLUETOOTH_UID=%s\nMAP_BLUETOOTH_ADAPTER=%s\nMAP_BLUETOOTH_OUTPUTS="%s"\n' \
  "$host_uid" "$adapter" "$outputs" > /etc/map-station-bluetooth.env
systemctl daemon-reload
systemctl enable --now bluetooth.service
systemctl enable bluealsa.service
systemctl restart bluealsa.service
systemctl enable --now map-station-bluetooth.service
```

Le relais vérifie l’UID hôte du compte `audio-station` au moment de la connexion. Montez son dossier en lecture seule dans ce conteneur. Choisissez un emplacement `mpN` libre. Dans cet exemple, `mp0` est disponible.

```bash
pct set "$ctid" --mp0 /var/lib/map-station-bluetooth,mp=/var/lib/map-station-bluetooth,ro=1
pct exec "$ctid" -- sed -i '/^AUDIO_STATION_BLUETOOTH_RELAY=/d' /etc/audio-station.env
pct exec "$ctid" -- sh -c 'echo AUDIO_STATION_BLUETOOTH_RELAY=/var/lib/map-station-bluetooth/relay.sock >> /etc/audio-station.env'
pct reboot "$ctid"
```

Choisissez une sortie autorisée dans les réglages, puis cliquez sur **Jumeler un appareil** dans la carte **Bluetooth**. Sur le téléphone, sélectionnez le nom Bluetooth configuré dans MAP Station. La fenêtre **Bluetooth** permet aussi de vérifier les connexions et d’oublier un appareil jumelé.

La mise à jour de MAP Station dans le conteneur conserve la configuration du relais. Pour appliquer une mise à jour du relais sur l’hôte, recopiez les trois modules Python et les unités depuis le nouveau paquet, rechargez systemd et redémarrez `map-station-bluetooth.service`. La liste et la suppression des appareils jumelés nécessitent un relais qui prend en charge ces commandes.
