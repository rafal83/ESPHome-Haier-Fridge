# Configuration du composant

```yaml
haier_cn3:
  id: cn3
  d_tx_pin: GPIO4
  # d_rx_pin: GPIO5
  state_channel: 0
  buffer_profile: compact
  stale_timeout: 10s
  port: 6638
```

| Option | Défaut | Rôle |
|---|---|---|
| `d_tx_pin` | obligatoire | Entrée D-TX de CN3 |
| `d_rx_pin` | absent | Seconde entrée D-RX facultative |
| `state_channel` | `0` | Voie des entités : 0 = D-TX, 1 = D-RX |
| `buffer_profile` | `compact` | Capacités mémoire : `compact` ou `standard` |
| `stale_timeout` | `10s` | Délai sans état valide avant indisponibilité |
| `port` | `6638` | Export TCP local JSONL |

Une voie absente n'est pas initialisée et n'a pas d'interruption attachée.
`state_channel: 1` nécessite `d_rx_pin`. Les entrées doivent être distinctes,
non inversées, sans sortie activée ni pull-up/pull-down interne.

## Entités facultatives

Ajouter les clés souhaitées sous `haier_cn3`, avec les options habituelles
`name`, `id`, etc. :

| Clé | Entité |
|---|---|
| `fridge_setpoint` | Consigne du réfrigérateur |
| `freezer_setpoint` | Consigne du congélateur |
| `upper_doors` | État agrégé des portes supérieures |
| `auto_set` | Sélection Auto Set |
| `receiving` | Réception récente d'un état valide |
| `last_d_tx` | Dernier bloc D-TX en HEX |
| `last_d_rx` | Dernier bloc D-RX en HEX, nécessite D-RX |

Seules les trames AA avec timings, longueur et SUM8 corrects alimentent les
entités métier. Les autres blocs restent exportés. Un code de consigne inconnu
donne une valeur indisponible. Après expiration du délai, les consignes, portes
et Auto Set deviennent indisponibles ; `receiving` passe à faux.

## Buffers

| Capacité | compact | standard |
|---|---:|---:|
| File de fronts | 256 | 1024 |
| File de trames | 16 | 64 |
| File de blocs bruts | 8 | 32 |
| Historique des trames | 64 | 512 |
| Archive initiale par voie | 8 | 32 |
| Historique brut, blocs de 32 événements | 32 | 128 |

Les allocations sont vérifiées avant d'armer les entrées. La PSRAM n'est pas
requise. Le profil compact réduit la durée d'historique disponible hors réseau.
Un réseau indisponible sans limite ne peut pas être couvert par ces buffers.

## Diagnostic et actions

Les exemples exposent les compteurs d'erreurs et la mémoire interne libre.
La méthode `stat(canal, métrique)` permet d'ajouter ses propres capteurs :

| Métrique | Valeur |
|---:|---|
| 0 / 1 / 2 | Trames valides / erreurs de structure / erreurs SUM8 |
| 3 / 4 / 5 / 6 | Fronts perdus / fragments / glitches filtrés / fronts reçus |
| 7 / 8 | Pertes de file de trames / d'historique |
| 9 / 10 / 11 | Pertes de file brute / d'historique brut / de marqueurs |
| 12 / 13 | Mémoire interne libre / minimum libre, en octets |

Les métriques 7 à 13 sont globales : utiliser le canal 0. Une voie absente renvoie
NaN. Les compteurs repartent de zéro au redémarrage.

`set_capture_edges(bool)` active les fronts bruts ; `capturing_edges()` indique
l'état appliqué. `mark(label)` ajoute un marqueur horodaté. Les contrôles HA
correspondants sont déjà dans les exemples. Voir [Capture](capture.md).
