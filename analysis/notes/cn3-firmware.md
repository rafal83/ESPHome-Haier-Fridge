> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Firmware CN3 pour le S3

Le composant accepte désormais les variantes ESP32 prises en charge par
ESPHome/ESP-IDF. Voir le [guide des variantes](cn3-esp32-variants.md) pour les
profils C3, C6, S2, ESP32 classique et la connexion D-TX seule. Le présent guide
décrit le profil de l'unité S3 existante, qui conserve ses deux entrées et les
buffers `standard`.

Le profil haier-cn3-s3-n16r8.yaml (fichier local conserve)
utilise le composant natif `haier_cn3`, ESP-IDF, sur l'ESP32-S3 identifié avec
16 Mo de flash. Il conserve le nom réseau `haier-cn9-s3`, la clé API et les
identifiants Wi-Fi du fichier local `examples/secrets.yaml`. Aucun secret n'est
intégré au dépôt. Le nom historique permet de retrouver le nœud déjà enregistré
dans Home Assistant ; son nom convivial devient « Haier Fridge S3 ».

## Raccordement

| Signal de la carte | Entrée S3 | Fonction |
|---|---|---|
| CN3 D-TX | GPIO4 après adaptation | Voie 0, source des entités HA |
| CN3 D-RX | GPIO5 après adaptation | Voie 1, capture et contrôle indépendants |

L'afficheur d'origine reste raccordé. Aucune sortie du S3 ne se raccorde au
réfrigérateur. Le composant configure exclusivement deux entrées sans pull-up
ni pull-down et ne contient aucun encodeur ni fonction d'émission.

Les mesures moyennes autour de 1,7 V sur CN3 ne donnent pas la tension de crête.
Utiliser une interface d'entrée non inverseuse, compatible avec les niveaux
réels du signal, fournissant au S3 un signal limité à 3,3 V. Un étage inverseur
seul ne convient pas à ce profil. Les règles de masse et d'isolement restent
celles de [hardware.md](hardware.md). L'USB du S3 n'est pas isolé.

GPIO19/20 (USB), GPIO43/44 (programmation), mémoire, broches de démarrage et
LED restent disponibles. Aucun UART n'est affecté à la réception CN3 : les
mesures ont montré un codage par impulsions, différent d'un UART asynchrone.
Le composant UART existant `haier_diag` et ses profils restent disponibles.

## Entités et portée

Les champs ne sont publiés qu'à partir d'une trame AA de 20 octets, avec timings,
symbole final et SUM8 valides. La voie de référence est D-TX (`state_channel: 0`).
Pour vérifier l'autre direction, `state_channel: 1` sélectionne D-RX sans fusion
des deux sources ni bascule automatique.

- Consigne réfrigérateur : codes observés 2/4/6/8/10 → +1/+3/+5/+7/+9 °C.
- Consigne congélateur : codes observés 8/10/12/14/16 → −22/−20/−18/−16/−14 °C.
- Portes supérieures : état agrégé observé, sans identification gauche/droite.
  La corrélation avec l'éclairage n'a pas été séparée expérimentalement.
- Auto Set : sélection observée, sans interprétation de sa régulation.
- Réception CN3, dernières trames HEX sur chaque voie et compteurs de diagnostic.

Il s'agit des consignes configurées dans les messages, pas des températures
mesurées. Les cibles effectives Auto Set hors de l'état −18/+5 ne sont pas
établies. Aucun capteur de température mesurée, Lock, porte du congélateur,
compresseur ou ventilateur n'est inventé. Un code de consigne inconnu publie
une valeur indisponible. Après 10 s sans état AA valide récent de la voie choisie,
les températures et les deux états deviennent indisponibles, et Réception CN3
passe à faux. Les trames 5A restent exportées sans mapping métier.

## Réception et limites

Une interruption sur chaque front horodate le signal en microsecondes monotoniques
avec `esp_timer_get_time()`. Ce sont des horodatages ISR, sujets à la latence des
interruptions ; ce ne sont pas des timestamps matériels RMT.
Une tâche FreeRTOS dédiée traite les deux voies, sans logs, API ni réseau.
Le décodeur utilise les bas de 1 ms et les hauts de 1/3/5 ms (tolérance ±350 µs),
160 bits MSB, puis un symbole zéro. Il conserve deux intervalles en attente
pour fusionner explicitement les impulsions parasites intérieures ≤5 µs.
Une trame n'est fermée que par la synchronisation suivante. Les fragments sont
comptés et une perte de front force une resynchronisation de la voie concernée.

Les files sont bornées : 1024 fronts partagés, 64 trames décodées, historique
de 512 trames et archive des 32 premières trames par voie. La capture commence
pendant l'initialisation du composant, avant la connexion Wi-Fi ; alimenter le
S3 avant le frigo pour observer son démarrage. Aucun firmware ne peut capturer
ce qui précède l'armement de ses entrées.

Le Wi-Fi ne bloque pas la tâche de décodage. Une indisponibilité réseau prolongée
écrase néanmoins l'historique borné. Les pertes de fronts, de file de trames et
d'historique sont comptées séparément. Un compteur nul ne prouve pas l'absence
de fronts physiques manqués par le périphérique ou par une interruption masquée.
La tenue du composant sous trafic réel et Wi-Fi doit encore être validée sur le S3.

`stat(canal, métrique)` fournit : 0 trames valides, 1 trames de mauvais timing,
2 erreurs SUM8, 3 fronts perdus en file, 4 fragments, 5 glitches fusionnés,
6 fronts reçus, 7 pertes de file de trames (global), 8 historique non conservé
(global). Les compteurs sont réinitialisés au redémarrage.

## Compiler et capturer sur PC

Les métriques supplémentaires `stat(canal, 9)`, `stat(canal, 10)` et
`stat(canal, 11)` indiquent les pertes globales de file brute, d'historique brut
et de marqueurs. Voir [l'analyse des trames inconnues](cn3-unknown-frames.md).

```powershell
.\.venv\Scripts\python.exe -m esphome compile examples\haier-cn3-s3-n16r8.yaml
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\haier-capture.exe collect haier-cn9-s3.local captures\cn3-s3.jsonl --display
.\.venv\Scripts\haier-capture.exe analyze captures\cn3-s3.jsonl --output build\cn3-s3-report.md
```

Le TCP local sur 6638 est un export en clair, sans commande distante.
L'API Home Assistant conserve son chiffrement natif. L'export comprend les blocs
décodés avec `kind: pulse_frame`, canal, début/fin, séquence, génération, HEX,
validité structurelle/SUM8 et indicateurs de pertes. Les timings bruts de chaque
front peuvent aussi être exportés avec **Capture impulsions brutes CN3**,
désactivé par défaut. Le guide ci-dessus décrit l'enregistrement PC, les marqueurs
et la conversion CSV sans joindre les pertes.
Les trames complètes de mauvais checksum restent exportées pour analyse ; les
fragments incomplets sont comptés mais pas reconstitués en octets.

À chaque connexion TCP, les premières trames sont rejouées avec `boot_replay`.
Elles peuvent aussi figurer dans l'historique ; l'analyse PC déduplique par
session et séquence. La collecte initiale peut être reçue dans un ordre temporel
différent entre voies ; utiliser les timestamps de la source, pas l'arrivée TCP.

## Rejouer le même parser sans réfrigérateur

```powershell
.\scripts\test-host.ps1
.\.venv\Scripts\python.exe scripts\replay_cn3.py raw\digital.csv
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp=build\pytest-cn3-local
```

Le binaire de test exécute le même `pulse_decoder.h` que le firmware. Le rejeu
quantifie les timestamps CSV en microsecondes, conserve le dernier niveau en
cas de collision temporelle, et compare les messages valides par voie avec
le décodeur Python. À la fin du fichier, seuls les intervalles déjà terminés
sont consommés ; aucune synchronisation n'est ajoutée. Les tests synthétiques
couvrent checksum incorrect, timing incorrect, glitch et resynchronisation
après perte. Les rapports sont écrits dans `build/cn3-embedded-replay.json`.
