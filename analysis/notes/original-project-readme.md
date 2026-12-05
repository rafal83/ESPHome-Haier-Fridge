> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# ESPHome-Haier-Fridge

Outil open source d'écoute passive UART et par impulsions pour identifier le protocole
d'un réfrigérateur Haier, en particulier le **HCR3818ENPT / Hodgen 0061800967**.
Familles ESP32 prises en charge par ESPHome, ESP-IDF, API native pour Home Assistant,
export TCP local vers Python. Les profils fournis n'envoient aucune commande au réfrigérateur.

Le composant UART générique conserve son rôle de diagnostic. Un composant
spécifique CN3 expose désormais les consignes, Auto Set et l'état agrégé des
portes supérieures, vérifiés sur les captures de ce modèle. Les températures
mesurées restent inconnues. Le profil Fisher & Paykel est une comparaison facultative.

**Découverte sur le matériel :** les captures CN3 du HCR3818ENPT révèlent un
codage par impulsions 1/3/5 ms, avec blocs de 20 octets et SUM8. Ce lien ne se
décode pas directement avec le logger UART initial. L'outil PC sait désormais
l'analyser depuis les CSV Logic ; le composant `haier_cn3` reçoit maintenant les
deux lignes sur le S3. Voir le [firmware CN3](cn3-firmware.md) et le
[rapport CN3](cn3-pulse-protocol.md). Aucun mapping
métier du projet Fisher & Paykel n'est importé comme fait établi.

## État et fonctionnalités

Le profil CN3 propose aussi un interrupteur HA de capture brute, des marqueurs
et un export des fronts pour [analyser ultérieurement les trames inconnues](cn3-unknown-frames.md),
y compris les fragments et les messages d'une autre longueur.

- Deux UART matériels par défaut (UART1/2), troisième voie optionnelle sur UART0,
  RX seuls dans les profils fournis, tâches FreeRTOS dédiées.
- Diagnostic CN9, archive des premiers échanges par voie avant le Wi-Fi,
  comparaison passive SmartAir2/hOn et hypothèses de handshake (sans mapping AC).
- Réglage depuis HA, sans recompilation : débit, 7/8 bits, parité, stop, inversion.
- Scan passif : 9600 8N1 normal, puis inversé, puis 190 autres combinaisons.
- Capture brute datée en microsecondes monotoniques, segmentation par silence,
  hypothèse A5/longueur/5A resynchronisable, HEX/DEC/ASCII.
- Répétitions, masques des octets variables, hypothèses de checksums sur l'ESP ;
  recherche plus large et effectifs détaillés sur le PC.
- Marqueurs depuis HA (boutons, texte libre, action API), statistiques et pertes.
- Collecte JSONL avec reconnexion, rapports Markdown/JSON, rejeu TCP sans appareil.
- Tests Python et C++ indépendants du réfrigérateur, compilation ESP-IDF en CI.

La capture est séparée des logs, de l'API HA et du TCP. Les buffers sont bornés
et les débordements sont comptés. **Zéro perte pendant une indisponibilité réseau
illimitée n'est pas garanti**. Les horodatages mesurent la réception des blocs
UART, pas les fronts de chaque bit. Voir [architecture](architecture.md)
et [format des captures](capture-format.md) pour les limites exactes.

## Étude et raccordement

Le [guide CN9 WIFI](cn9-wifi.md) contient l'étude des générations de modules
Haier, les limites des trois UART, la capture au démarrage et le mécanisme
d'émulation expérimentale. **Le silence n'est jamais interprété comme une
interface désactivée.** L'émulation est exclue des binaires passifs fournis,
désactivée par défaut, sans aucune trame autorisée préinstallée.

Les profils [CN9/CN3/CN4](../examples/diagnostic-cn9.yaml) et
[CN9 duplex + témoin](../examples/diagnostic-cn9-duplex.yaml) complètent l'exemple
à deux voies. Trois UART écoutent trois fils, pas cinq fils simultanément.

Lire l'[analyse détaillée du projet de référence](reference-analysis.md)
et la [procédure matérielle](hardware.md) avant tout raccordement. Les
photos montrent CN4 avec cinq positions **NC/GND/BUS/5V/12V**, CN9 WIFI avec
5V/GND/W-TX/W-RX, et CN3 avec D-TX/D-RX. Ces inscriptions ne prouvent ni
l'isolation, ni les niveaux réels, ni la présence de trafic.

Ne relier aucun signal directement à un GPIO avant qualification électrique et
adaptation. **La campagne prioritaire porte sur CN9**, en écoutant W-TX et W-RX
avec deux entrées adaptées. La troisième voie peut servir de témoin sur CN3.
Aucun fil TX ESP32 ne doit être raccordé. Voir le
[plan d'investigation CN9](cn9-investigation.md) pour les observations,
les essais et leurs critères de décision.

## Installation locale

**CN3 sur les autres ESP32 :** le composant n'est plus limité au S3. Utiliser les
profils [ESP32 classique](../../examples/esp32.yaml),
[C3](../../examples/esp32-c3.yaml), [C6](../../examples/esp32-c6.yaml) ou
[S2](../../examples/esp32-s2.yaml), puis adapter carte, flash et GPIO dans le YAML.
D-TX seul suffit ; D-RX est facultatif. Le
[guide des variantes](cn3-esp32-variants.md) précise les buffers, les limites
de validation et les besoins réseau. Les restrictions du logger UART distinct
`haier_diag` ne sont pas celles du récepteur par impulsions `haier_cn3`.

**Campagne CN3 actuelle :** utiliser
examples/haier-cn3-s3-n16r8.yaml (fichier local conserve), GPIO4 = D-TX
et GPIO5 = D-RX après adaptation électrique. Ce profil écoute les impulsions,
publie les champs validés via l'API native et exporte les trames sur TCP 6638.
Les profils UART CN9 ci-dessous restent disponibles pour poursuivre l'étude WIFI.

**ESP32-S3 :** utiliser les [profils S3](esp32-s3.md), avec GPIO4/5/6 pour
les entrées. Le profil principal de l'unité COM4 identifiée, flash 16 Mo, est
[examples/diagnostic-cn9-s3-n16r8.yaml](../examples/diagnostic-cn9-s3-n16r8.yaml) :
GPIO4 = CN9 W-TX, GPIO5 = CN9 W-RX, GPIO6 = témoin CN3 D-TX facultatif.
Le [profil CN9/CN3/CN4](../examples/diagnostic-cn9-s3-n16r8-witnesses.yaml)
reste disponible pour une autre campagne. Les exemples
WROOM-32 ci-dessous restent disponibles ; leurs GPIO32/33/34 ne sont pas ceux à
utiliser sur S3.

Python >=3.10 pour l'outil PC, sans dépendance d'exécution. Pour construire le
firmware, version vérifiée : **ESPHome 2026.11.2 / ESP-IDF 5.5.6**. Un Python
compatible avec cette version ESPHome est nécessaire (3.13 utilisé localement).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install . pytest esphome==2026.11.2
python scripts/prepare_example.py
```

Sur Linux/macOS, activer avec `source .venv/bin/activate`. Le script de préparation
crée `examples/secrets.yaml` avec une clé API aléatoire et un mot de passe OTA,
sans écraser un fichier existant. Renseigner le Wi-Fi avant flash. Le fichier
est ignoré par Git. Ne pas utiliser la clé nulle du fichier d'exemple telle quelle.

## Firmware et Home Assistant

L'exemple complet est [examples/diagnostic.yaml](../examples/diagnostic.yaml).
Le chemin local `../components` est relatif à ce fichier. Si le YAML est déplacé,
adapter ce chemin. Aucun composant `uart:` ESPHome ne doit occuper UART1/2 ;
UART0 reste pour flash/console dans ce profil à deux voies. Le profil à trois
voies libère UART0 avec console désactivée et logger série à 0, et utilise
GPIO34 pour RX C. Les pins RX A/B par défaut sont GPIO32/33.

```powershell
esphome config examples/diagnostic.yaml
esphome compile examples/diagnostic.yaml
# Premier flash sur banc, déconnecté du réfrigérateur, en choisissant le port USB :
esphome run examples/diagnostic.yaml
```

Les mises à jour ultérieures passent par OTA. Le firmware n'a ni MQTT ni cloud.
Le redémarrage automatique pour absence de Wi-Fi/API est désactivé afin de ne
couper la capture à chaque interruption réseau. La mémoire reste finie.

Après découverte dans HA et saisie de la clé API, les sélecteurs `UART A/B`
permettent de changer chaque paramètre à chaud. Ils représentent le réglage
manuel demandé ; `UART A/B Status` montre le réglage effectivement appliqué.
Un changement est traité par la tâche RX et crée une génération de capture.
Les octets en transition sont invalidés/comptés, l'autre voie reste indépendante.
Au redémarrage : **9600, 8N1, normal** sur les voies actives (pas de restauration
silencieuse d'un mauvais réglage).

`Start scan` observe chaque combinaison pendant `scan_dwell_ms` (10 s par défaut).
Les deux premiers essais sont 9600 8N1 normal/inversé. Ensuite : 9600, 4800,
19200, 38400, 57600, 115200, 2400, 1200, avec 7/8 bits, None/Even/Odd, 1/2 stops,
deux polarités, sans doublons. Total : **192 fenêtres / 32 min par voie** à 10 s.
Une voie silencieuse ne peut pas révéler son format. `Stop scan` ou la fin du
scan restaure le réglage initial ; le meilleur candidat est présenté dans le
rapport PC, **pas appliqué automatiquement**. Sélectionner manuellement après
corroboration. Un changement manuel annule le scan de cette voie.

Pour une campagne événementielle, arrêter le scan et garder un réglage fixe.
Les boutons `Marker …`, le champ `Capture Marker` et l'action API
`capture_marker(label)` créent des marqueurs locaux. Par exemple dans HA
(adapter le nom de service à votre découverte) :

```yaml
action: esphome.haier_fridge_diag_capture_marker
data:
  label: "porte_frigo_ouverte_essai_1"
```

Le marqueur est daté à son arrivée sur l'ESP, après la latence HA/Wi-Fi. Les
textes HEX/DEC/ASCII HA sont tronqués à 250 caractères ; l'export PC conserve
tous les octets. Les compteurs de pertes et d'erreurs doivent accompagner toute
conclusion de mapping.

## Capturer et analyser sur PC

Pour les captures de l'analyseur logique sur CN3 :

```powershell
haier-capture analyze-pulses raw/digital.csv --output captures/cn3-pulse-report.md
# Comparaison sans correction des impulsions parasites :
haier-capture analyze-pulses raw/digital.csv --glitch-us 0 --output captures/cn3-unfiltered.md
# Profil HCR3818ENPT : porte frigo, Auto Set et consignes configurees :
haier-capture analyze-pulses raw/digital.csv --profile hcr3818enpt-cn3 --output captures/cn3-fields.md --frames-csv captures/cn3-frames.csv
```

Ce décodeur teste le format observé 1/3/5 ms, dans l'ordre MSB, sans émission.
Le profil métier est facultatif et propre au modèle : octet 10/masque 01 pour
l'état observé des portes supérieures, octet 8/masque 02 pour Auto Set.
Les consignes configurées sont décodées par octet 3 − 1 (réfrigérateur) et
octet 4 − 30 (congélateur), uniquement pour les codes observés. Voir les
[essais de température](cn3-temperature-setpoints.md).
Il est appliqué seulement aux trames AA structurelles avec SUM8 correcte.
Lock et températures mesurées restent non attribués. `--frames-csv` exporte les octets,
les champs et la validité de chaque trame pour poursuivre les comparaisons.
Le CSV original reste intact. Le JSON expose les trames, fragments, violations
de timing et corrections de glitches ; une structure valide avec checksum
incorrect est conservée. Le filtre de 5 µs est explicite et désactivable.
Le [pilotage direct de Logic](logic-control.md) permet de sauvegarder les
captures natives et les CSV des deux voies sans export manuel.

La capture directe USB–UART est également disponible, avec dépendance facultative
pySerial. Elle ne contient aucune écriture UART. Voir le
[guide FTDI](ftdi.md) pour le câblage, les limites temporelles USB et l'arrêt
piloté de la collecte. Les rapports et le rejeu sont communs aux deux sources.

```powershell
python -m pip install ".[serial]"
haier-capture ports
haier-capture collect-serial COM3 captures/cn9-usb.jsonl --baud 9600 --tap CN9.W-TX --duration 600
haier-capture analyze captures/cn9-usb.jsonl --focus CN9 --output captures/cn9-usb.md
```

```powershell
haier-capture collect haier-fridge-diag.local captures/session-01.jsonl --duration 600
# Affichage HEX/DEC/ASCII en direct, sans utiliser les logs ESPHome :
haier-capture collect 192.168.1.50 captures/session-02.jsonl --display
# Ctrl-C arrête proprement ; reconnexion automatique par défaut.
haier-capture analyze captures/session-01.jsonl --output captures/report.md
# Campagne CN9 : conserver le découpage générique pour les protocoles inconnus :
haier-capture analyze captures/session-01.jsonl --focus CN9 --output captures/cn9-generic.md
# Vue facultative du format de référence :
haier-capture analyze captures/session-01.jsonl --mode reference --output captures/reference.md
# Transport FF FF / échappement / CRC16-ARC et initialisation éventuelle :
haier-capture analyze captures/session-01.jsonl --focus CN9 --mode haier_wifi --startup-marker fridge_power_on --output captures/cn9.md
# Autre format, terminaison CRLF :
haier-capture analyze captures/session-01.jsonl --mode delimiter --delimiter 0d0a --output captures/crlf.md
# Grouper uniquement par longueur si les premiers octets varient :
haier-capture analyze captures/session-01.jsonl --prefix 0 --gap-us 8000 --max-start 16 --max-trailer 8
```

`python -m haier_capture` remplace `haier-capture` si nécessaire après installation.
Le JSONL est ajouté au fichier existant, ce qui permet des sessions et reconnexions
multiples ; privilégier un nouveau fichier par expérience. Le port par défaut
est 6638 (`--port` pour le modifier). Collecteur et analyseurs ne rejettent aucune
trame sur la base de son CRC ou de ses adresses.

Les rapports contiennent les groupes, répétitions, périodes, constantes/variables,
masques de bits, candidats compteurs/températures, checksums avec plages, tailles
d'échantillon et taux, hypothèses F&P et différences avant/après chaque marqueur.
La fenêtre événementielle est ±30 s (`--window-seconds`). Les groupes séparent
modèle de message, canal, session, génération et format UART pour ne pas comparer
des décodages incompatibles. Les groupes génériques utilisent par défaut les
deux premiers octets et la longueur, réglables par `--prefix`.

`--focus CN9` sélectionne les voies étiquetées CN9 après segmentation : les
témoins ne créent pas de faux trous de séquence. Le JSONL et le bilan d'intégrité
global restent complets. La rubrique démarrage montre aussi les bursts inconnus,
même d'un seul octet, entre −2 s et +60 s autour de `fridge_power_on`
(`--startup-before-seconds`, `--startup-seconds`). Un marqueur arrivé via HA
n'est pas un horodatage électrique du démarrage.

La collecte écrit en continu ; l'analyse charge le fichier en mémoire et conserve
les trames pour les comparaisons. Pour des campagnes de plusieurs heures/jours,
fractionner les fichiers avant analyse selon la RAM du PC. Une dernière ligne
interrompue est une erreur par défaut ; `--allow-truncated` permet de la signaler
implicitement par son omission, uniquement si c'est la fin du fichier.

Ajouter après coup un marqueur dans une **copie**, avec le temps ESP de la capture :

```powershell
haier-capture mark captures/session-01.jsonl captures/annotated.jsonl --session 12345 --at-us 15000000 --label "consigne_frigo_5C"
```

## Démonstration et rejeu sans réfrigérateur

```powershell
haier-capture demo captures/demo.jsonl
haier-capture analyze captures/demo.jsonl --output captures/demo-report.md
# Terminal 1 : sert les captures à un collecteur TCP sur le PC uniquement.
haier-capture replay captures/demo.jsonl --speed 5
# Terminal 2 :
haier-capture collect 127.0.0.1 captures/replayed.jsonl --no-reconnect
```

Les données de démonstration sont **synthétiques** : un format A5 avec CRC16 et
un second format avec SUM8. Elles ne prouvent rien sur le réfrigérateur. Le
rejeu TCP sert à retester la chaîne PC, jamais à injecter des commandes vers
l'appareil. Les tests C++ rejouent aussi des flux fragmentés/bruités dans le
parser pur, sans ESP32.

## Tests

```powershell
python -m pytest -q
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-host.ps1
```

Sous Linux :

```sh
mkdir -p build
g++ -std=c++17 -Wall -Wextra -Werror -I. tests/test_protocol.cpp -o build/parser_tests
build/parser_tests
```

Voir [validation et essais matériels restants](validation.md). Une
compilation et des tests de rejeu ne valident pas les niveaux électriques, le
débit exact, la stabilité de la capture sous Wi-Fi réel ni le mapping métier.

## Extension vers un composant métier

Le dossier `components/haier_diag` est un véritable external component. Le noyau
`protocol.h` est indépendant d'ESPHome/IDF. Une future couche `haier_fridge`
associera des profils explicitement validés à des entités natives : températures
mesurées/consignes, compresseur, ventilateurs, portes, dégivrage, modes, erreurs et
compteurs de fonctionnement. Les profils conserveront l'identité carte/modèle,
des captures témoins, checksums et preuves de mapping. Les commandes d'actionnement
et toute modification des protections sont exclues. Seule l'initialisation
expérimentale explicitement validée peut être ajoutée à la liste blanche CN9 vide.

Licence [MIT](../../LICENSE). Attribution du projet étudié et licence conservée dans
[THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md).
