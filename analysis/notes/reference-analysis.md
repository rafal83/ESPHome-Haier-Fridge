> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Analyse du projet de référence

Étude du 4 décembre 2026, révision
[`0bd8abc`](https://github.com/nickthelomas/esphome-fisher-paykel-fridge/tree/0bd8abc2b6b4ff6dcead77b0cfeea65b5327e6f8).
Le dépôt contient un YAML monolithique, un README, un plan de montage et une licence
MIT. Il ne contient pas de corpus brut ni de tests automatisés permettant de
reproduire ses observations. Les indications de fonctionnement sont celles de
l'auteur, pas des mesures effectuées sur notre matériel.

## Matériel et communication

Le modèle étudié est un F&P RF505BRNUX1, carte principale `0061801364` et carte
glaçons/eau `0061801177`, avec un XIAO ESP32-C3. Le projet écoute CN11 D-TX et le
BUS, et mesure séparément deux tensions de thermistances. Sur ce montage :

| Liaison | Paramètres rapportés | Niveau rapporté | Fonction rapportée |
|---|---|---|---|
| CN11 D-TX | 9600 8N1, RX inversé | 5 V, repos bas | Carte principale vers afficheur intérieur |
| BUS | 9600 8N1, normal | Repos 12 V, pull-up 1,8 kΩ | Carte principale, glaçons/eau, distributeur |
| CN11 D-RX | Inactif dans ses observations | Non établi ici | Pas écouté par son firmware |

L'inversion est faite dans la configuration du GPIO RX ESPHome, donc dans le
matériel UART sur cette cible. Le code consomme les deux `uart::UARTComponent`
toutes les 10 ms, avec un ring RX ESPHome de 1024 octets. Il ne route aucune
sortie TX. L'utilisation effective d'un UART matériel dépend de la plateforme
ESPHome, de ses pins et des ressources disponibles ; notre projet possède
explicitement UART1 et UART2 via le driver IDF sur ESP32 classique.

Son diviseur D-TX 100 kΩ/220 kΩ donne théoriquement 3,4375 V pour 5 V, sans marge
vis-à-vis d'une alimentation plus élevée ni des tolérances ; ce n'est pas un
schéma à reprendre automatiquement pour un GPIO 3,3 V. Le BUS 100 kΩ/33 kΩ donne
environ 2,98 V à 12 V. Dans les deux cas, ni la marge électrique, ni les fronts
avec les capacités parasites, ni l'isolation galvanique ne sont transposables
sans mesures. Une alimentation ESP isolée ne prouve pas l'isolement de la masse
réfrigérateur lorsqu'on les relie. Aucun tap de thermistance n'est proposé ici.

## Structure et CRC

Hypothèse de trame décrite et effectivement utilisée par son parser :

```
index       0    1    2    3    4      5 ... n-4      n-3  n-2   n-1
            A5  dst  len  src  cmd       payload      crcL crcH   5A
```

`len` est la longueur totale, marqueurs inclus. Le parser cherche `A5`, lit la
longueur à l'index 2, exige 6 à 64 octets et vérifie le dernier octet. Il attend
une trame entière avant de poursuivre ; un faux en-tête peut donc retarder la
resynchronisation. Les buffers sont tronqués au-delà de 512 octets. Une longueur
de 6 ou 7 n'offre pas nécessairement la place pour le CRC à deux octets : le
contrôle des trames courtes n'est pas décodé par l'auteur.

Le CRC réellement codé est CRC-16/MODBUS : largeur 16, polynôme normal `0x8005`,
forme réfléchie `0xA001`, init `0xFFFF`, entrée/sortie réfléchies, xorout zéro.
Il couvre `f[1:n-3]` (index 1 à n-4 inclus). Il est stocké little endian aux
index n-3/n-2. Le vecteur de contrôle `123456789` vaut `0x4B37`.
Le code vérifie ce CRC **seulement pour les longueurs 23, 28, 34**. Un échec est
jeté. Pour les autres longueurs, il vérifie uniquement que source et destination
appartiennent à une liste connue : ce n'est pas une validation d'intégrité.
Notre outil conserve les échecs et les adresses inconnues ; un essai du CRC sur
une autre longueur reste une hypothèse.

| Adresse | Attribution de référence |
|---|---|
| `FF` | Carte principale |
| `FC` | Panneau intérieur CN11 |
| `04` | Carte glaçons/eau |
| `08` | Afficheur de porte/distributeur |

Aucune attribution de ces adresses n'est validée pour le HCR3818ENPT.

## Mapping extrait du code

Tous les index partent de zéro au marqueur A5. Les valeurs 16 bits des
températures sont **big endian**, contrairement au stockage little endian du CRC.

| Signature | Champs rapportés |
|---|---|
| n=28, dst FC, cmd 03 | [6] consigne frigo ; [7]-24 consigne congélateur ; [9]&01 Fast Freeze ; [9]&08 alarme muette ; [10]&01 glaçons, &02 Ice Boost, &08 Bottle Chill, &20 filtre ; [18]&04 porte frigo, &08 tiroir congélateur |
| n=23, dst 04, src FF, cmd 03 | [7]&01 porte/lumière, &08 ventilateur, &10 compresseur, &20 verrou distributeur ; [13:15] température congélateur ; [19] stade de dégivrage |
| n=34, dst FF, src 04, cmd 03 | [6:8] température évaporateur ; [8:10] température congélateur ; [10:18] quatre constantes u16 ; [18:24] trois compteurs u16 ; [27]&01 glaçons, &08 vanne eau |
| dst 08, src FF, cmd 03 | [5]&01 filtre, &02 Bottle Chill, &04 porte frigo (documentation, pas d'entités dédiées dans cette branche du parser) |

Pour les températures numériques, la conversion rapportée est `u16/10 - 40`.
Le README indique les constantes 7200, 1500, 8400 et 4800 secondes et des
compteurs arrêtés à 7201. Leur rôle exact doit être revalidé avant toute
transposition. Les stades de dégivrage documentés sont 0,1,2,4,5,6,8 ; le code
publie simplement `defrost = stade != 0`.

Points à distinguer du README : le code n=28 ne vérifie pas explicitement
`src == FF` ; le profil Python est volontairement plus strict avant d'afficher
des hypothèses métier. L'entité de verrou utilise la classe HA `lock` où `on`
signifie déverrouillé, et inverse le bit &20 à la publication. Le profil Python
nomme directement le bit `water_dispenser_locked` pour éviter cette ambiguïté.
Le frigo mesuré n'est pas extrait de l'UART : l'auteur ajuste une équation NTC
avec ses propres tensions, résistances et thermomètre. Ces coefficients ne
doivent pas être réutilisés pour notre modèle.

## Limites du logger de référence pour le reverse engineering

- Une seule ligne par trame changée, sans conservation de toutes les répétitions,
  sans temps de réception des octets, sans export brut indépendant des logs.
- Filtrage précoce des CRC invalides et adresses inconnues ; on ne peut pas
  étudier facilement un format différent à partir des seuls logs.
- Paramètres UART fixés à la compilation ; pas de scan ni de marqueurs.
- Les trames sont regroupées par longueur/destination/source/commande. Les
  statistiques ne distinguent pas toutes les erreurs matérielles UART.
- Le dump périodique republie les dernières trames connues, sans restituer
  l'historique des répétitions ni les échecs de contrôle.

## HCR3818ENPT : observations et inconnues

Les photos locales montrent Hodgen, la référence `0061800967`, le connecteur
CN3 occupé, CN9 WIFI inutilisé et l'empreinte CN4 BUS non équipée. Les repères
signalent les fonctions citées par le propriétaire. Une photo ne démontre ni
l'ordre numéroté des pins, ni l'isolation, ni les niveaux actifs, ni la présence
de trafic. CN9 peut rester totalement silencieux sans module ; aucun mécanisme
de réveil/poll ne sera tenté. CN4 peut nécessiter des composants absents : son
empreinte n'est pas une preuve d'un bus fonctionnel. D-TX/D-RX peuvent être nommés
du point de vue de l'autre carte : observer les deux avant de conclure.

Les différences de carte, afficheur, options et absence éventuelle de distributeur
peuvent changer adresses, longueurs, conversions et bitfields, voire le protocole
entier. Priorité : capturer simultanément les deux directions déjà actives de
CN3, après adaptation électrique, puis éventuellement CN9 lors d'une seconde
campagne. Deux UART n'écoutent que deux fils à la fois, pas quatre.

La photo `PXL_20250913_160925627.jpg` permet en particulier de lire, de gauche
à droite dans son orientation affichée, **NC, GND, BUS, 5V, 12V** sous les cinq
pastilles de CN4. Il faut donc conserver la position NC dans tout relevé futur.
Sur CN9, on lit de haut en bas dans cette même orientation **5V, GND, W-TX,
W-RX**. Il s'agit d'une lecture de sérigraphie, pas d'un brochage électrique
validé par continuité ou oscilloscope.

Sources primaires : [README](https://github.com/nickthelomas/esphome-fisher-paykel-fridge/blob/0bd8abc2b6b4ff6dcead77b0cfeea65b5327e6f8/README.md),
[firmware](https://github.com/nickthelomas/esphome-fisher-paykel-fridge/blob/0bd8abc2b6b4ff6dcead77b0cfeea65b5327e6f8/fridge-bridge.yaml),
[montage](https://github.com/nickthelomas/esphome-fisher-paykel-fridge/blob/0bd8abc2b6b4ff6dcead77b0cfeea65b5327e6f8/docs/board-layout.md),
[UART ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/v5.5.2/esp32/api-reference/peripherals/uart.html).
