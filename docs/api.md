# API HTTP de lecture d’Audio Station

L’API v1 est disponible à partir d’Audio Station **1.6.0**. Elle permet de consulter le morceau sélectionné, la source et la file d’attente, puis de commander le lecteur du Raspberry Pi.

## Connecter un appareil

1. Ouvrez **Réglages → API de lecture** sur la station de la pièce voulue.
2. Donnez un nom au périphérique, par exemple `Home Assistant`, puis cliquez sur **Créer un jeton d’API**.
3. Copiez l’adresse de l’API et le jeton vers votre logiciel. Envoyez le jeton dans l’en-tête HTTP `Authorization: Bearer VOTRE_JETON` pour chaque requête.

Le jeton s’affiche à sa création. Pour en remplacer un, créez son remplaçant puis révoquez l’ancien. Chaque jeton donne accès au lecteur de sa station avec les mêmes droits de lecture et de commande. Les requêtes utilisent le réseau privé et le jeton. Sur une connexion HTTP, celui-ci circule en clair. Pour un accès à distance, utilisez un tunnel privé ou un accès HTTPS sur un réseau privé. Le serveur accepte le trafic provenant d’adresses IP privées et locales.

## Adresses

L’adresse affichée dans les réglages inclut `/api/v1/player`. Ajoutez `/queue` ou `/commands` à cette adresse selon la requête.

| Méthode | Chemin | Réponse |
| --- | --- | --- |
| `GET` | `/api/v1/player` | État de lecture, morceau, volume, source et taille de la file. |
| `GET` | `/api/v1/player/queue` | Titres de la file dans l’ordre. |
| `POST` | `/api/v1/player/commands` | Nouvel état du lecteur après la commande. Envoyez du JSON avec `Content-Type: application/json`. |

### État du lecteur

```json
{
  "version": "1.6.0",
  "name": "Salle de bain",
  "playback": "playing",
  "source": "dlna",
  "current": {
    "id": 42,
    "title": "Dancing Queen",
    "artist": "ABBA",
    "album": "Gold - Greatest Hits",
    "duration": 231,
    "source": "dlna"
  },
  "elapsed": 38.4,
  "volume": 35,
  "repeat": false,
  "shuffle": false,
  "queueLength": 19,
  "queueVersion": "1272:8",
  "controllable": true,
  "canSeek": true
}
```

- `playback` vaut `playing`, `paused`, `idle` ou `external`. `current` contient le titre sélectionné, y compris en pause, ou `null` s’il est indisponible.
- `source` vaut `local`, `nas`, `dlna`, `radio`, `podcast`, `airplay`, `bluetooth`, `web`, `ytcast` ou `null`.
- Pour la radio en cours, `current.title` désigne la station et `current.liveTitle` fournit le titre en direct lorsque celui-ci est disponible.
- `elapsed` et `duration` sont en secondes. Une durée de `0` peut indiquer un direct ou une durée inconnue. `volume` est compris entre 0 et 100, ou vaut `null` si le niveau est indisponible.
- `controllable` indique que le lecteur intégré accepte les commandes. Pour les sources AirPlay, Bluetooth, YouTube Cast et les services web, la lecture reste pilotée par l’appareil ou le service qui la diffuse. L’API indique la source active et `current` vaut `null` pour ces sources.
- `canSeek` indique qu’une position de lecture peut être demandée pour ce titre.

Pour un affichage, interrogez l’état toutes les quelques secondes. Après une commande, utilisez directement l’état renvoyé par le `POST`.

### File d’attente

`GET /api/v1/player/queue?offset=0&count=50` renvoie `offset`, `queueVersion` et `queue`. Chaque élément de `queue` a les mêmes champs que `current`. `offset` est un index à partir de zéro, avec un maximum de 16 384. `count` est compris entre 1 et 200. Les valeurs par défaut sont `0` et `50`.

Pour lire la suite, avancez `offset` du nombre d’éléments reçus. Une page plus courte que `count` indique la fin de la file. `queueVersion` est une chaîne opaque. Si elle change entre deux pages, reprenez à `offset=0` pour récupérer la file à jour. Utilisez l’`id` d’un élément et la `queueVersion` de sa page pour la commande `play-id`.

### Commandes

| `command` | Paramètres | Effet |
| --- | --- | --- |
| `play` ou `resume` | | Démarre la lecture ou reprend le titre en pause. |
| `pause` | | Met le lecteur en pause. |
| `toggle` | | Bascule entre lecture et pause. |
| `stop` | | Arrête la lecture. |
| `next` ou `previous` | | Passe au titre suivant ou précédent. |
| `volume` | `value` entier de 0 à 100 | Règle le volume du lecteur. |
| `seek` | `value` en secondes, de 0 à moins de 10 000 000 | Place la lecture à la position demandée. Consultez `canSeek` avant de proposer ce contrôle. |
| `repeat` ou `shuffle` | `value` booléen | Active ou désactive la répétition ou la lecture aléatoire. |
| `play-id` | `value` égal à l’`id` du titre et `queueVersion` | Lit le titre sélectionné dans la file. |

Exemples de corps de commande.

```json
{"command":"pause"}
```

```json
{"command":"volume","value":40}
```

```json
{"command":"play-id","value":42,"queueVersion":"1272:8"}
```

## Exemples depuis un autre logiciel

### Terminal avec curl

Remplacez `adresse-du-pi` par l’adresse ou le nom réseau de votre station. Saisissez le jeton lorsque le terminal l’attend.

```sh
export AUDIO_STATION_API='http://adresse-du-pi:8080/api/v1/player'
read -rs AUDIO_STATION_TOKEN
export AUDIO_STATION_TOKEN

curl --fail-with-body -sS -H "Authorization: Bearer $AUDIO_STATION_TOKEN" \
  "$AUDIO_STATION_API"

curl --fail-with-body -sS -H "Authorization: Bearer $AUDIO_STATION_TOKEN" \
  -H 'Content-Type: application/json' -d '{"command":"next"}' \
  "$AUDIO_STATION_API/commands"
```

### Python

Utilisez les mêmes variables d’environnement pour afficher le titre et reprendre la lecture.

```python
import json
import os
from urllib.request import Request, urlopen

base = os.environ["AUDIO_STATION_API"].rstrip("/")
authorization = f"Bearer {os.environ['AUDIO_STATION_TOKEN']}"

request = Request(base, headers={"Authorization": authorization})
with urlopen(request, timeout=5) as response:
    state = json.load(response)

if current := state["current"]:
    print(f"{current['artist']} — {current['title']}")

if state["controllable"] and state["playback"] == "paused":
    request = Request(base + "/commands", data=b'{"command":"play"}',
                      headers={"Authorization": authorization, "Content-Type": "application/json"})
    with urlopen(request, timeout=5) as response:
        print(json.load(response)["playback"])
```

## Réponses d’erreur

Une erreur renvoie un objet JSON avec un champ `error`.

| Code HTTP | Interprétation |
| --- | --- |
| `400` | JSON, pagination ou paramètres de commande invalides. |
| `401` | Jeton manquant, invalide ou révoqué. |
| `403` | Client hors du réseau privé. |
| `404` | Adresse inconnue. |
| `405` | Méthode HTTP incorrecte pour cette adresse. |
| `413` | Commande vide ou corps de plus de 4 096 octets. |
| `415` | Type de contenu différent de `application/json` pour une commande. |
| `409` | Lecteur occupé par une source externe, commande refusée ou file modifiée. |
| `503` | Lecteur indisponible. |

Après une réponse `409` pour `play-id`, relisez la file avant de réessayer. Si une requête `next`, `previous` ou `toggle` expire, lisez d’abord l’état pour savoir si la commande a été exécutée.
