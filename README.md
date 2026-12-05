# ESPHome Haier Fridge

Composant ESPHome local pour observer un réfrigérateur **Haier HCR3818ENPT**,
carte **Hodgen 0061800967**, depuis Home Assistant.

Il écoute le connecteur **CN3**, sans envoyer de commande au réfrigérateur.
Le protocole observé utilise des impulsions : ce n'est pas un UART classique.
La communication avec Home Assistant passe par l'API native ESPHome, sans MQTT
ni cloud.

## Ce qui est disponible

| Entité | Portée validée |
|---|---|
| Consigne réfrigérateur | +1, +3, +5, +7 et +9 °C |
| Consigne congélateur | −14, −16, −18, −20 et −22 °C |
| Portes supérieures | État agrégé, sans distinguer gauche et droite |
| Auto Set | Mode sélectionné |
| Diagnostic | Réception, trames HEX, erreurs et mémoire disponible |

Les **températures intérieures mesurées ne sont pas identifiées**. Les consignes
ne doivent pas être utilisées à leur place. Les champs non validés ne créent
aucune entité. Le mapping n'est pas automatiquement valable pour d'autres modèles.

## Démarrer

**Depuis ESPHome Device Builder dans Home Assistant :** suivre le
[guide d'installation depuis une instance ESPHome](docs/esphome.md).
Le composant se télécharge directement depuis ce dépôt :

```yaml
external_components:
  - source: github://rafal83/ESPHome-Haier-Fridge@main
    components: [haier_cn3]
```

Pour travailler depuis une copie locale du projet :

1. Choisir un exemple dans [`examples/`](examples/).
2. Adapter la carte, la taille de flash et le GPIO à son ESP32.
3. Créer les secrets et renseigner le Wi-Fi 2,4 GHz :

   ```sh
   python -m pip install esphome==2026.11.2
   python scripts/prepare_example.py
   esphome compile examples/esp32-c3.yaml
   ```

4. Flasher son ESP32, puis l'ajouter à Home Assistant avec l'intégration ESPHome.

**ESP-IDF est requis.** Le composant ne bloque plus les variantes ESP32 :
ESPHome contrôle les GPIO de la cible. Les familles et les limites de validation
sont précisées dans le [guide d'installation](docs/installation.md).

### Connexion minimale

```text
CN3 D-TX ── interface non inverseuse vers 3,3 V ── GPIO choisi
```

D-TX seul suffit. D-RX est une seconde entrée facultative. L'afficheur d'origine
reste connecté. Ne pas relier directement un signal 5 V à l'ESP32 ; qualifier les
niveaux, la masse de référence et l'isolation avant raccordement.

## Documentation

- [Installer depuis ESPHome Device Builder](docs/esphome.md)

- [Installation et exemples par ESP32](docs/installation.md)
- [Options du composant](docs/configuration.md)
- [Capture et analyse des trames inconnues](docs/capture.md)
- [Développement et tests](docs/development.md)
- [Résultats du reverse engineering](analysis/README.md)

## Organisation

```text
components/haier_cn3/   Composant principal CN3
components/haier_diag/  Diagnostic UART expérimental, séparé du CN3
examples/              Configurations ESPHome prêtes à adapter
docs/                  Guides d'utilisation
analysis/              Synthèse, notes historiques et outils avancés
tools/haier_capture/   Collecteur et analyseur Python facultatifs
tests/                 Tests du protocole et des outils
```

Les essais privés, captures brutes et binaires locaux sont rangés dans `.local/`,
exclu de Git. Les fichiers `secrets.yaml` sont également exclus.

Licence [MIT](LICENSE). Les sources de référence et leurs licences sont conservées
dans [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
