> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Composant CN3 sur les familles ESP32

`haier_cn3` n'impose plus une famille S3 ni sa liste de GPIO. Il utilise les
GPIO internes, les interruptions et FreeRTOS d'ESP-IDF, sans UART, RMT ni tâche
attachée à un cœur particulier. Il accepte les variantes prises en charge par
la version ESPHome/ESP-IDF choisie. ESPHome vérifie les capacités d'entrée et
les broches réservées de chaque SoC ; choisir aussi des GPIO réellement libres
sur le module et la carte, sans conflit avec USB, flash, PSRAM ou démarrage.

Le support concerne le composant CN3 par impulsions. Le composant distinct
`haier_diag` de diagnostic UART garde ses contraintes de nombre d'UART et ses
profils existants.

## Profils fournis

| Exemple | Cible / flash | D-TX | D-RX | Buffers |
|---|---|---|---|---|
| `haier-cn3-esp32.yaml` | ESP32 DevKit / 4 Mo | GPIO32 | désactivé | compact |
| `haier-cn3-c3.yaml` | ESP32-C3 DevKitM / 4 Mo | GPIO4 | désactivé | compact |
| `haier-cn3-c6.yaml` | ESP32-C6 DevKitC / 4 Mo | GPIO6 | désactivé | compact |
| `haier-cn3-s2.yaml` | ESP32-S2 Saola / 4 Mo | GPIO4 | désactivé | compact |
| `haier-cn3-s3-n16r8.yaml` | unité S3 identifiée / 16 Mo | GPIO4 | GPIO5 | standard |

Les quatre premiers profils illustrent une connexion D-TX seule. Adapter
`board`, `variant`, `flash_size` et `cn3_d_tx_pin` à la carte réellement utilisée.
Le S3 garde le nom `haier-cn9-s3`, ses deux voies, ses entités et ses capacités
de buffers antérieures. Les autres profils ont des noms de nœud distincts.
Les fonctionnalités communes sont dans `haier-cn3-base.yaml`, à inclure dans un
profil matériel plutôt qu'à compiler seul.

Exemple pour le C3 :

```yaml
packages:
  base: !include haier-cn3-base.yaml
substitutions:
  name: haier-cn3-c3
  friendly_name: "Haier Fridge C3"
  cn3_d_tx_pin: GPIO4
esp32:
  board: esp32-c3-devkitm-1
  variant: esp32c3
  flash_size: 4MB
haier_cn3:
  buffer_profile: compact
```

Le framework ESP-IDF, les secrets Wi-Fi/API, les entités, l'export TCP et les
contrôles de capture sont hérités de la base. Arduino et ESP8266 ne sont pas
des cibles de ce composant.

Certaines variantes ESP32 n'ont pas de Wi-Fi intégré, notamment H2 et P4 : elles
nécessitent un réseau externe compatible avec ESPHome pour HA et TCP. Le composant
ne leur ajoute pas de radio. Voir [l'explication d'Espressif](https://developer.espressif.com/blog/2025/09/esp-wifi-remote/).
Le package d'exemple utilise le Wi-Fi ; pour une telle carte, adapter aussi la
configuration réseau plutôt que reprendre ce package sans modification.

## Une ou deux voies

Avec seulement `d_tx_pin`, GPIO D-RX n'est ni initialisé ni attaché à une IRQ,
et ne figure pas dans les voies du flux TCP. Aucune entrée flottante supplémentaire
n'est créée. Les entités HA continuent d'utiliser D-TX (`state_channel: 0`).

Pour ajouter l'écoute du retour, choisir un second GPIO libre :

```yaml
haier_cn3:
  d_rx_pin: GPIO5
  last_d_rx:
    name: "D-RX derniere trame HEX"
```

`state_channel: 1` sélectionne D-RX pour les entités ; ce réglage et `last_d_rx`
sont refusés si `d_rx_pin` est absent. Les deux broches doivent être distinctes.
Les entrées sont sans pull-up/pull-down ni inversion, et aucune sortie ne peut
être activée par la configuration du composant. L'adaptation non inverseuse vers
3,3 V et les règles de masse/isolation restent nécessaires, quelle que soit la cible.

## Profils mémoire

| Buffer | compact (défaut) | standard |
|---|---:|---:|
| File de fronts partagée | 256 | 1024 |
| File de trames | 16 | 64 |
| File de blocs bruts | 8 | 32 |
| Historique des trames | 64 | 512 |
| Archive initiale par voie | 8 | 32 |
| Historique des blocs bruts de 32 événements | 32 | 128 |

Les historiques sont alloués pendant le setup avec contrôle d'échec. Si la mémoire
manque, le composant échoue explicitement avant d'armer les interruptions, au lieu
de démarrer une acquisition partielle. Aucune PSRAM n'est requise. Le profil
compact réduit le temps d'historique conservable hors réseau, pas le contenu des
trames ni les règles de décodage. Les pertes restent comptées dans les deux profils.

L'entité **CN3 memoire interne libre** et les champs TCP `internal_heap_free` et
`internal_heap_minimum` permettent de mesurer la marge réelle après le démarrage
du réseau. `stat(0, 12)` et `stat(0, 13)` exposent ces valeurs en octets.
La compilation ne remplace pas un essai prolongé avec Wi-Fi et Home Assistant.

```powershell
.\.venv\Scripts\python.exe -m esphome compile examples\haier-cn3-c3.yaml
```

Les mappings métier et la méthode d'[analyse des trames inconnues](cn3-unknown-frames.md)
restent les mêmes. Les timestamps sont ceux de l'ISR, pas une mesure RMT matérielle.
