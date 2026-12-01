# Installer Audio Station sur Proxmox VE

Audio Station s’installe dans un conteneur LXC Debian 13 **non privilégié**, en `amd64` ou `arm64`. Le modèle Debian doit cibler la même architecture que le nœud Proxmox. Sur ARM, vérifiez que votre installation de Proxmox VE sait créer des conteneurs natifs Debian 13. [Prise en charge ARM64 par Proxmox](https://proxmox.com/en/about/company-details/press-releases/proxmox-virtual-environment-launches-official-arm64-support).

## Créer un conteneur

Copiez sur le nœud Proxmox les sources de la branche `main` ou un paquet Audio Station qui contient `deployment/proxmox.sh`. En tant que root, ouvrez ce dossier et lancez la commande suivante.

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

Choisissez un mot de passe lors de la première connexion. Les nouvelles publications d’Audio Station s’installent depuis **Réglages → Mises à jour** dans le conteneur.

## Installer dans un conteneur existant

Dans la console root d’un conteneur Debian 13 non privilégié, ouvrez le dossier contenant les sources ou le paquet extrait et lancez `bash deployment/install.sh --lxc`. Conservez `--lxc` pour les installations manuelles suivantes. Les mises à jour lancées depuis l’interface réutilisent ce mode.

## Sortie AirPlay 2 et accès au NAS

- Pour un conteneur sans carte son, cherchez vos enceintes dans **Réglages → Sortie audio → Enceintes AirPlay 2**. Le moteur OwnTone est installé avec la station. La première installation compile OwnTone lorsque le paquet ne contient aucun binaire compatible, ce qui peut prendre quelques minutes. Après un redémarrage, sélectionnez à nouveau les enceintes dans les réglages.
- Pour découvrir les enceintes et les serveurs DLNA, utilisez un pont relié à un réseau qui laisse passer mDNS et SSDP. Pour un NAS monté sur l’hôte, ajoutez un point de montage du conteneur sous `/srv/audio-station/music`, accessible en lecture par le compte `audio-station`. [Points de montage LXC](https://pve.proxmox.com/pve-docs/pct.1.html#_bind_mount_points).

Les récepteurs Bluetooth et les services qui s’ouvrent sur un bureau s’utilisent sur une installation Raspberry Pi adaptée. Le moteur Matter Casting est facultatif et reste en bêta. [Guide Matter Casting](matter-casting.md).

## Carte son, DAC USB ou sortie HDMI

1. Sur le nœud Proxmox, vérifiez que le pilote ALSA expose la carte sous `/dev/snd`. La commande `aplay -l`, fournie par `alsa-utils`, indique le numéro de la carte et de chaque sortie.
2. Dans **Conteneur → Ressources → Ajouter → Device Passthrough**, ajoutez le périphérique de contrôle de la carte et celui de chaque sortie à utiliser. Pour la carte 1 et la sortie 0, ajoutez `/dev/snd/controlC1` et `/dev/snd/pcmC1D0p`. Affectez à chaque périphérique le GID du groupe `audio` dans le conteneur et le mode `0660`. La commande `pct exec 220 -- getent group audio` donne ce GID pour le conteneur 220. Redémarrez le conteneur après l’ajout. [Paramètres de passage des périphériques Proxmox](https://github.com/proxmox/pve-docs/blob/master/generated/pct.conf.5-opts.adoc).
3. Dans la console root du conteneur, depuis la racine des sources ou du paquet extrait, activez ALSA. Audio Station peut ensuite détecter la carte avec **Réglages → Sortie audio → Redétecter**.

   ```sh
   bash deployment/install.sh --lxc --alsa default
   ```

Pour vérifier les droits avec le compte du service, exécutez `pct exec 220 -- runuser -u audio-station -g audio-station -G audio -- aplay -l` sur le nœud. Remplacez `220` par l’ID de votre conteneur. La réception AirPlay est également disponible avec une sortie locale et Shairport Sync.
