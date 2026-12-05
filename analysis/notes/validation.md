> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Validation logicielle et qualification à réaliser

## Vérification locale du 4 décembre 2026

- **80 tests Python passent**, sous Python 3.13 : transport TCP loopback,
  compensation du timeout, troisième voie, relecture de l'archive, reconnaissance
  FF-FF/FF55/ARC, initialisation éventuelle et refus des configurations TX non validées.
  Le focus CN9 conserve l'intégrité intervoies, les octets inconnus avant un
  marqueur retardé et le caractère non concluant d'une voie silencieuse.
  L'entrée USB–UART est testée avec un adaptateur simulé dépourvu de fonction
  d'émission : octets binaires, silence, déconnexion, saturation de file,
  fermeture et arrêt par fichier local. Les stats périodiques gardent une
  séquence cohérente ; les erreurs UART du pilote restent explicitement inconnues.
  Les essais actifs séparés vérifient l'opt-in avant ouverture, un unique appel
  d'écriture, l'absence de retry après erreur/écriture partielle, l'échappement
  du CRC, le refus des autres variantes et la distinction écho/réponse.
  Le décodeur d'impulsions couvre les quatre messages observés, MSB/SUM8,
  deux voies, checksum invalide conservé, fragments tronqués, erreur de timing,
  correction explicite de glitch, timestamps dupliqués et protection du CSV source.
  Le profil HCR3818ENPT vérifie l'activation explicite, l'aller-retour de l'état
  de porte, le masque Auto Set indépendant des autres bits, le refus des autres
  en-têtes/checksums incorrects, et l'export CSV sans écrasement des originaux.
  Les consignes sont testées sur les codes observés, indépendamment l'une de
  l'autre. Les codes inconnus ne sont pas extrapolés. Le fit des annotations
  exclut un point mal étiqueté, les champs variables et les mauvaises sommes.
  Les listes de broches sont testées séparément pour ESP32 et ESP32-S3 ; les
  tests C++ couvrent les deux granularités de compteur de timeout UART.
- Le binaire de tests C++ passe avec MSVC 19.29 / C++17 sur Windows.
- Les profils deux voies, CN9/CN3/CN4 et CN9 duplex compilent avec
  **ESPHome 2026.11.2 / ESP-IDF 5.5.6**, cible
  `esp32dev`, génération des binaires factory/OTA et ELF réussie.
- Les tailles statiques sont données par les logs de build. Elles excluent
  les allocations dynamiques et ne mesurent pas la marge de heap en fonctionnement.
  Les capteurs heap interne libre/minimum/plus grand bloc et les records stats
  sont fournis pour cette qualification sur le WROOM-32 réel.
- La branche d'émission conditionnelle est compilée en vérification syntaxique
  via `scripts/check-experimental-compile.py`, sans produire ni flasher un
  firmware armé. Les tests C++ vérifient les déclencheurs exacts, délais,
  expiration, séquence unique et refus d'une liste vide.
- La commande installée produit 24 trames / 2 groupes sur la démonstration
  générique et 12 trames / 1 groupe dans la vue A5 de référence.
- La démonstration `demo --cn9` donne quatre trames FF-FF et deux paires candidates,
  ainsi qu'une voie A5 témoin. Toutes ces données et réponses sont fictives.
- La distribution Python inclut LICENSE et THIRD_PARTY_NOTICES.md.

Ces vérifications logicielles initiales ne comprenaient pas de flash, de réception
UART avec ESP32 physique, de raccordement au réfrigérateur ou de validation électrique.
Le flash et le contrôle de démarrage sur banc sont décrits ci-dessous.
Le workflow GitHub Actions est fourni
mais n'a pas été exécuté sur GitHub dans cette session.

## Port ESP32-S3

Le profil `diagnostic-cn9-s3.yaml` compile sous ESPHome 2026.11.2 / ESP-IDF
5.5.6 pour ESP32-S3, avec GPIO4/5/6 et sans PSRAM. Les binaires factory/OTA et
l'ELF sont générés. Taille statique rapportée : 164 791 octets RAM et 775 435
octets flash ; ces valeurs ne mesurent pas la marge de heap en fonctionnement.
La branche TX conditionnelle passe également la vérification syntaxique S3,
sans production d'image armée ni émission.

Les configurations S3 deux voies et CN9 duplex sont validées par ESPHome ; la
CI prévoit aussi leur compilation. Les profils ESP32 classique sont conservés.
Le détail matériel et les limites sont dans [esp32-s3.md](esp32-s3.md).

## Flash sur banc du S3 connecté à COM4

Unité identifiée par la ROM : ESP32-S3 rev0.1, flash quad 16 Mo / 3,3 V et
PSRAM embarquée 8 Mo. Le profil `diagnostic-cn9-s3-n16r8.yaml` utilise les 16 Mo
de flash ; les buffers restent en RAM interne. Secure Boot et chiffrement flash
étaient désactivés ; aucune protection eFuse n'a été modifiée.

Une sauvegarde complète de 16 777 216 octets est conservée localement dans
`build/backups/esp32s3-com4-before-haier-16MB.bin`. La lecture à 921600 bauds
a été interrompue ; la sauvegarde complète a réussi à 460800 bauds. Les SHA256
du backup et de l'image flashée sont dans `build/flash-com4/manifest.json`.
Ces fichiers locaux sont exclus de Git.

L'image factory a été écrite sur COM4 à 460800 bauds, son hash vérifié par
esptool, puis la carte a redémarré. L'API ESPHome chiffrée et le port TCP 6638
répondent ; l'identité MAC correspond à celle lue sur COM4. Le hello de capture
annonce les trois UART 1/2/0 prêts. L'émulation reste exclue de l'image passive.
Le relevé local est dans `build/com4-verification.json`. Ce contrôle de démarrage
ne valide pas une réception UART externe, les niveaux électriques, l'isolation,
le protocole du réfrigérateur ou une absence de pertes en conditions réelles.

Ce premier flash affectait A à CN9 W-TX, B à CN3 D-TX et C à CN4 BUS.
Le fichier principal N16R8 prépare désormais une campagne CN9 duplex ; ce
changement de profil n'a pas encore été flashé. L'image historique et son
manifeste sont conservés. La variante `diagnostic-cn9-s3-n16r8-witnesses.yaml`
préserve la répartition initiale. Vérifier le `hello` TCP et les étiquettes avant
d'interpréter une capture ; le nom du nœud reste `haier-cn9-s3` dans les deux cas.

Le profil N16R8 duplex compile également avec ESPHome 2026.11.2 / IDF 5.5.6 :
164 791 octets de RAM statique et 775 455 octets de flash rapportés. Les images
factory/OTA sont conservées dans `build/cn9-priority/`, sans remplacer les copies
du premier flash dans `build/flash-com4/`. Le rapport de démonstration filtré
contient quatre trames CN9, deux paires candidates et conserve le bilan
d'intégrité de la capture entière. Ces échanges restent synthétiques.

## Tests reproductibles dans le dépôt

Les tests Python vérifient les vecteurs de CRC, la recherche de plages et
d'endianness, l'absence de « preuve » fondée sur une répétition unique, des
captures avec deux protocoles, les champs variables/compteurs et les marqueurs.
Ils testent aussi fragmentation, concaténation, faux en-tête, CRC invalide,
adresses inconnues, changements de génération, perte, erreur, redémarrage,
doublons et records légèrement désordonnés. Un vrai socket loopback teste le
collecteur/rejeu, les lignes partielles et les écritures interrompues.

Le binaire C++ hôte utilise le même `protocol.h` que le firmware et vérifie
CRC16/CRC8, resynchronisation, buffers bornés, segmentation, répétitions et
octets variables. Les assertions sont actives dans les commandes fournies.
Le workflow CI construit également le firmware avec ESPHome 2026.11.2.

Les captures synthétiques restent marquées comme telles. Aucun résultat de test
sur ces données n'est une confirmation du protocole HCR3818ENPT.

## Qualification sur banc (à exécuter avec un ESP32 réel)

| Essai | Stimulation | Critère à relever |
|---|---|---|
| Deux voies | Deux sources 9600 8N1 avec compteur/CRC | Même octet et compteur de chaque côté, aucune perte |
| Trois voies | Trois sources indépendantes, UART1/2/0 | Console désactivée, RX C correct, aucun conflit UART0 |
| Début de capture | ESP prêt, sources démarrées ensuite, Wi-Fi retardé | Premiers records de chaque voie retenus, dédoublonnés au PC |
| Silence CN9 | Aucun octet émis par source CN9 | État non concluant, aucune activation ni probe automatique |
| Mémoire | Trois UART + API/Wi-Fi + analyse | Heap libre/minimum/plus grand bloc et marges des tâches à qualifier |
| Inversion | Source normale puis inversée | Bon décodage au bon réglage, erreurs/rejets observables à l'autre |
| Reconfiguration | Changer A, conserver B | Génération A, transition comptée, B continu |
| Scan | Source connue 9600 8N1 | Deux premières fenêtres dans le bon ordre, candidat plausible étayé |
| Formats | 7E1, 8O2, 19200, 115200 | Réglages effectifs visibles et collecte cohérente |
| Wi-Fi | API HA active, signal dégradé, trafic réseau | Zéro drop dans l'enveloppe mesurée ; noter débit, durée et heap |
| Client lent | Arrêter puis reprendre la lecture TCP | Capture continue, historique sature avec compteur explicite |
| Sans client | Déconnexion plus longue que l'historique | Compteur history_dropped et hello après reconnexion |
| Surcharge | Débits/max trafic et client lent | Borne mémoire, erreurs d'overflow, pas de watchdog |
| OTA | Update au repos sur banc | Reboot identifié par nouvelle session ; pas de continuité supposée |
| Longue durée | Plusieurs heures aux paramètres retenus | Compteurs, heap libre, stabilité temporelle et aucune perte constatée |
| Passivité | Analyseur sur voies ESP et appareil | Absence de raccordement TX et aucune modification du signal observé |

Comparer le flux PC à la source, pas seulement le compteur de bytes ESP32. Les
FIFO/rings peuvent perdre des octets sans donner le nombre exact ; le compteur
externe permet de qualifier réellement zéro perte. Répéter avec le Wi-Fi et HA
actifs. L'interruption des IRQ pendant certaines opérations flash impose aussi
des limites physiques que des tâches dédiées ne suppriment pas.

La carte réfrigérateur, ses tensions/isolation et les champs métier encore
inconnus nécessitent la campagne décrite dans [hardware.md](hardware.md).

## Récepteur CN3 S3, version 0.7.0

- `examples/haier-cn3-s3-n16r8.yaml` : configuration et compilation ESPHome
  2026.11.2 / ESP-IDF 5.5.6 réussies, processus de vérification terminé avec le code 0.
- Tests Python : 87 réussis, dont validation du transport `pulse_frame`, frontières
  sans estimation UART, sélection CN3, mauvais checksum et profil explicite.
- Tests C++ : parser et checksums existants, plus timings CN3, SUM8, glitch de 2 µs,
  codes de consigne bornés et abandon d'une trame après réinitialisation.
- Rejeu du même parser C++ sur cinq captures Logic : 2143 trames valides identiques
  au décodeur Python, par voie et par contenu (239 + 26 + 980 + 392 + 506).
  Détail : `build/cn3-embedded-replay.json`.
- Binaire local : `build/cn3-firmware/firmware.factory.bin`, version OTA et manifeste
  SHA256 dans le même dossier. RAM statique annoncée par le build : 132383 octets ;
  ce chiffre ne comprend pas toutes les allocations de files, Wi-Fi et API.

Le firmware est préparé, pas flashé à cette étape. La réception des signaux du
réfrigérateur par le S3, les marges temporelles des IRQ, la stabilité avec Wi-Fi
et les débordements doivent encore être mesurés sur le matériel. Le rejeu de
captures valide le parser, pas la chaîne d'entrée électrique ni les interruptions.

## Capture des inconnues, version 0.8.0

- 101 tests Python réussis et tests C++ réussis, avec blocs de fronts bruts,
  perte connue, réactivation, coupures d'indices et conservation des glitches.
- Deux messages synthétiques de 18 octets, inconnus du parser embarqué de 20
  octets, sont conservés par le transport brut puis récupérés avec SUM8 valide.
- Aller-retour d'un CSV Logic réel via JSONL `pulse_edges` puis deux CSV séparés :
  26 trames valides retrouvées sur 26. Il s'agit d'un rejeu PC, pas d'une réception
  physique par le S3. Détail : `build/cn3-raw-roundtrip-verification.json`.
- Compilation S3 réussie (code 0), RAM statique 155347 octets, allocations
  dynamiques supplémentaires à qualifier. Binaire et manifeste mis à jour dans
  `build/cn3-firmware`, version précédente conservée dans `build/cn3-firmware-v0.7.0`.
- Le firmware reste passif et n'est pas flashé à cette étape. Acquisition réelle,
  latence ISR et tenue sous Wi-Fi restent à mesurer sur le matériel.
