# Installer depuis ESPHome Device Builder

Cette installation se fait dans votre instance ESPHome, par exemple l'app
ESPHome Device Builder de Home Assistant. Il n'est pas nécessaire de cloner le
dépôt, de copier le composant à la main ni d'installer les outils Python d'analyse.

Utiliser ESPHome 2026.11 ou ultérieur et le framework **ESP-IDF**.

## 1. Créer le périphérique

Ouvrir ESPHome Device Builder, créer un nouveau périphérique et choisir sa carte
ESP32. Ouvrir ensuite **Edit / Modifier** pour éditer son YAML.

Conserver les blocs `esphome`, `wifi`, `api` et `ota` générés par l'assistant,
ainsi que ses clés et mots de passe. Ne pas dupliquer ces blocs dans le même
fichier. Vérifier la cible et le framework ; exemple pour un C3 :

```yaml
esp32:
  board: esp32-c3-devkitm-1
  variant: esp32c3
  flash_size: 4MB
  framework:
    type: esp-idf
```

Pour un autre ESP32, adapter carte, variante, flash et GPIO selon
[les exemples](installation.md). Une variante sans Wi-Fi intégré nécessite
aussi une interface réseau adaptée.

## 2. Ajouter le composant

Ajouter ces blocs à la configuration existante :

```yaml
external_components:
  - source: github://rafal83/ESPHome-Haier-Fridge@main
    components: [haier_cn3]
    refresh: 1d

haier_cn3:
  id: cn3
  d_tx_pin: GPIO4
  # d_rx_pin: GPIO5
  buffer_profile: compact
  fridge_setpoint:
    name: "Consigne refrigerateur"
  freezer_setpoint:
    name: "Consigne congelateur"
  upper_doors:
    name: "Portes superieures"
  auto_set:
    name: "Auto Set"
  receiving:
    name: "Reception CN3"
  last_d_tx:
    name: "D-TX derniere trame HEX"
```

GPIO4 est l'exemple C3. D-TX seul suffit ; laisser `d_rx_pin` absent si ce fil
n'est pas raccordé. Les broches sont celles de l'ESP, après adaptation électrique
non inverseuse vers 3,3 V. L'afficheur du réfrigérateur reste connecté.

Une [configuration complète](../examples/esphome-instance.yaml) est également
disponible avec les contrôles de capture et les compteurs. Elle utilise les
secrets `wifi_ssid`, `wifi_password`, `api_encryption_key` et `ota_password` :
les créer dans le `secrets.yaml` de l'instance avec vos propres valeurs. La clé
API est la clé base64 de 32 octets générée par l'assistant ESPHome ; conserver
la clé existante d'un périphérique déjà associé à Home Assistant.

## 3. Valider et installer

Dans le menu du périphérique, lancer **Validate / Valider**, puis **Install /
Installer**. Pour le premier flash, utiliser l'option USB correspondant à votre
installation ; les mises à jour suivantes peuvent passer par le réseau.

Ouvrir les logs pour vérifier Wi-Fi et API. Dans Home Assistant, accepter la
découverte ESPHome ou ajouter l'intégration ESPHome avec l'adresse du périphérique
et sa clé API. La réception CN3 ne sera active que lorsque le signal est raccordé
et qu'une trame AA valide a été reçue. Les champs encore inconnus ne deviennent
pas des capteurs supposés.

## Mises à jour

Le téléchargement GitHub intervient à la compilation, pas pendant l'utilisation
du réfrigérateur. Après une évolution du composant, recompiler et réinstaller
le firmware. `refresh: 1d` limite les vérifications du dépôt ; pour forcer une
actualisation immédiate, utiliser temporairement `refresh: 0s`.
Pour figer une version, remplacer `@main` par un tag ou un SHA existant.

Pour les données brutes et les événements : [Capture et analyse](capture.md).

Documentation officielle : [composants externes](https://esphome.io/components/external_components/)
et [démarrage avec ESPHome](https://esphome.io/install/getting-started/).
