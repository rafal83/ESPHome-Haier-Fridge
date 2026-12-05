> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Architecture proposée et retenue

Le diagnostic est déjà un `external_component` ESPHome (`haier_diag`), réutilisable,
mais il ne publie aucune interprétation métier non validée. La future intégration
`haier_fridge` utilisera des profils de modèles distincts, un décodeur pur et des
entités uniquement après validation sur captures et mesures indépendantes.

```
GPIO RX A -> UART1 -> ISR / ring IDF -> tâche RX A --+
                                                   +-> file capture -> loop analyse bornée
GPIO RX B -> UART2 -> ISR / ring IDF -> tâche RX B --+                     |
GPIO RX C -> UART0 -> ISR / ring IDF -> tâche RX C --+          archive initiale par voie
                                                           file historique TCP
                                                                     |
                                         client Python -> JSONL brut -> analyse/rejeu
```

UART0 reste réservé au flash/console dans le profil original à deux voies.
Avec `rx_c`, le composant possède les trois UART et exige console IDF désactivée
et logger série à 0. GPIO32/33/34 sont les entrées par défaut des exemples pour
WROOM-32 classique. Ne pas ajouter de composant `uart:` ESPHome. Aucun GPIO TX,
RTS ou CTS n'est routé en mode passif. Voir [CN9](cn9-wifi.md) pour le chemin TX
expérimental exclu des binaires par défaut et la liste blanche vide.

La réception démarre à la priorité matérielle, avant le Wi-Fi ; le serveur réseau
est créé ensuite dans loop. Les tâches RX ne font ni journalisation de données,
ni JSON, ni réseau, ni publication HA en mode passif.
Elles lisent les événements du driver IDF, datent les blocs avec `esp_timer_get_time`,
les copient dans une file FreeRTOS sans attente et comptent les rejets. Les
reconfigurations sont exécutées dans la tâche propriétaire, jamais pendant une
lecture. Chaque changement crée une nouvelle génération ; les canaux
continuent indépendamment. Les octets de transition sont explicitement incertains.

La boucle ESPHome traite au plus 32 enregistrements à chaque passage, produit
une analyse de trames bornée (256 octets, 16 groupes par canal) et un historique
de 256 enregistrements. Le socket TCP est non bloquant, prend en charge les
envois partiels et ne peut pas bloquer les tâches RX. HA reçoit un résumé à 1 Hz.
L'historique conserve les enregistrements en absence de client jusqu'à saturation,
puis élimine les plus anciens et incrémente un compteur. Pas d'allocation non bornée.

## Temps et intégrité

Les temps monotoniques 64 bits sont en microsecondes depuis le démarrage. Ils
mesurent le traitement des événements UART, pas les fronts électriques. Le
driver fournit des blocs et un indicateur de timeout : les débuts de blocs sont
estimés à partir du format UART, les silences sont des hypothèses de segmentation.
Les FIFO, interruptions et délais RTOS introduisent de la gigue ; aucun alignement
à la microseconde entre voies n'est revendiqué. Utiliser un analyseur logique
pour valider l'inversion, le débit et les temps inter-octets exacts.

Une file capture de 192 blocs de 128 octets (~32 Ko), deux ou trois rings IDF de 8 Ko,
et un historique de 256 blocs (~43 Ko) absorbent les délais temporaires. À
9600 8N1 sur deux voies, 32 Ko de données représentent au plus ~17 secondes,
moins avec des blocs courts. À 115200, la marge est beaucoup plus faible.
Avec trois voies simultanées à 9600, la marge correspondante est au plus ~11 s.
L'archive initiale conserve séparément 32 records par voie (jusqu'à ~16 Ko de
records au total), copiés par les tâches RX avant publication. Elle protège
le début d'une capture contre l'écrasement de l'historique normal ; elle ne
garantit ni une durée complète, ni une conservation après coupure de l'ESP.
Mesurer les high-water marks dans les conditions réelles. Toute mémoire finie
implique une limite : zéro perte n'est promis que dans une enveloppe mesurée,
pas pendant une coupure illimitée. Overflow FIFO/ring, file capture pleine,
événements perdus et historique réseau plein restent observables.

Un identifiant de session distingue les redémarrages. Chaque enregistrement a
un numéro séquentiel ; les ruptures et compteurs permettent de repérer les pertes.
La livraison TCP n'est pas un stockage durable avec acquittement applicatif :
un PC arrêté ou une connexion rompue peut perdre des données déjà envoyées.
Les marqueurs sont datés à leur arrivée sur l'ESP, avec la latence de l'API HA.

## Détection UART

Scan séquentiel indépendant par canal, 9600 8N1 normal puis inversé, ensuite
autres débits/formats. Une fenêtre est observée entièrement avant changement.
Le score combine répétitions, diversité, trames plausibles et erreurs. Silence
ou données constantes ne suffisent jamais à confirmer un réglage. Le meilleur
candidat est une proposition ; le scan s'arrête sur le réglage initial et le
rapport classe les fenêtres, afin d'éviter une sélection arbitraire. Le scan
interrompt nécessairement le décodage correct de cette voie pendant les mauvais
réglages et est à effectuer pendant une session distincte des expériences métier.

## Analyse

Plusieurs vues coexistent : segmentation générique par timeout/silence et hypothèse
de trame A5/longueur/5A resynchronisable, sans rejet de données brutes ni filtre
d'adresses. L'outil PC sait aussi utiliser un séparateur personnalisé. La recherche
de checksums explore des plages et positions précises ; les résultats sont des
hypothèses avec effectifs, diversité et taux de concordance, jamais une validation
sur une seule trame. Les champs et conversions du projet de référence sont
affichés sous une rubrique explicitement non validée pour le HCR3818ENPT.
Le comparateur FF-FF décode séparément longueur, échappement FF55, somme et
CRC16/ARC optionnel. Le rapport CN9 étudie les fenêtres de démarrage et paires
temporelles possibles sans importer le mapping métier des climatiseurs.

Le protocole réseau, les procédures matérielles et les tests sont décrits dans
les autres documents du dépôt. Aucune commande d'actionnement, aucun contrôle de
compresseur et aucun contournement de protection ne font partie du diagnostic.
