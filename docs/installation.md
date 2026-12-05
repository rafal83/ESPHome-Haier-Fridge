# Installation

Pour installer directement depuis une instance ESPHome sans copie locale,
suivre [le guide ESPHome Device Builder](esphome.md).

## Choisir un exemple

| Fichier | Cible proposée | D-TX | D-RX |
|---|---|---|---|
| [esp32.yaml](../examples/esp32.yaml) | ESP32 DevKit, 4 Mo | GPIO32 | absent |
| [esp32-c3.yaml](../examples/esp32-c3.yaml) | ESP32-C3 DevKitM, 4 Mo | GPIO4 | absent |
| [esp32-c6.yaml](../examples/esp32-c6.yaml) | ESP32-C6 DevKitC, 4 Mo | GPIO6 | absent |
| [esp32-s2.yaml](../examples/esp32-s2.yaml) | ESP32-S2 Saola, 4 Mo | GPIO4 | absent |
| [esp32-s3.yaml](../examples/esp32-s3.yaml) | ESP32-S3 DevKitC, 4 Mo | GPIO4 | absent |

Ces valeurs sont des exemples : vérifier le module réel, sa flash et les GPIO
disponibles. USB, flash, PSRAM et broches de démarrage peuvent occuper certaines
broches. ESPHome assure les validations propres au SoC ; le composant n'impose
pas une liste de GPIO S3 aux autres familles.

Le code utilise des interruptions GPIO et une tâche FreeRTOS sans affinité de
cœur. Il ne dépend ni d'un nombre particulier d'UART ni de RMT. **ESP-IDF est
obligatoire** ; ESP8266 et le framework Arduino ne sont pas des cibles.

Les builds ESP32 classique et C3 en D-TX seul, ainsi que S3 en double entrée,
ont réussi. S2 et C6 ont passé la validation et la génération C++ ; leurs builds
complets sont dans la CI. Aucun de ces résultats ne remplace la qualification
physique de la réception sur une carte donnée.

Certaines variantes, notamment H2 et P4, nécessitent une interface réseau externe.
Le composant ne leur ajoute pas de Wi-Fi ; adapter aussi le réseau du package.
[Explication d'Espressif](https://developer.espressif.com/blog/2025/09/esp-wifi-remote/).

## Préparer et compiler

```sh
python -m pip install esphome==2026.11.2
python scripts/prepare_example.py
esphome compile examples/esp32-c3.yaml
esphome upload examples/esp32-c3.yaml --device COM4
```

Adapter `COM4` au port réellement détecté. Le script crée `examples/secrets.yaml`
avec des clés API et OTA aléatoires et ne remplace jamais un fichier existant.
Renseigner `wifi_ssid` et `wifi_password` avant la compilation destinée au flash.

Les exemples partagent [common.yaml](../examples/common.yaml). Leurs paramètres
matériels sont regroupés dans quelques lignes :

```yaml
substitutions:
  name: haier-cn3-c3
  cn3_d_tx_pin: GPIO4
esp32:
  board: esp32-c3-devkitm-1
  variant: esp32c3
  flash_size: 4MB
```

## Raccorder CN3

D-TX rejoint le GPIO choisi via une adaptation **non inverseuse vers 3,3 V**.
L'afficheur d'origine reste connecté. Aucun TX ESP32 ne rejoint le réfrigérateur.
Le GND doit être traité comme une masse d'électronique secteur jusqu'à
qualification de l'isolation ; l'absence de continuité avec la terre ne la prouve
pas. L'USB du PC n'apporte pas d'isolation galvanique.

Les niveaux moyens lus au multimètre ne donnent pas les tensions de crête.
Choisir l'interface d'entrée d'après des mesures réelles. Le firmware ne peut
ni adapter les niveaux ni sécuriser un raccordement électrique incorrect.

## Utiliser le composant dans son propre YAML

Avec une copie du dossier `components/` à côté du YAML :

```yaml
external_components:
  - source:
      type: local
      path: components
    components: [haier_cn3]

haier_cn3:
  d_tx_pin: GPIO4
  fridge_setpoint:
    name: "Consigne refrigerateur"
  freezer_setpoint:
    name: "Consigne congelateur"
```

Ajouter la configuration ESP32/ESP-IDF, le réseau et l'API native habituels.
La source Git distante correspondante est
`github://rafal83/ESPHome-Haier-Fridge@main` ; voir le guide ci-dessus.
