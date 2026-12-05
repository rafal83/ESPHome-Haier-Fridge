> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Raccordement et campagne de mesure

État : des mesures au multimètre ont été rapportées par le propriétaire et une
capture USB–UART a été réalisée, suivie de deux essais de version explicitement
autorisés ; voir [ftdi.md](ftdi.md). Ces observations ne qualifient ni l'isolation,
ni les niveaux instantanés, ni le protocole. Les photos et les noms de signaux ne suffisent pas.
L'appareil fonctionne sans cet outil ; le câblage ne doit pas modifier sa logique.

## Avant toute connexion à l'ESP32

1. Hors tension, relever la référence de carte et photographier le connecteur
   avec une orientation et une numérotation explicites. Confirmer les pistes
   et masses par continuité, sans supposer que NC est une masse.
2. Faire établir l'isolation du domaine logique par rapport au secteur et à la
   terre. Un transformateur visible ou un multimètre affichant une faible
   tension ne constitue pas à lui seul une qualification d'isolation.
3. Les mesures sous tension sur la carte secteur doivent être effectuées par
   une personne compétente, avec sonde différentielle/isolée adaptée. Ne pas
   connecter la pince de masse d'un oscilloscope relié à la terre sur une masse
   dont l'isolation est inconnue. Même réserve pour USB, PC et analyseur logique.
4. Mesurer chaque signal par rapport à sa masse qualifiée : min/max, repos,
   surtensions, durée des bits, activité au réveil de l'afficheur. Rechercher
   d'abord ~104,17 µs par bit pour 9600 bauds, en normal et inversé.
5. Choisir ensuite une entrée à haute impédance avec adaptation/protection de
   niveau et, si nécessaire, isolation numérique ou optique. Dimensionner selon
   les niveaux **mesurés**, la charge et la bande passante ; aucun diviseur de
   la référence n'est fourni comme raccordement prêt à l'emploi pour cette carte.
6. Vérifier à l'oscilloscope, côté ESP, des niveaux compatibles avec les limites
   de l'ESP32, y compris au démarrage, à l'arrêt et pendant les transitoires.

L'ESP32 doit avoir une alimentation appropriée isolée. Ne pas utiliser les rails
5 V/12 V de la carte tant que leur usage et isolation ne sont pas établis. Une
alimentation isolée seule n'isole pas une liaison RX/GND directe. Ne pas brancher
USB à un ESP raccordé à une masse non qualifiée.

## Affectation logique proposée après validation électrique

| Voie | ESP32-WROOM-32 | Première campagne |
|---|---|---|
| A | GPIO32 -> UART1 RX | CN3 D-TX via interface validée |
| B | GPIO33 -> UART2 RX | CN3 D-RX via interface validée |
| Masse | Selon architecture d'isolation | Jamais supposée sûre à partir du marquage seul |

Dans le profil original, deux fils sont écoutés simultanément. Pour CN9 W-TX/W-RX, déplacer les prises
hors tension lors d'une autre campagne. Le port WIFI peut être dormant sans
module ; ce firmware ne transmettra pas un message pour le réveiller. CN4 est
une empreinte à cinq positions, dont NC ; l'équipement du BUS reste à vérifier.

Les GPIO32/33 sont des exemples pour un WROOM-32 classique sans autre périphérique
dessus. Les profils CN9 ajoutent GPIO34/UART0 RX, console IDF désactivée ;
GPIO1/3 de programmation restent sans liaison au réfrigérateur.
Aucun fil TX de l'ESP32 ne doit être raccordé à la carte, même « pour plus tard ».
Le logiciel ne configure ni émission UART, ni flow control, ni pull-up RX.
Ces règles décrivent les profils passifs livrés. Le mode TX expérimental,
désactivé sans liste de trames validées, est détaillé dans [cn9-wifi.md](cn9-wifi.md).

## Expériences reproductibles

Commencer sur banc avec deux sources UART **3,3 V isolées du réfrigérateur**.
Faire varier les paramètres de l'une sans interrompre l'autre. Injecter une suite
connue avec compteur et CRC, comparer nombres d'octets et contenus après collecte,
puis saturer volontairement le réseau pour vérifier les compteurs. Le montage
réel ne sera utilisé qu'après les validations électriques précédentes.

Sur l'appareil :

1. Capturer 2 à 5 minutes au repos à 9600 8N1 normal, puis inversé ; conserver
   les deux essais même lorsqu'un semble incohérent. Scanner si nécessaire.
2. Choisir manuellement le candidat étayé et arrêter le scan. Vérifier erreurs,
   taux de CRC éventuel, répétabilité et décodage avec analyseur logique.
3. Capturer au moins 30 secondes avant et après **un seul** événement marqué :
   porte frigo, porte congélateur, consigne frigo ±1 °C, consigne congélateur,
   activation/désactivation Super Freeze. Espacer les essais.
4. Répéter chaque changement au moins trois fois, dans les deux sens et avec un
   témoin sans changement. Noter le décalage entre manipulation et marqueur HA.
5. Pour les températures, utiliser un thermomètre de référence indépendant,
   attendre la stabilisation et ne pas confondre consigne et température mesurée.
6. Observer compresseur/ventilateurs/dégivrage pendant le fonctionnement normal.
   Ne pas forcer de cycle ni neutraliser une sécurité pour obtenir une trame.

Un mapping n'est validé qu'avec corrélation répétée, absence de confusions entre
champs, intégrité établie, cohérence d'unités et nouvelle capture indépendante.
Archiver modèle, carte, version firmware appareil si disponible, interface
électrique, réglages UART et conditions d'essai avec chaque capture.
